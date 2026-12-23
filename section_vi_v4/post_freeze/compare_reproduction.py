"""
Compare the outputs of reproduce_v2.3.sh with the committed results.

  python3 compare_reproduction.py RESULTS_DIR OUT_DIR

Each committed result file is reported as:
  identical               byte for byte;
  same but script hash    a JSON file equal once the recorded "script_sha256" fields are set aside. Those
                          fields hash the copy of a post-freeze script that ran on 1 December, before its paths
                          became arguments, so they cannot match;
  DIFFERENT / MISSING     anything else. The exit code is 1 if any file is in this class.
"""
import json
import sys
from pathlib import Path

RESULTS, OUT = Path(sys.argv[1]), Path(sys.argv[2])
H = RESULTS / "heldout"
committed = sorted(p for p in H.iterdir() if p.is_file() and p.suffix in (".json", ".txt")
                   and p.name != "e2_records_manifest.json")
committed.append(RESULTS / "independent_replay_at_tag.txt")
committed += [RESULTS / "s2_10_listing.json", RESULTS / "s2_10_listing.txt"]   # development, S2.10 (23 Dec 2026)


def strip(x):
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if k != "script_sha256"}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x


counts, bad = {}, []
for c in committed:
    r = OUT / c.name
    if not r.is_file():
        verdict = "MISSING"
    elif r.read_bytes() == c.read_bytes():
        verdict = "identical"
    elif c.suffix == ".json" and strip(json.loads(r.read_text())) == strip(json.loads(c.read_text())):
        verdict = "same but script hash"
    else:
        verdict = "DIFFERENT"
    counts[verdict] = counts.get(verdict, 0) + 1
    if verdict in ("MISSING", "DIFFERENT"):
        bad.append(c.name)
    print(f"{verdict:<22} {c.relative_to(RESULTS)}")
print(f"\n{len(committed)} committed result files: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
sys.exit(1 if bad else 0)
