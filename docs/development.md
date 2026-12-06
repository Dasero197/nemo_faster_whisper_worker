# Développement local du worker

## Prérequis

- `uv` pour créer et synchroniser l'environnement Python ;
- Rust stable avec `cargo`, `rustfmt` et `clippy` pour les contrôles complets et le launcher ;
- un accès à l'index de paquets configuré pour la première résolution et les mises à jour du lockfile.

Aucun Python global, `pip` ou `uv` ne sera nécessaire à l'utilisateur final : ces outils concernent uniquement le développement et la fabrication de l'archive.

## Initialiser le dépôt

Sous Linux/macOS :

```bash
./scripts/setup-dev.sh
```

Sous PowerShell :

```powershell
.\scripts\setup-dev.ps1
```

Si `uv.lock` n'existe pas encore, le script exécute `uv lock`, puis synchronise l'environnement avec `uv sync --locked --group dev`. Il faut relire et committer `uv.lock`. Les commandes de test, de contrôle et de build refusent de continuer si le lockfile manque : elles ne doivent jamais résoudre silencieusement des dépendances différentes de celles de la CI.

## Mettre à jour les dépendances

Les dépendances runtime sont maintenues dans `pyproject.toml` et résolues
exactement dans `uv.lock`. Pour préparer une release, tenter la dernière
version stable compatible de chaque dépendance, puis régénérer et vérifier le
lockfile :

```bash
uv lock --upgrade
uv sync --locked --group dev
./scripts/check.sh
```

Ne jamais modifier `uv.lock` manuellement. Faster-whisper 1.2.1 est actuellement
qualifié avec CTranslate2 4.9.2 et PyAV 18.1.1 ; PyAV doit rester strictement
inférieur à 19 tant qu'une release faster-whisper publiée ne prend pas en charge
la nouvelle API `av.open`. Le contrôle runtime refuse toute combinaison hors
des plages qualifiées avant le chargement du modèle.

## Installer le checkout dans Nemo

Sous Linux, `scripts/install-from-source.sh` installe le worker et ses
dépendances verrouillées dans le runtime privé faster-whisper de Nemo :

```bash
./scripts/install-from-source.sh
```

La destination par défaut est
`${XDG_DATA_HOME:-$HOME/.local/share}/nemo/runtime/asr/faster-whisper/current`.
Elle correspond au chemin prioritaire recherché par Nemo. Le script ne remplace
pas un runtime déjà présent sauf s'il porte son marqueur d'installation source.
Cette installation nécessite `uv` et n'est pas un bundle autonome de release.

## Lancer le worker en mode développement

Après l'initialisation de l'environnement, la commande du projet est installée dans l'environnement `uv` :

```bash
./scripts/run-worker.sh --version
./scripts/run-worker.sh --capabilities --json
./scripts/run-worker.sh --diagnostics --json
```

PowerShell dispose de l'équivalent `scripts/run-worker.ps1`. Cette commande lance le worker depuis l'environnement développeur ; elle ne simule pas le launcher CPython embarqué. Pour vérifier le vrai bundle autonome, utiliser `build-local` ci-dessous.

## Exécuter les contrôles

```bash
./scripts/test.sh
./scripts/check.sh
```

`test.sh` exécute la suite Python complète (tests unitaires et contractuels). `check.sh` exécute le contrôle commun à la CI : compilation syntaxique Python, Ruff, tests Python, formatage Rust, Clippy, tests du launcher et build release du launcher.

Pour un diagnostic Python seul, lorsque Rust n'est pas installé :

```bash
uv run --locked python scripts/check.py --python-only
```

Cette option ne correspond pas au contrôle CI complet et ne doit pas être utilisée pour déclarer le dépôt qualifié.

Les scripts PowerShell `test.ps1` et `check.ps1` exécutent les mêmes contrôles sous Windows.

## Construire le bundle sur sa plateforme native

Le build autonome exige un répertoire CPython `python-build-standalone` déjà extrait et qualifié pour la cible native. Le worker ne choisit pas lui-même une URL ou un checksum de runtime non qualifié.

Sous Linux/macOS :

```bash
./scripts/build-local.sh \
  --python-runtime /chemin/vers/cpython-standalone \
  --runtime-version VERSION_EXACTE \
  --runtime-revision REVISION_QUALIFIEE
```

Sous PowerShell :

```powershell
.\scripts\build-local.ps1 `
  --python-runtime C:\chemin\vers\cpython-standalone `
  --runtime-version VERSION_EXACTE `
  --runtime-revision REVISION_QUALIFIEE
```

`--target` est facultatif : il est déduit du système et de l'architecture courants. Il peut être précisé pour rendre la commande explicite, mais aucun cross-build n'est autorisé. Les quatre cibles sont construites sur leurs runners natifs.

Le script exporte les exigences runtime depuis `uv.lock`, installe les wheels verrouillées dans un répertoire `site-packages` temporaire avec l'interpréteur CPython cible, assemble l'archive et exécute ensuite :

1. la vérification des chemins, liens, manifeste, schéma et checksums ;
2. l'extraction dans un répertoire temporaire ;
3. `--version`, `--capabilities --json` et `--diagnostics --json` depuis un répertoire courant extérieur au bundle, sans réutiliser le Python du développeur ni son environnement virtuel.

L'archive est écrite dans `dist/`. Le runtime fourni doit correspondre exactement à `--runtime-version`; son architecture et l'OS sont également vérifiés.

## Vérifier la disposition d'un bundle sans embarquer Python

Pour valider rapidement le layout, les chemins attendus, les licences, le manifeste de layout et l'inventaire SHA-256 sans télécharger ni copier CPython, sans installer les wheels et sans compiler le launcher natif :

Sous Linux/macOS :

```bash
./scripts/build-local.sh --layout-only
```

Sous PowerShell :

```powershell
.\scripts\build-local.ps1 --layout-only
```

L'archive est créée dans `dist/layout-only/` avec le suffixe `layout` dans son nom et le fichier `manifest.layout.json`. Elle contient les sources Python du worker, les schémas et les notices de licence, ainsi que des marqueurs indiquant où le launcher et le runtime privé seraient installés.

**Cette archive n'est volontairement pas installable par Nemo et ne doit jamais être publiée comme release.** Elle n'inclut ni CPython, ni site-packages, ni dépendances natives, ni launcher. Elle vérifie uniquement l'assemblage et l'intégrité du layout. La validation du vrai bundle nécessite toujours `build-local` sans `--layout-only`, avec un CPython standalone qualifié et les wheels verrouillées.

## Portée de la qualification

Le contrôle local valide la suite unitaire/contractuelle, le launcher et le démarrage/import des bibliothèques natives d'un bundle construit. Il ne remplace pas une transcription réelle avec un modèle local sur chaque cible. La qualification de release doit encore exécuter les essais audio et hors ligne décrits dans la spécification du worker avant publication.
