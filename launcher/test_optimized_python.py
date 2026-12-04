"""#428: the APK's Python is compiled with -OO (python-for-android), which drops every assert. An
assert that did the work itself never ran there: the emulator's save_state was 32 MB of zeros and
load_state did nothing, so Android's moments (Save history), test castles, boss rush starts and
F9 reports' memory were all blank.

1. No assert in the code the APK ships does anything but check (no calls, but for pure ones).
2. Under -OO, a game's state saves, and loads back."""

import ast
import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# android/build.sh's Python (the stage): what runs on the device
SHIPPED = ([ROOT / "harness" / f"{n}.py" for n in ("emu", "session", "coop_env", "module", "savestates", "bots")]
           + sorted((ROOT / "launcher").glob("*.py")) + sorted((ROOT / "launcher" / "ui").rglob("*.py"))
           + sorted((ROOT / "link").glob("*.py"))
           + [ROOT / "patcher" / f"{n}.py" for n in ("bps", "patcher", "sectors", "layer", "ppf", "randomizer",
                                                     "modded", "sectordiff")]
           + [ROOT / "android" / "main.py"])
PURE = {"len", "isinstance", "all", "any", "hasattr", "callable", "read", "get", "exists", "is_file", "startswith",
        "endswith"}


def name_of(call):
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None


def asserts_that_act():
    found = []
    for path in SHIPPED:
        if path.name.startswith("test_") or not path.exists():
            continue
        for node in ast.walk(ast.parse(path.read_text(), str(path))):
            if isinstance(node, ast.Assert):
                calls = [name_of(c) for c in ast.walk(node.test) if isinstance(c, ast.Call)]
                acts = [c for c in calls if c not in PURE]
                if acts:
                    found.append(f"{path.relative_to(ROOT)}:{node.lineno} calls {acts}")
    return found


GAME = textwrap.dedent("""
    import sys
    sys.path.insert(0, sys.argv[1])
    from emu import Emu
    from module import COOP_DISC
    with Emu(COOP_DISC) as e:
        e.step(600)
        state = e.save_state()
        frame, ram = e.frame, e.read_bytes(0x80000000, 0x200000)
        print("state: %d bytes, %d not zero" % (len(state), len(state) - state.count(0)))
        if state.count(0) > len(state) - 1000:
            print("FAIL: the saved state is blank"); sys.exit(1)
        e.step(300)
        if e.read_bytes(0x80000000, 0x200000) == ram:
            print("FAIL: the game didn't move on"); sys.exit(1)
        e.load_state(state)
        if e.read_bytes(0x80000000, 0x200000) != ram:
            print("FAIL: load_state didn't load: RAM isn't as it was at frame %d" % frame); sys.exit(1)
        print("ok: saved at frame %d, played on, and loaded back" % frame)
""")


def main():
    bad = asserts_that_act()
    for line in bad:
        print("FAIL: an assert that acts (gone under -OO):", line)
    print(f"{len(SHIPPED)} shipped files scanned")
    p = subprocess.run([sys.executable, "-OO", "-c", GAME, str(ROOT / "harness")], cwd=ROOT,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(p.stdout.strip())
    ok = not bad and p.returncode == 0
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
