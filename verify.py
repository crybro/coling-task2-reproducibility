"""Validate the archive offline. Supply --input for the Stage-1 replay."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def labels(path):
    seq = read(path)
    check(isinstance(seq, list) and len(seq) == 7031, "Unexpected count")
    index = {}
    for r in seq:
        check(set(r) == {"id", "label"} and isinstance(r["id"], str) and
              type(r["label"]) is int and r["label"] in (0, 1), "Invalid prediction")
        check(r["id"] not in index, "Duplicate id")
        index[r["id"]] = r["label"]
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Authorized official 2_test.json")
    args = parser.parse_args()
    manifest = (ROOT / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    for line in manifest:
        digest, rel = line.split("  ", 1)
        path = (ROOT / rel).resolve()
        check(ROOT in path.parents and sha256(path.read_bytes()).hexdigest() == digest, rel)
    print(f"Checksum verification passed for {len(manifest)} files.", flush=True)
    first = ROOT / "outputs/stage1/prediction.json"
    archive = ROOT / "outputs/archived/prediction.json"
    with ZipFile(archive.with_suffix(".zip")) as package:
        check(package.namelist() == ["prediction.json"] and
              package.read("prediction.json") == archive.read_bytes(), "Archived ZIP mismatch")
    a, b = labels(first), labels(archive)
    check(list(a) == list(b), "ID alignment mismatch")
    counts = Counter((a[i], b[i]) for i in a)
    check(counts == {(0, 0): 3329, (0, 1): 3, (1, 0): 184, (1, 1): 3515}, "Transition mismatch")
    print("7,031 IDs aligned. 184 changes from 1 to 0 and 3 changes from 0 to 1.", flush=True)
    if args.input is None:
        return
    raw = str(args.input.resolve(strict=True))
    subprocess.run([sys.executable, "-B", "stage1/replay.py", "--input", raw],
                   check=True, cwd=ROOT)


if __name__ == "__main__":
    main()
