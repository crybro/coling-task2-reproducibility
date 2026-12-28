# Technical documentation

COLING 2027 · AIGCTrustDetect Task 2 — binary detection of machine-translated
passages (0 = human original, 1 = machine-generated) across five languages:
Ancient Greek, Arabic, Classical Chinese, Latin and Sanskrit
(7,031 evaluation passages).

## Method overview

The submission is a two-stage cascade built around a zero-shot LLM classifier.

### Stage 1 — prompted LLM classification

- One passage per API session. No conversation carries information between
  passages, so no context can leak across items.
- Frozen per-language prompt templates (`stage1/five_language_config.json`).
  Every prompt is exactly one template with the official passage text
  substituted into the `{text}` slot. No other material is added.
- Recorded run metadata (`logs/stage1/model.json`): model `gpt-6.3-astra`,
  effort `low`, temperature 0, top_p 1. The configuration also records
  per-language prompt-length caps and retry triggers
  (`truncated`, `empty_content`, `unparsed`, `reasoning_collapse`).
- Review pass: when the first judgment is 0 for a language that has a review
  template (`review_if = 0`), a second independent review call is issued, and
  the label changes only when the review returns 1
  (`change_only_if_review = 1`). Sanskrit is routed through a single prompt
  without a separate review.
- The recorded run produced 7,031 first judgments and 2,399 review calls in
  9,430 sessions (`logs/stage1/verified.json`). 36 labels changed during the
  review pass.

### Stage 2 — conservative label correction

A deterministic correction pass adjusted 187 of the 7,031 Stage-1 labels
(184 from 1 to 0, 3 from 0 to 1). The original Stage-2 procedure artifacts
are unavailable; the archived final predictions
(`outputs/archived/prediction.json`, with a byte-identical ZIP copy) are
provided, and `verify.py` checks the transition counts against the packaged
Stage-1 output. No training or threshold selection is part of the replayable
pipeline.

## Material map

| Requirement | Material |
|---|---|
| Reproducible code | `verify.py`, `stage1/replay.py`, `stage1/five_language_config.json`, `stage1/original/` (original driver and reconstruction script) |
| Technical documentation | this file |
| Execution logs | `logs/stage1/predictions.json` (per-passage trace: first judgment, review, label), `logs/stage1/verified.json` (run verification summary), `logs/stage1/pause.json` (single recorded pause), `logs/reconstructed/manifest.json` (provenance manifest), `outputs/` |
| API logs | `logs/stage1/responses.jsonl` — 9,430 saved API results, each with the model name, UTC timestamp, per-prompt SHA-256 and session SHA-256 |

## Evidence that no external data entered the pipeline

The replay (`python -B verify.py --input /path/to/2_test.json`) recomputes
every prompt from the frozen templates and the official input file and checks
each one against the recorded `prompt_sha256` in the API logs. All 9,430
saved prompts match, and all session hashes are distinct. This proves the API
requests contained only the official passages and the frozen templates —
no external data or material was introduced.

`SHA256SUMS` pins every packaged file; `verify.py` refuses to run when any
file differs.
