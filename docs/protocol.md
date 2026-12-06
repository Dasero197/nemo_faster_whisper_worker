# Protocole Nemo ↔ faster-whisper worker

## Autorité et rétrocompatibilité

Le contrat canonique appartient à Nemo, dans `crates/nemo-asr/src/worker_protocol.rs` et les schémas `crates/nemo-asr/schemas/protocols/vN/`. Les modèles Pydantic présents ici sont les implémentations versionnées de ces contrats. Les JSON Schemas et fixtures du worker sont des miroirs vérifiés par les tests croisés ; ils ne constituent pas une autorité concurrente.

Le numéro passé sur la ligne de commande est une **version de protocole**, pas une version du worker :

```text
nemo-faster-whisper-worker --protocol-version 1 --request-json -
```

Le corps JSON de démarrage est envoyé sur stdin dans cet exemple. Il suit exactement le modèle `WorkerRequestV1`. `--request-json PATH` permet aussi de transmettre un fichier. La valeur de `protocol_version` dans le corps doit correspondre à l'argument CLI ; une divergence est refusée.

Nemo ne fixe aucune version SemVer du worker. Chaque release du worker doit continuer à accepter tous les protocoles déjà publiés. Chaque protocole est conservé dans `protocols/vN/` avec ses modèles immuables, ses fonctions `ingest_*` et ses schémas. Les nouvelles implémentations internes convertissent leurs résultats vers les modèles historiques via ces fonctions d'ingestion/serialisation. Une évolution incompatible crée un nouveau dossier `vN+1`, elle ne modifie jamais les modèles publiés.

La liste `supported_protocol_versions` est exposée par `--capabilities --json` et dans `manifest.json`. Si le numéro demandé est inconnu, le worker termine avec le code **16** (`unsupported_protocol`) sans démarrer l'inférence. Nemo affiche alors une instruction de mise à jour du worker. Un worker très ancien qui ne connaît pas encore l'option `--protocol-version` sera reconnu par Nemo grâce à son erreur d'arguments et traité comme obsolète.

## Requête de démarrage — protocole v1

```json
{
  "protocol_version": 1,
  "request_id": "request-identifier",
  "audio_path": "/path/to/audio.wav",
  "model_path": "/path/to/ctranslate2-model",
  "output_prefix": "/path/to/transcription",
  "threads": 4,
  "language": "auto",
  "initial_prompt": null,
  "options": {},
  "emit_progress": true
}
```

Le modèle Pydantic refuse les champs inconnus, les chemins vides, les threads hors de 1–64, les langues non prises en charge, et les identifiants de requête invalides. `options` est ensuite validé strictement par le modèle d'options interne faster-whisper. Le prompt est fourni séparément des Transcribe Sets.

## Résultat de transcription — protocole v1

Le fichier `<output_prefix>.json` contient le sous-ensemble Whisper consommé par Nemo, plus son marqueur de protocole :

```json
{
  "protocol_version": 1,
  "result": {"language": "fr"},
  "transcription": [
    {
      "timestamps": {"from": "00:00:00.000", "to": "00:00:01.500"},
      "offsets": {"from": 0, "to": 1500},
      "text": "Bonjour Nemo."
    }
  ]
}
```

`offsets` est en millisecondes entières. Chaque segment brut est converti en `TranscriptionSegmentV1` Pydantic avant sérialisation. Le tableau est écrit progressivement dans un temporaire ; le résultat complet est publié atomiquement sans écraser une destination existante. Limites v1 : 64 MiB et 250 000 segments.

## Événements JSON Lines — protocole v1

Chaque ligne est un objet UTF-8 indépendant, terminé par LF et limité à 64 KiB :

```json
{"protocol_version":1,"request_id":"request-identifier","sequence":1,"event":"model_loaded","timestamp_monotonic_ms":1234,"payload":{"model_load_seconds":0.8}}
```

Événements : `started`, `model_loading`, `model_loaded`, `transcription_started`, `segment_processed`, `warning`, `diagnostic`, `result_writing`, `completed`, `failed`.

`sequence` démarre à 1 et augmente de 1. `timestamp_monotonic_ms` est relatif au démarrage du worker, jamais une date civile. Un `segment_processed` est émis exactement une fois par segment consommé et ne contient jamais de texte, de tokens ni de transcription. Le pourcentage estimé reste inférieur à 100 ; seul `completed` avec code de sortie 0 atteste la fin. Le worker n'émet aucun heartbeat. Nemo produit son heartbeat de supervision séparément.

stdout ne contient que le JSONL lorsque `emit_progress=true` dans la requête. Les diagnostics humains sont exclusivement sur stderr.

Les journaux techniques ne sont jamais écrits sur stdout ni stderr : ils sont
écrits dans `worker.log`, avec rotation quotidienne à minuit UTC et conservation
de 14 archives. Le répertoire par défaut est
`${XDG_STATE_HOME:-$HOME/.local/state}/nemo/faster-whisper-worker` sous Linux,
`~/Library/Logs/Nemo/faster-whisper-worker` sous macOS et
`%LOCALAPPDATA%/Nemo/Logs/faster-whisper-worker` sous Windows.
`NEMO_FASTER_WHISPER_LOG_DIR` permet de choisir un répertoire explicite; sinon,
`NEMO_LOG_DIR/faster-whisper-worker` est utilisé si `NEMO_LOG_DIR` est défini.
stderr reste réservé aux diagnostics d'erreur concis du protocole; les traces
Python complètes sont uniquement dans les fichiers journaux.

## Codes de sortie

| Code | Signification |
|---:|---|
| 0 | transcription publiée |
| 2 | arguments/usage invalides (également utilisé par un worker pré-protocole qui rejette `--protocol-version`) |
| 10 | entrée ou options invalides |
| 11 | modèle absent, incomplet ou impossible à charger |
| 12 | runtime faster-whisper indisponible, ou CPython privé impossible à démarrer |
| 13 | transcription échouée |
| 14 | résultat impossible à écrire ou hors limites |
| 15 | environnement natif incompatible |
| 16 | protocole demandé non pris en charge |
| 1 | erreur interne non classée, y compris un code de sortie enfant non défini |

Le launcher retourne les codes définis par ce tableau. Un CPython privé absent
ou un module runtime manquant utilise le code 12; un échec d'import natif utilise
le code 15; les erreurs internes du launcher et tout code enfant non défini
utilisent le code 1. Cette normalisation s'applique également aux statuts
retournés par le worker.


### Native decoding value safety

Protocol v1 normalizes a legacy `best_of: null` request to integer `5`. The
worker never forwards `None` as CTranslate2's `num_hypotheses`. Suppressed token
IDs are normalized to a concrete `list[int]` at the faster-whisper/CTranslate2
boundary. The canonical JSON schema declares `best_of` as an integer.
