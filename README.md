# COLING 2027 · AIGCTrustDetect Task 2

## Offline replay

Use Python 3.12.10 and the original, authorized input file. The input must match the recorded SHA-256.

From the repository root, replace the example path with your local file.

```sh
python -B verify.py --input /path/to/input.json
```

1. [Stage 1](stage1/replay.py) checks the prompts and replays [saved answers](logs/stage1/responses.jsonl) without new model calls. It writes `work/stage1/prediction.json`.
2. The verifier compares the Stage-1 result byte for byte with the [packaged output](outputs/stage1/prediction.json).

The original Stage 2 procedure is unavailable. The [archived final predictions](outputs/archived/prediction.json) are kept for reference.

Running `python -B verify.py` without an input checks archive integrity only.

[Original driver](stage1/original/run_codex_five_full.py) · [Prompts](stage1/five_language_config.json)
