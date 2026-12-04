# nemo-faster-whisper-worker

Programme externe autonome utilisé exclusivement par Nemo pour exécuter faster-whisper. Le dépôt est public pour permettre l'audit, les builds et les releases ; il ne constitue ni une CLI ASR générique, ni une API d'intégration tierce garantie.

## Contrat et compatibilité

Nemo fixe uniquement une version de protocole, jamais une version du worker. Au lancement, Nemo passe `--protocol-version N` et une requête JSON conforme à cette version. Le worker maintient des adaptateurs rétrocompatibles pour tous les protocoles publiés. Chaque version vit dans `src/nemo_faster_whisper_worker/protocols/vN/` avec ses modèles Pydantic immuables et ses fonctions d'ingestion ; une nouvelle release du worker peut faire évoluer son implémentation interne sans casser les anciens contrats.

Les capacités annoncent les protocoles supportés. Si le protocole demandé est trop récent pour le worker installé, celui-ci retourne le code stable `16` sans lancer la transcription. Voir [`docs/protocol.md`](docs/protocol.md).

## Développement local

`uv` sert uniquement au développement et à la construction. Après le clonage :

```bash
./scripts/setup-dev.sh
./scripts/test.sh
./scripts/check.sh
```

Ces scripts sont disponibles également en PowerShell (`setup-dev.ps1`, `test.ps1`, `check.ps1`). `check.sh` exécute les mêmes contrôles que la CI : syntaxe Python, Ruff, tests unitaires et contractuels, formatage Rust, Clippy, tests et build release du launcher. Pour lancer le worker depuis l'environnement développeur : `./scripts/run-worker.sh --version`.

Le premier `setup-dev` génère `uv.lock` s'il manque. Ce lockfile doit être relu et commité ; les scripts de test, de contrôle et de build refusent de fonctionner sans lui afin de conserver la même résolution que la CI.

Pour installer ce checkout dans le runtime privé faster-whisper reconnu par Nemo :

```bash
./scripts/install-from-source.sh
```

Le script synchronise les dépendances verrouillées dans
`${XDG_DATA_HOME:-$HOME/.local/share}/nemo/runtime/asr/faster-whisper/current`.
Nemo découvre alors le worker sans configuration de `PATH` ni override. Il
refuse de remplacer un runtime préexistant qui n'a pas été créé par cet
installateur. Cette installation Linux utilise `uv` et un environnement Python
géré par uv ; pour un runtime autonome destiné à une release, utiliser plutôt
`build-local`.

Pour construire une archive locale, il faut fournir un runtime CPython standalone déjà extrait et qualifié pour la plateforme native :

```bash
./scripts/build-local.sh \
  --python-runtime /chemin/vers/cpython-standalone \
  --runtime-version VERSION_EXACTE \
  --runtime-revision REVISION_QUALIFIEE
```

Le build installe les dépendances depuis `uv.lock` dans le runtime cible, assemble l'archive, vérifie ses checksums et effectue un smoke test après extraction et relocalisation. Voir [`docs/development.md`](docs/development.md) et [`docs/packaging.md`](docs/packaging.md).

## Cibles de release initiales

- Linux x86-64 (glibc)
- Windows x86-64
- macOS x86-64 (Intel)
- macOS ARM64 (Apple Silicon)

Les cibles non listées ne sont pas publiées comme officiellement supportées.
