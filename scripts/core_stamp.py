"""Which SwanStation source a built core came from (#390).

The bootstrap writes a stamp next to each core it builds (`<core>.source`): the pinned SwanStation
revision and the hash of patches/swanstation.patch. android/build.sh and scripts/build_release.sh
check the core they ship against the current source, and refuse a stale one. 1.4.10's APK shipped
an Android core built before the patch gave the core 16 MB of RAM and the copy engine, and every
online game on Android crashed on start.

    python3 scripts/core_stamp.py stamp SRC CORE...   (after building CORE from the source tree SRC)
    python3 scripts/core_stamp.py check CORE...       (exit 1 if any CORE isn't from the current source)
"""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATCH = ROOT / "patches" / "swanstation.patch"


def expected():
    """The source every shipped core must be built from: the pinned revision and our patch."""
    rev = re.search(r"^SWANSTATION_REV=(\w+)", (ROOT / "scripts" / "bootstrap.sh").read_text(), re.M).group(1)
    return {"rev": rev, "patch_sha256": hashlib.sha256(PATCH.read_bytes()).hexdigest()}


def stamp_path(core):
    return Path(str(core) + ".source")


def stamp(src, core):
    """Stamps CORE as built from the source tree SRC: it must be at the pinned revision with our patch applied."""
    want = expected()
    head = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    if head != want["rev"]:
        raise SystemExit(f"{src} is at {head[:10]}, not the pinned {want['rev'][:10]}: not stamping {core}")
    if subprocess.run(["git", "-C", str(src), "apply", "--reverse", "--check", str(PATCH)], capture_output=True).returncode:
        raise SystemExit(f"{src} doesn't hold patches/swanstation.patch as it is now: not stamping {core}")
    stamp_path(core).write_text(json.dumps(want) + "\n")


def problem(core):
    """Why CORE mustn't ship, or None if it's from the current source."""
    if not Path(core).exists():
        return f"{core}: missing"
    s = stamp_path(core)
    if not s.exists():
        return f"{core}: no stamp ({s.name}), so its source is unknown: rebuild it (scripts/bootstrap.sh swanstation_android / swanstation_win)"
    try:
        have = json.loads(s.read_text())
    except ValueError:
        return f"{core}: unreadable stamp {s.name}"
    want = expected()
    if have != want:
        return (f"{core}: built from SwanStation {have.get('rev', '?')[:10]} + patch {have.get('patch_sha256', '?')[:12]}, "
                f"but the current source is {want['rev'][:10]} + patch {want['patch_sha256'][:12]}: rebuild it")
    return None


def main(argv):
    if len(argv) >= 3 and argv[0] == "stamp":
        for core in argv[2:]:
            stamp(argv[1], core)
            print(f"stamped {core}")
        return 0
    if len(argv) >= 2 and argv[0] == "check":
        bad = [p for p in map(problem, argv[1:]) if p]
        for p in bad:
            print(f"stale core: {p}", file=sys.stderr)
        return 1 if bad else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
