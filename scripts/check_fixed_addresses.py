#!/usr/bin/env python3
"""Checks that no fixed DRA address in our code points at something SOTN Ultimate moved (D243).

    check_fixed_addresses.py [retail-dra.map ultimate-dra.map]

The module, the characters and the host are built or run on both games, from one source. Ultimate's
DRA moved its code and much of its data (docs/research.md), so a hard-coded DRA address that's
right on retail can be another variable on Ultimate: the partner's body swapped the wrong bytes, and
two Marias read their HUD icons from the wrong table. Each 0x80xxxxxx in code (comments aside) that
falls in DRA is looked up in retail's map, and fails if the symbol holding it is elsewhere in
Ultimate's. A line that says "retail default" is one a build overrides with the tree's own address, and one
that says "both maps" was checked against both by hand.
Without arguments, the maps are this environment's. Exit code 0 = none.
"""

import bisect
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYMBOL = re.compile(r"\s+0x([0-9a-f]{8})\s+([A-Za-z_]\w*)\s*$")
ADDRESS = re.compile(r"0x(80[0-9A-Fa-f]{6})\b")
DRA = (0x800A0000, 0x80140000)  # DRA's image and BSS (main.exe below it didn't move)
SOURCES = ("module/*.c", "module/*.h", "characters/*/*.c", "characters/*/*.h", "link/*.py")


def symbols(path):
    out = {}
    for line in open(path):
        m = SYMBOL.match(line)
        if m:
            out.setdefault(m.group(2), int(m.group(1), 16))
    return out


def code(line, py):
    """The line without its comment."""
    return line.split("#")[0] if py else line.split("//")[0]


def check(retail_map, ultimate_map):
    r, u = symbols(retail_map), symbols(ultimate_map)
    held = sorted((a, n) for n, a in r.items() if DRA[0] <= a < DRA[1])
    starts = [a for a, _ in held]
    bad = []
    for pattern in SOURCES:
        for f in sorted(ROOT.glob(pattern)):
            if f.name.startswith("test_"):
                continue
            for n, line in enumerate(f.read_text(errors="ignore").splitlines(), 1):
                if "retail default" in line or "both maps" in line:
                    continue
                for h in ADDRESS.findall(code(line, f.suffix == ".py")):
                    x = int(h, 16)
                    i = bisect.bisect_right(starts, x) - 1
                    if not DRA[0] <= x < DRA[1] or i < 0:
                        continue
                    at, name = held[i]
                    if name in u and u[name] != at:
                        bad.append(f"{f.relative_to(ROOT)}:{n}: {h} is in {name} (+{x - at:#x}), "
                                   f"at {at:#x} on retail and {u[name]:#x} on Ultimate")
    return bad


def main(argv):
    if len(argv) == 2:
        retail, ultimate = argv
    else:
        sys.path.insert(0, str(ROOT / "harness"))
        from coop_env import REPO  # the decomp
        # where build_ultimate.py writes it, beside its tree (not the disc's folder: with big_files, E:)
        retail, ultimate = REPO / "build/us/dra.map", ROOT / ".env/ultimate/ultimate-dra.map"
    bad = check(retail, ultimate)
    for line in bad:
        print(line, file=sys.stderr)
    print(f"{len(bad)} fixed DRA addresses that SOTN Ultimate moved")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
