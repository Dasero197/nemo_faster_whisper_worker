use std::{
    env,
    process::{Command, ExitCode},
};

#[cfg(not(windows))]
use std::fs;

const INTERNAL_ERROR: u8 = 1;
const RUNTIME_ERROR: u8 = 12;
const PYTHON_BOOTSTRAP: &str = r#"
import os, runpy, sys
try:
    sys.path[:0] = os.environ["NEMO_WORKER_PRIVATE_PATH"].split(os.pathsep)
    runpy.run_module("nemo_faster_whisper_worker", run_name="__main__")
except SystemExit as error:
    code = error.code if isinstance(error.code, int) else 0 if error.code is None else 1
    if code not in {0, 1, 2, 10, 11, 12, 13, 14, 15, 16}:
        code = 1
    raise SystemExit(code)
except ModuleNotFoundError as error:
    print(f"error[runtime_unavailable]: {error}", file=sys.stderr)
    raise SystemExit(12)
except (ImportError, OSError) as error:
    print(f"error[native_environment_incompatible]: {error}", file=sys.stderr)
    raise SystemExit(15)
except Exception as error:
    print(f"error[internal_error]: {type(error).__name__}: {error}", file=sys.stderr)
    raise SystemExit(1)
"#;

struct LauncherError {
    exit_code: u8,
    message: String,
}

impl LauncherError {
    fn internal(message: impl Into<String>) -> Self {
        Self {
            exit_code: INTERNAL_ERROR,
            message: message.into(),
        }
    }

    fn runtime(message: impl Into<String>) -> Self {
        Self {
            exit_code: RUNTIME_ERROR,
            message: message.into(),
        }
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(code) => ExitCode::from(code),
        Err(error) => {
            eprintln!("nemo-faster-whisper-worker launcher: {}", error.message);
            ExitCode::from(error.exit_code)
        }
    }
}

fn run() -> Result<u8, LauncherError> {
    let executable = env::current_exe()
        .map_err(|error| LauncherError::internal(format!("cannot locate launcher: {error}")))?;
    let root = if cfg!(windows) {
        executable
            .parent()
            .ok_or_else(|| LauncherError::runtime("launcher has no parent directory"))?
            .to_path_buf()
    } else {
        executable
            .parent()
            .and_then(|path| path.parent())
            .ok_or_else(|| LauncherError::runtime("launcher has no bundle root"))?
            .to_path_buf()
    };

    #[cfg(windows)]
    let python_candidates = vec![root.join("runtime/python/python.exe")];
    #[cfg(not(windows))]
    let python_candidates = {
        let mut candidates = vec![
            root.join("runtime/python/bin/python3"),
            root.join("runtime/python/bin/python"),
        ];
        let python_bin = root.join("runtime/python/bin");
        if let Ok(entries) = fs::read_dir(python_bin) {
            let mut versioned = entries
                .filter_map(Result::ok)
                .map(|entry| entry.path())
                .filter(|path| {
                    path.file_name()
                        .is_some_and(|name| name.to_string_lossy().starts_with("python3."))
                        && path.is_file()
                })
                .collect::<Vec<_>>();
            versioned.sort();
            versioned.reverse();
            let _ = candidates.splice(1..1, versioned);
        }
        candidates
    };
    let python = python_candidates
        .into_iter()
        .find(|path| path.is_file())
        .ok_or_else(|| {
            LauncherError::runtime("private CPython runtime is missing from the bundle")
        })?;

    let package_root = root.join("worker");
    let site_packages = root.join("runtime/site-packages");
    let mut python_path = vec![package_root];
    if site_packages.is_dir() {
        python_path.push(site_packages);
    }
    let joined = env::join_paths(python_path).map_err(|error| {
        LauncherError::internal(format!("invalid bundled Python paths: {error}"))
    })?;

    let mut command = Command::new(python);
    // Isolated mode ignores PYTHONPATH. Pass private paths through a dedicated
    // environment variable and add them explicitly before run_module.
    command.arg("-I").arg("-c").arg(PYTHON_BOOTSTRAP);
    command.env("NEMO_WORKER_PRIVATE_PATH", joined);
    command.args(env::args_os().skip(1));
    command.env("PYTHONNOUSERSITE", "1");
    command.env("PYTHONDONTWRITEBYTECODE", "1");

    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        let error = command.exec();
        Err(LauncherError::runtime(format!(
            "cannot replace launcher with private CPython: {error}"
        )))
    }

    #[cfg(windows)]
    {
        let status = command.status().map_err(|error| {
            LauncherError::runtime(format!("cannot start private CPython: {error}"))
        })?;
        Ok(status
            .code()
            .map_or(INTERNAL_ERROR, normalize_worker_exit_code))
    }
}

// The helper is used by the Windows launcher, but its pure mapping logic can
// also be unit-tested on non-Windows hosts.
#[cfg(any(windows, test))]
fn normalize_worker_exit_code(code: i32) -> u8 {
    match code {
        0 | 1 | 2 | 10..=16 => code as u8,
        _ => INTERNAL_ERROR,
    }
}

#[cfg(test)]
mod tests {
    use super::{INTERNAL_ERROR, normalize_worker_exit_code};

    #[test]
    fn launcher_only_forwards_codes_defined_by_the_protocol() {
        for code in [0, 1, 2, 10, 11, 12, 13, 14, 15, 16] {
            assert_eq!(normalize_worker_exit_code(code), code as u8);
        }
    }

    #[test]
    fn launcher_maps_undefined_child_statuses_to_internal_error() {
        for code in [-1, 3, 9, 17, 255] {
            assert_eq!(normalize_worker_exit_code(code), INTERNAL_ERROR);
        }
    }
}
