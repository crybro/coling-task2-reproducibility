"""Offline verification of saved Stage-1 replies. Requires Python 3.10+ only."""
import argparse
import ast
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LOG = ROOT / "logs/stage1"
RECON = ROOT / "logs/reconstructed"
ARCHIVE = ROOT / "outputs/stage1/prediction.json"
WORK = ROOT / "work/stage1"
PUBLISHED_SHA = "9a9f1f8da872c6c091f9dfa7012cf7cb436f6a745fb737a4615c1aaebc613345"


def check(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def replay(test_path, rebuild_log=False, check_only=False):
    proof = read(RECON / "manifest.json")
    sources = {
        "test": test_path, "config": HERE / "five_language_config.json",
        "driver": HERE / "original/run_codex_five_full.py", "published": ARCHIVE,
        **{Path(name).stem: LOG / name for name in (
            "verified.json", "model.json", "pause.json", "predictions.json", "responses.jsonl"
        )},
    }
    for name, path in sources.items():
        check(sha(path.read_bytes()) == proof["sources"][name]["sha256"],
              f"File differs from reconstruction manifest: {name}")
    recon_script = HERE / "original/reconstruct_astra_test.py"
    check(sha(recon_script.read_bytes()) == proof["reconstruction_script_sha256"],
          "Reconstruction script mismatch")
    for name, digest in proof["files_sha256"].items():
        if name in ("by_id.json", "inference.reconstructed.jsonl") and (RECON / name).exists():
            check(sha((RECON / name).read_bytes()) == digest, f"Archived {name} mismatch")

    cfg = read(sources["config"])
    meta = read(sources["model"])
    check(meta["model"] == "gpt-6.3-astra" and meta["effort"] == "low", "Model mismatch")
    check(meta["config"] == proof["sources"]["config"]["sha256"]
          and meta["test"] == proof["sources"]["test"]["sha256"], "Run metadata mismatch")
    check(cfg["review_if"] == 0 and cfg["change_only_if_review"] == 1
          and set(cfg["review_templates"]) == set(cfg["templates"]) - {"Sanskrit"},
          "Unexpected review policy")
    rows = read(test_path)
    index = {r["id"]: r for r in rows}
    check(len(index) == len(rows) == 7031, "Wrong or duplicate passage IDs")
    replies = {sid: {} for sid in index}
    sessions = set()
    original_lines = sources["responses"].read_bytes().splitlines()
    check(len(original_lines) == 9430, "Unexpected reply count")
    for i, raw in enumerate(original_lines, 1):
        r = json.loads(raw)
        sid, step = r["id"], r["stage"]
        msg = f"Saved result line {i}"
        check(sid in index and step in ("first", "review"), msg + " invalid key")
        check(step not in replies[sid] and r["session_sha256"] not in sessions,
              msg + " repeated key or session")
        check(r["done"] is True and r["attempt"] == 1 and r["model"] == meta["model"],
              msg + " incomplete or unexpected record")
        sessions.add(r["session_sha256"])
        item = index[sid]
        template = cfg["templates" if step == "first" else "review_templates"][item["language"]]
        prompt = template.replace("{text}", item["text"])
        check(sha(prompt.encode("utf-8")) == r["prompt_sha256"], msg + " prompt mismatch")
        answer = r["answer"].strip()
        check(answer in ("0", "1") and type(r["label"]) is int and int(answer) == r["label"],
              msg + " label mismatch")
        replies[sid][step] = (i, int(answer))

    trace, output, by_id = [], [], {}
    for sid, item in index.items():
        saved = replies[sid]
        check("first" in saved, "Missing first judgment")
        first_line, x = saved["first"]
        review_line, y = saved.get("review", (None, None))
        needs_review = x == 0 and item["language"] in cfg["review_templates"]
        check(needs_review == ("review" in saved), "Missing or extra review")
        check(not needs_review or first_line < review_line, "Out-of-order review")
        label = 1 if needs_review and y == 1 else x
        trace.append(dict(id=sid, p5=x, review=y, label=label))
        output.append(dict(id=sid, label=label))
        by_id[sid] = dict(first_line=first_line, review_line=review_line, final_label=label)

    check(trace == read(sources["predictions"]), "Stage-1 per-item trace mismatch")
    if (RECON / "by_id.json").exists():
        check(by_id == read(RECON / "by_id.json"), "Reconstructed index mismatch")
    blob = (json.dumps(output, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    check(sha(blob) == PUBLISHED_SHA and blob == ARCHIVE.read_bytes(), "Stage-1 output mismatch")
    if not check_only:
        WORK.mkdir(parents=True, exist_ok=True)
        (WORK / "prediction.json").write_bytes(blob)
    if rebuild_log:
        # Derive the instruction separately. It was not hashed with the user messages.
        tree = ast.parse(sources["driver"].read_text(encoding="utf-8-sig"))
        instruction, = [ast.literal_eval(node.value) for node in ast.walk(tree)
                        if isinstance(node, ast.keyword) and node.arg == "developerInstructions"]
        name = "inference.reconstructed.jsonl"
        digest = hashlib.sha256()
        with (WORK / name).open("wb") as stream:
            for i, raw in enumerate(original_lines, 1):
                r = json.loads(raw)
                sid, step = r["id"], r["stage"]
                item = index[sid]
                field = "templates" if step == "first" else "review_templates"
                message = cfg[field][item["language"]].replace("{text}", item["text"])
                entry = dict(kind="reconstructed_from_saved_result_not_raw_api_log",
                             id=sid, stage=step, language=item["language"], source_line=i,
                             source_line_sha256_without_eol=sha(raw),
                             reconstructed_user_text=message, user_text_sha256_verified=True,
                             developer_instructions_from_driver=instruction, saved_result=r,
                             final_label_from_prediction_file=by_id[sid]["final_label"])
                line = (json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
                stream.write(line)
                digest.update(line)
        check(digest.hexdigest() == proof["files_sha256"][name], "Rebuilt message digest mismatch")
        print("Verified reconstructed messages", digest.hexdigest())
    print(f"Verified {len(output)} first judgments, {len(sessions) - len(output)} reviews, "
          f"{len(sessions)} user message hashes and {len(output)} Stage-1 predictions.")
    print("Stage-1 SHA-256", sha(blob))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Original official 2_test.json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rebuild-log", action="store_true", help="Also write restricted reconstructed messages")
    mode.add_argument("--check-only", action="store_true", help="Verify the reply archive without writing output")
    args = parser.parse_args()
    replay(args.input, args.rebuild_log, args.check_only)
