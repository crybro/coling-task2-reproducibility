"""Reconstruct the saved application-level inputs of the 2026-12-24 Astra run.
Read-only with respect to every input. No model calls or synthetic missing events.
"""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

OURS = Path(__file__).resolve().parents[1]
RUN = OURS / "results/full_20261224"
OUT = RUN / "codex_reconstruction"
INPUT = {
    "test": OURS.parent / "official/2_test.json",
    "config": OURS / "results/prompt6_full_1000/cascade/five_language_config.json",
    "driver": OURS / "scripts/run_codex_five_full.py",
    "published": RUN / "reports/2a4c945fd86e2be7/codex/prediction.json",
    **{Path(name).stem: RUN / "codex" / name for name in (
        "verified.json", "model.json", "pause.json", "predictions.json", "responses.jsonl"
    )},
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(k):
    return json.loads(INPUT[k].read_text(encoding="utf-8-sig"))


def digest_inputs():
    return {k: sha(f.read_bytes()) for k, f in INPUT.items()}


def unique(k):
    rows = read(k)
    index = {r["id"]: r for r in rows}
    require(len(rows) == len(index) == 7031, f"bad Test ID count in {k}")
    return index


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def reconstruct(folder):
    hashes = digest_inputs()
    meta, verified, pause = read("model"), read("verified"), read("pause")
    require(meta["model"] == verified["model"] == "gpt-6.3-astra", "wrong model")
    require(meta["effort"] == "low" and hashes["config"] == meta["config"], "config mismatch")
    require(hashes["test"] == meta["test"] == verified["input_sha256"], "test mismatch")
    require(hashes["predictions"] == verified["predictions_sha256"], "output mismatch")
    cfg, test, predictions, final = read("config"), unique("test"), unique("predictions"), unique("published")
    require(test.keys() == predictions.keys() == final.keys(), "different ID sets")
    # The original prompt hashes cover only the user message. Keep script-derived
    # instructions separate, since literal RPC payloads cannot be recovered.
    tree = ast.parse(INPUT["driver"].read_text(encoding="utf-8-sig"))
    instruction, = [ast.literal_eval(n.value) for n in ast.walk(tree)
                    if isinstance(n, ast.keyword) and n.arg == "developerInstructions"]
    records = INPUT["responses"].read_bytes().splitlines()
    require(len(records) == verified["sessions"] == 9430, "unexpected response count")
    seen, stages = set(), {k: {} for k in test}
    before = set()
    last_time = None
    data = folder / "inference.reconstructed.jsonl"
    lookup = folder / "by_id.json"
    with data.open("xb") as dest:
        for line, original in enumerate(records, 1):
            r = json.loads(original)
            k, stage, sid = r["id"], r["stage"], r["session_sha256"]
            when = datetime.fromisoformat(r["utc"])
            require(last_time is None or last_time <= when, "record times out of order")
            last_time = when
            if when < datetime.fromisoformat(pause["utc"]):
                require(stage == "first", "unexpected pre-pause stage")
                before.add(k)
            require(r["model"] == meta["model"] and sid not in seen, f"session or model mismatch {line}")
            require(r["done"] and stage not in stages[k], f"duplicate or incomplete reply {line}")
            seen.add(sid)
            item = test[k]
            field = {"first": "templates", "review": "review_templates"}[stage]
            template = cfg[field][item["language"]]
            text = template.replace("{text}", item["text"])
            require(sha(text.encode("utf8")) == r["prompt_sha256"], f"prompt mismatch {line}")
            require(r["answer"].strip() in ("0", "1") and int(r["answer"].strip()) == r["label"],
                    f"saved answer mismatch {line}")
            stages[k][stage] = (line, r["label"])
            entry = {
                "kind": "reconstructed_from_saved_result_not_raw_api_log",
                "id": k, "stage": stage, "language": item["language"],
                "source_line": line, "source_line_sha256_without_eol": sha(original),
                "reconstructed_user_text": text, "user_text_sha256_verified": True,
                "developer_instructions_from_driver": instruction,
                "saved_result": r, "final_label_from_prediction_file": final[k]["label"]
            }
            dest.write((json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf8"))
    by_id = {}
    for k, item in test.items():
        first_line, x = stages[k]["first"]
        review_line, y = stages[k].get("review", (None, None))
        should_review = x == 0 and item["language"] != "Sanskrit"
        require(should_review == (review_line is not None), f"review mismatch {k}")
        require(not should_review or first_line < review_line, f"bad stage order {k}")
        p = predictions[k]
        label = 1 if y == 1 else x
        require((x, y, label) == (p["p5"], p["review"], p["label"]) and label == final[k]["label"],
                f"final prediction mismatch {k}")
        by_id[k] = {"first_line": first_line, "review_line": review_line, "final_label": label}
    write_json(lookup, by_id)
    # Record the observed gap only. Neither pending requests nor failure events
    # are copied into the successful replies or counted as known retries.
    ids = list(test)
    boundary = max(i for i, k in enumerate(ids, 1) if k in before)
    pause_observations = {
        "original_pause_record": pause, "successful_records_before_pause": len(before),
        "last_saved_line_before_pause": len(before), "first_saved_line_after_pause": len(before)+1,
        "highest_test_position_seen_before_pause": boundary,
        "missing_inside_that_prefix": [k for k in ids[:boundary] if k not in before],
        "first_id_saved_after_pause": json.loads(records[len(before)])["id"],
        "timeout_id_recorded_by_driver": None,
        "timeout_attempts_or_other_inflight_requests": "unknown"
    }
    require(digest_inputs() == hashes, "inputs changed during reconstruction")
    manifest = {
        "kind": "partial_reconstruction_only", "original_api_logs_complete": False,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "record_order": "Original responses.jsonl line order, not request start order. 1-based line numbers.",
        "provenance": {
            "saved_result": "All fields of the original saved application result. utc is its record time.",
            "reconstructed_user_text": "Frozen language template and official passage, verified against prompt_sha256.",
            "developer_instructions_from_driver": "Read from the local script, outside the verified user-text digest.",
            "final_label_from_prediction_file": "Final local prediction, added for lookup, not part of model input.",
            "attempt": "Original driver value only. Restarts can omit earlier incomplete requests.",
        },
        "unavailable": ["complete original requests and API responses", "exact send times and global dispatch order",
                        "unfinished requests or unsaved retries", "any unrecorded events or summaries"],
        "recorded_model_metadata": meta,
        "saved_replies": len(records), "distinct_saved_sessions": len(seen),
        "verified_user_texts": len(records), "first": len(test),
        "review": sum("review" in s for s in stages.values()), "verified_final_labels": len(by_id),
        "pause_observations": pause_observations,
        "sources": {k: {"project_path": f.relative_to(OURS.parent).as_posix(), "sha256": hashes[k]}
                    for k, f in INPUT.items()},
        "files_sha256": {f.name: sha(f.read_bytes()) for f in [data, lookup]},
        "reconstruction_script_sha256": sha(Path(__file__).read_bytes())
    }
    write_json(folder / "manifest.json", manifest)
    return manifest


def main():
    if OUT.exists():
        raise FileExistsError(f"Preserving existing files at {OUT}")
    with TemporaryDirectory(dir=RUN, prefix=".audit-build-") as staging:
        folder = Path(staging) / OUT.name
        folder.mkdir()
        (folder / ".gitignore").write_text("*\n", encoding="ascii")
        proof = reconstruct(folder)
        folder.rename(OUT)
    print("Verified", proof["verified_user_texts"], "saved prompts and", proof["verified_final_labels"], "final labels")
    print(proof["pause_observations"])


if __name__ == "__main__":
    main()
