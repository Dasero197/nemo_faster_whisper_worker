# nemo-faster-whisper-worker

Programme externe autonome utilisé exclusivement par Nemo pour exécuter faster-whisper. Le dépôt est public pour permettre l'audit, les builds et les releases ; il ne constitue ni une CLI ASR générique, ni une API d'intégration tierce garantie.

## Runtime et dépendances qualifiées

**État de la révision source 0.1.0 :** les contraintes de `pyproject.toml` et le fichier `uv.lock` sont maintenant synchronisés. Le lockfile a été régénéré avec `uv lock --upgrade`, puis vérifié avec `uv sync --locked --group dev`. Ne pas modifier `uv.lock` manuellement : toute mise à jour doit être effectuée avec `uv`.

Le worker vérifie les versions du runtime avant de charger un modèle. La révision 0.1.0 demande faster-whisper 1.x à partir de 1.2.1, CTranslate2 4.9.x à partir de 4.9.2, PyAV 18.1.x (strictement inférieur à 19), orjson 3.x à partir de 3.13.0 et Pydantic 2.x à partir de 2.14.4. Les versions exactes résolues sont figées dans `uv.lock` et utilisées pour les builds. PyAV 19 est refusé avec faster-whisper 1.2.1, car cette version amont utilise encore l'argument `metadata_errors` supprimé par PyAV 19.

Le worker normalise également les valeurs natives attendues par CTranslate2 : `best_of` est toujours un entier et les tokens supprimés sont transmis sous forme de `list[int]`. Ces garde-fous sont couverts par des tests de régression.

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

Le fichier `uv.lock` doit être conservé dans le dépôt et commité avec les modifications de dépendances. Les scripts de test, de contrôle et de build refusent de fonctionner sans lui afin de conserver la même résolution que la CI.

Pour archiver le dépôt source (y compris les modifications locales et les fichiers non ignorés) sans inclure `.git`, les fichiers ignorés, les caches ni les sorties temporaires/de build :

```bash
./scripts/archive-repo.sh
```

L'archive `.tar.gz` est créée dans le dossier Téléchargements (`XDG_DOWNLOAD_DIR`, `xdg-user-dir DOWNLOAD` ou `~/Downloads`, dans cet ordre).

Pour installer ce checkout dans le runtime privé faster-whisper reconnu par Nemo :

```bash
./scripts/install-from-source.sh
```

Le script synchronise les dépendances verrouillées dans `${XDG_DATA_HOME:-$HOME/.local/share}/nemo/runtime/asr/faster-whisper/current`. Nemo découvre alors le worker sans configuration de `PATH` ni override. Il refuse de remplacer un runtime préexistant qui n'a pas été créé par cet installateur. Cette installation Linux utilise `uv` et un environnement Python géré par uv ; pour un runtime autonome destiné à une release, utiliser plutôt `build-local`.

Le worker écrit ses journaux techniques uniquement dans des fichiers rotatifs quotidiens (UTC), avec 14 archives conservées. Par défaut, ils se trouvent dans `${XDG_STATE_HOME:-$HOME/.local/state}/nemo/faster-whisper-worker` sous Linux, `~/Library/Logs/Nemo/faster-whisper-worker` sous macOS ou `%LOCALAPPDATA%/Nemo/Logs/faster-whisper-worker` sous Windows. Le répertoire peut être remplacé par `NEMO_FASTER_WHISPER_LOG_DIR` ; à défaut, le worker utilise `$NEMO_LOG_DIR/faster-whisper-worker` si `NEMO_LOG_DIR` est défini.

stdout est réservé aux événements JSONL du protocole ; les messages d'erreur fonctionnels restent concis sur stderr. Aucun journal technique ni traceback n'est écrit dans la console. Pour obtenir les versions des dépendances et les détails DEBUG dans le fichier, lancer par exemple :

```bash
NEMO_FASTER_WHISPER_LOG_LEVEL=DEBUG nemo transcribe <audio-id>
```

Les erreurs techniques sont consignées dans le journal privé avec le type de l'exception et ses frames d'appel, sans recopier l'exception native complète qui peut contenir de gros buffers ou des valeurs sensibles.

Pour construire une archive locale, il faut fournir un runtime CPython standalone déjà extrait et qualifié pour la plateforme native :

```bash
./scripts/build-local.sh \
  --python-runtime /chemin/vers/cpython-standalone \
  --runtime-version VERSION_EXACTE \
  --runtime-revision REVISION_QUALIFIEE
```

Le build installe les dépendances depuis `uv.lock` dans le runtime cible, assemble l'archive, vérifie ses checksums et effectue un smoke test après extraction et relocalisation. Voir [`docs/development.md`](docs/development.md) et [`docs/packaging.md`](docs/packaging.md).

## État des vérifications — 0.1.0

La suite locale a été exécutée avec succès sous Linux x86-64 :

- Compilation syntaxique Python réussie.
- Ruff : aucune erreur.
- Tests Python : 68 réussis.
- Formatage Rust : vérifié.
- Rust Clippy : aucune erreur.
- Tests du launcher Rust : 2 réussis.
- Build Release du launcher : réussi.
- Synchronisation des dépendances avec `uv sync --locked --group dev` : réussie.

Ces résultats valident les contrôles locaux sur Linux. Ils ne constituent pas encore une qualification complète des bundles autonomes sur les quatre plateformes. Les builds natifs, les smoke tests des bundles et les transcriptions réelles avec un modèle local restent à effectuer sur chaque cible officielle.

## Cibles de release

Les quatre cibles prévues sont :

- Linux x86-64 (glibc)
- Windows x86-64
- macOS x86-64 (Intel)
- macOS ARM64 (Apple Silicon)

Chaque cible doit être construite et qualifiée sur son système natif. Aucun cross-build n'est accepté et aucun asset ne doit être publié avant la réussite des contrôles correspondants.

Les cibles non listées ne sont pas publiées comme officiellement supportées.