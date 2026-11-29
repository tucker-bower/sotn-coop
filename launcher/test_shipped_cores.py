"""The emulator cores a release ships are built from the current SwanStation source (#390).

1.4.10's APK shipped an Android core built before patches/swanstation.patch gave the core 16 MB of
RAM and the copy engine, and every online game on Android crashed a few seconds after connecting.
Checks that:
  - scripts/core_stamp.py refuses a core with no stamp or a stale one, and passes a current one;
  - both release builds (android/build.sh, scripts/build_release.sh) check the core they ship;
  - the cores this machine would ship now ($ANDROID_HOME/cores, .env/bin's DLL) pass, where built.
No games run.

    python launcher/test_shipped_cores.py
"""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import core_stamp  # noqa: E402


def main():
    failures = []

    def check(ok, what):
        print(("ok   " if ok else "FAIL ") + what)
        if not ok:
            failures.append(what)

    with tempfile.TemporaryDirectory() as d:
        core = Path(d) / "swanstation_libretro_android.so"
        core.write_bytes(b"\x7fELF")
        check(core_stamp.problem(core) is not None, "a core with no stamp is refused")
        stale = dict(core_stamp.expected(), patch_sha256="0" * 64)   # 1.4.10's: from before the 16 MB patch
        core_stamp.stamp_path(core).write_text(json.dumps(stale))
        check(core_stamp.problem(core) is not None, "a core stamped from an older swanstation.patch is refused")
        core_stamp.stamp_path(core).write_text(json.dumps(core_stamp.expected()))
        check(core_stamp.problem(core) is None, "a core stamped from the current source passes")

    for script, core in (("android/build.sh", "swanstation_libretro_android.so"), ("scripts/build_release.sh", "$DLL")):
        text = (ROOT / script).read_text()
        copies = [m.start() for m in re.finditer(r"^\s*(?:mkdir[^\n]*&& )?cp [^\n]*" + re.escape(core), text, re.M)]
        checks = [m.start() for m in re.finditer(r"core_stamp\.py\" check [^\n]*" + re.escape(core), text)]
        check(bool(copies) and bool(checks) and min(checks) < min(copies), f"{script} checks the core's stamp before shipping it")

    android = Path(os.environ.get("ANDROID_HOME", Path.home() / "android")) / "cores"
    shipped = sorted(android.glob("*/swanstation_libretro_android.so"))
    dll = ROOT / ".env" / "bin" / "swanstation_libretro.dll"
    shipped += [dll] if dll.exists() else []
    if not shipped:
        print("--   no release cores built on this machine: nothing more to check")
    for core in shipped:
        p = core_stamp.problem(core)
        check(p is None, f"{core} is built from the current source" + (f": {p}" if p else ""))

    print("PASS" if not failures else f"FAIL: {len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
