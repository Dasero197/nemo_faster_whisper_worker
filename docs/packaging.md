# Packaging du bundle

Le packaging est exécuté par `scripts/build_local.py` (appelé via `scripts/build-local.sh` ou `scripts/build-local.ps1`). `packaging/build.py` reste le constructeur bas niveau : il reçoit un runtime CPython privé et un répertoire `site-packages` déjà provisionné.

Le pipeline de build est natif à chaque cible. Il exporte les dépendances runtime depuis le `uv.lock` commité, puis utilise `uv pip` avec l'interpréteur CPython cible pour installer les wheels verrouillées dans un répertoire temporaire. Il ne copie jamais le `site-packages` du Python développeur dans le bundle. Le worker n'installe rien depuis le réseau à l'exécution.

Le build attend un répertoire `python-build-standalone` déjà extrait et qualifié, fourni via `--python-runtime` ou `NEMO_WORKER_PYTHON_RUNTIME`. Sa version exacte et sa révision de distribution sont enregistrées dans le manifeste. Le constructeur vérifie l'implémentation CPython, la version, l'architecture et l'OS avant de créer l'archive. Aucun URL ou checksum de runtime amont non qualifié n'est inventé ou téléchargé silencieusement.

Après assemblage, le script vérifie les chemins d'archive, les liens symboliques, la présence des fichiers requis, le schéma du manifeste et la couverture/intégrité SHA-256. Il extrait ensuite le bundle dans un répertoire temporaire, supprime les variables d'environnement Python du développeur et lance `--version`, `--capabilities --json` et `--diagnostics --json` depuis un autre répertoire courant. Les imports natifs de faster-whisper, CTranslate2, PyAV, orjson et Pydantic doivent réussir.

Les quatre cibles officielles v1 sont Linux x86-64 glibc, Windows x86-64, macOS Intel x86-64 et macOS Apple Silicon ARM64. Aucun cross-build n'est accepté et aucun asset n'est publié avant la qualification native correspondante. Le smoke test de démarrage n'est pas un substitut à une transcription audio réelle avec un modèle local : celle-ci reste un critère séparé de qualification de release.

Le runtime doit contenir un CPython standard avec GIL, faster-whisper, CTranslate2, PyAV, orjson, Pydantic, les bibliothèques natives nécessaires, le code du worker, `manifest.json`, les licences et les informations de provenance. `uv` n'est pas embarqué.
