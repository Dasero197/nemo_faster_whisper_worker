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

## Portée de la qualification

Le contrôle local valide la suite unitaire/contractuelle, le launcher et le démarrage/import des bibliothèques natives d'un bundle construit. Il ne remplace pas une transcription réelle avec un modèle local sur chaque cible. La qualification de release doit encore exécuter les essais audio et hors ligne décrits dans la spécification du worker avant publication.
