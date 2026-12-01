"""
The held-out gate (Renxi, letter of 1 December 2026, 12:13, point 4.8): "The scripts should keep refusing held-out
seeds until the frozen commit is tagged."

is_open() is True only when ALL of these hold, checked by git itself at the moment of the call:
  * this directory is inside a git work tree;
  * HEAD is exactly the commit that carries the freeze tag FREEZE_TAG;
  * the work tree has no change against HEAD, tracked or untracked, under the scripts and config directories
    (results may be written; nothing that computes them may differ from the frozen commit).
Anything else, including a missing git, keeps the gate closed.  There is no override: no flag, no environment
variable.  Opening the gate means tagging the frozen commit, which both authors sign.
"""
import subprocess
from pathlib import Path

FREEZE_TAG = "dca-v2.3-freeze"
HERE = Path(__file__).resolve().parent
GUARDED = ("scripts", "config")          # relative to the section_vi_v4 directory


def _git(*args):
    r = subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout.strip()


def why_closed():
    """None when the gate is open; otherwise the reason it is closed."""
    try:
        rc, out = _git("rev-parse", "--is-inside-work-tree")
        if rc != 0 or out != "true":
            return "not inside a git work tree"
        rc, head = _git("rev-parse", "HEAD")
        if rc != 0:
            return "no commit"
        rc, tagged = _git("rev-list", "-n", "1", FREEZE_TAG)
        if rc != 0:
            return f"no tag {FREEZE_TAG}"
        if tagged != head:
            return f"HEAD is not the commit tagged {FREEZE_TAG}"
        base = HERE.parent
        paths = [str(base / g) for g in GUARDED if (base / g).exists()]     # absolute: git reads a relative
        rc, dirty = _git("status", "--porcelain", "--untracked-files=all", "--", *paths)   # pathspec from cwd
        dirty = [l for l in dirty.splitlines()            # Python's own bytecode cache is not code
                 if "__pycache__/" not in l and not l.rstrip().endswith(".pyc")]
        if rc != 0 or dirty:
            return "the scripts or the configuration differ from the frozen commit"
        return None
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return f"git not usable: {type(e).__name__}"


def is_open():
    return why_closed() is None


if __name__ == "__main__":
    w = why_closed()
    print("held-out gate: OPEN" if w is None else f"held-out gate: closed ({w})")
