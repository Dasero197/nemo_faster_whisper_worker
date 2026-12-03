use std::{
    env,
    process::{Command, ExitCode},
};

#[cfg(not(windows))]
use std::fs;

fn main() -> ExitCode {
    match run() {
        Ok(code) => ExitCode::from(code),
        Err(message) => {
            eprintln!("nemo-faster-whisper-worker launcher: {message}");
            ExitCode::from(12)
        }
    }
}

fn run() -> Result<u8, String> {
    let executable =
        env::current_exe().map_err(|error| format!("cannot locate launcher: {error}"))?;
    let root = if cfg!(windows) {
        executable
            .parent()
            .ok_or("launcher has no parent directory")?
            .to_path_buf()
    } else {
        executable
            .parent()
            .and_then(|path| path.parent())
            .ok_or("launcher has no bundle root")?
            .to_path_buf()
    };

    let mut python_candidates = if cfg!(windows) {
        vec![root.join("runtime/python/python.exe")]
    } else {
        vec![
            root.join("runtime/python/bin/python3"),
            root.join("runtime/python/bin/python"),
        ]
    };
    if !cfg!(windows) {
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
            let _ = python_candidates.splice(1..1, versioned);
        }
    }
    let python = python_candidates
        .into_iter()
        .find(|path| path.is_file())
        .ok_or("private CPython runtime is missing from the bundle")?;

    let package_root = root.join("worker");
    let site_packages = root.join("runtime/site-packages");
    let mut python_path = vec![package_root];
    if site_packages.is_dir() {
        python_path.push(site_packages);
    }
    let joined = env::join_paths(python_path)
        .map_err(|error| format!("invalid bundled Python paths: {error}"))?;

    let mut command = Command::new(python);
    // Isolated mode ignores PYTHONPATH. Pass private paths through a dedicated
    // environment variable and add them explicitly before run_module.
    command
        .arg("-I")
        .arg("-c")
        .arg(
            "import os,runpy,sys; sys.path[:0]=os.environ['NEMO_WORKER_PRIVATE_PATH'].split(os.pathsep); runpy.run_module('nemo_faster_whisper_worker',run_name='__main__')",
        );
    command.env("NEMO_WORKER_PRIVATE_PATH", joined);
    command.args(env::args_os().skip(1));
    command.env("PYTHONNOUSERSITE", "1");
    command.env("PYTHONDONTWRITEBYTECODE", "1");

    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        let error = command.exec();
        Err(format!(
            "cannot replace launcher with private CPython: {error}"
        ))
    }

    #[cfg(windows)]
    {
        let status = command
            .status()
            .map_err(|error| format!("cannot start private CPython: {error}"))?;
        Ok(status.code().unwrap_or(1).clamp(0, 255) as u8)
    }
}
