# COLING 2027 · AIGCTrustDetect Task 2

Reproducibility package for the submission, organized by requirement:

1. **Reproducible code** — [verify.py](verify.py), [stage1/replay.py](stage1/replay.py), [prompts](stage1/five_language_config.json), [original driver](stage1/original/run_codex_five_full.py). Replays the recorded run offline and reproduces the packaged Stage-1 output byte for byte.
2. **Technical documentation** — [TECHNICAL.md](TECHNICAL.md), a brief description of the method.
3. **Execution logs** — [per-passage trace](logs/stage1/predictions.json), [run verification](logs/stage1/verified.json), [pause record](logs/stage1/pause.json), [provenance manifest](logs/reconstructed/manifest.json), [outputs](outputs/).
4. **API logs** — [saved API results](logs/stage1/responses.jsonl) (9,430 sessions with per-prompt and per-session SHA-256) plus the replay check that proves no external data entered the requests.

## Offline replay

Use Python 3.12.10 and the original, authorized input file. The input must match the recorded SHA-256.

From the repository root, replace the example path with your local file.

```sh
python -B verify.py --input /path/to/input.json
```

[Stage 1](stage1/replay.py) checks the prompts and replays the saved answers without new model calls. It writes `work/stage1/prediction.json`, which the verifier compares byte for byte with the [packaged output](outputs/stage1/prediction.json). The [archived final predictions](outputs/archived/prediction.json) are the final output after the Stage-2 Arabic classifier.

Running `python -B verify.py` without an input checks archive integrity only.
