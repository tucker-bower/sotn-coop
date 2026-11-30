"""SOTN Ultimate's preset on Android (design/ultimate-coop.md, D238): one headless x86_64 emulator,
with 5 GB of memory (the builder peaks at about 2.4 GB), runs the real app's `ultimate` uxdriver
script from a fresh install: the PS1 disc picked on the device, the Saturn and PSP discs in Game
files, then Mods › New preset › SOTN Ultimate. nodejs-mobile and Ultimate's builder.html download
on first use, and the builder runs in the app's own process (launcher/ultimate.py). Then a castle
on the made disc goes past Ultimate's Player Select. Reports land in .env/out/android_ultimate/.

    python android/test_ultimate.py [apk]        (default: the newest .env/android/*.apk)

Needs the dev machine's discs (disks/: the retail PS1 disc, saturn-disc/, sotn.pspus.iso) and
about 5 GB free in the emulator's data partition: each disc is copied in, then its upload deleted.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_pair as tp  # noqa: E402

MEMORY_MB = 5120
OUT = tp.ROOT / ".env" / "out" / "android_ultimate"


def boot(avd, port):
    """test_pair's boot, with the memory the builder needs (the AVD itself is left as it is)."""
    serial = f"emulator-{port}"
    if serial in subprocess.run([tp.ADB, "devices"], capture_output=True, text=True).stdout:
        tp.adb(serial, "emu", "kill", check=False)  # (running with its own memory: start it again)
        time.sleep(5)
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        subprocess.run(["sudo", "-n", "chmod", "666", "/dev/kvm"], check=False)
    subprocess.Popen([tp.EMULATOR, "-avd", avd, "-no-window", "-no-audio", "-no-boot-anim", "-gpu", "swiftshader_indirect",
                      "-no-snapshot-save", "-memory", str(MEMORY_MB), "-port", str(port)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(200):
        if tp.adb(serial, "shell", "getprop", "sys.boot_completed", check=False).strip() == "1":
            return serial
        time.sleep(3)
    raise RuntimeError(f"{avd} didn't boot")


def disc_in(serial, files):
    """Files into the app's discs folder, one at a time: each upload is deleted once copied."""
    for f in files:
        name = Path(f).name
        tp.adb(serial, "push", str(Path(f).resolve()), f"{tp.TMP}/{name}")  # (adb pushes a symlink as one)
        tp.adb(serial, "shell", f"chmod 644 '{tp.TMP}/{name}'")  # (adb shell joins its words: a quoted name)
        tp.as_app(serial, f'cp "{tp.TMP}/{name}" "{tp.PRIV}/discs/{name}"')  # (as_app quotes it in single quotes)
        tp.adb(serial, "shell", f"rm -f '{tp.TMP}/{name}'")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apk = Path(args[0]) if args else max((tp.ROOT / ".env" / "android").glob("*.apk"), key=os.path.getmtime)
    disks = tp.DISC
    saturn = sorted((disks / "saturn-disc").iterdir())
    psp = disks / "sotn.pspus.iso"
    OUT.mkdir(parents=True, exist_ok=True)
    tp.OUT = OUT
    serial = boot(*tp.DEVICES["A"])
    print("booted", serial, flush=True)
    tp.install(serial, apk, {b: disks / b for b in tp.BINS})
    tp.adb(serial, "shell", "rm", "-f", f"{tp.TMP}/*.bin")
    disc_in(serial, [*saturn, psp])
    print("installed, discs in", flush=True)
    sat_cue = next(f.name for f in saturn if f.suffix == ".cue")
    cfg = {"script": "ultimate", "disc": f"discs/{tp.CUE}",
           "env": {"COOP_UX_SATURN": f"{tp.PRIV}/discs/{sat_cue}", "COOP_UX_PSP": f"{tp.PRIV}/discs/{psp.name}",
                   "COOP_PROFILE": "1", "COOP_ONE_PASS": "1", "COOP_DATA_FILE": "data"}}
    (OUT / "coop-ux.json").write_text(json.dumps(cfg))
    tp.put(serial, OUT / "coop-ux.json", f"{tp.PRIV}/coop-ux.json")
    (OUT / "settings.json").write_text("{}")
    tp.as_app(serial, f"rm -rf {tp.PRIV}/data && mkdir -p {tp.PRIV}/data")
    tp.put(serial, OUT / "settings.json", f"{tp.PRIV}/data/settings.json")
    tp.adb(serial, "logcat", "-c")
    tp.adb(serial, "shell", "am", "start", "-n", f"{tp.PKG}/org.kivy.android.PythonActivity")
    result, t0 = None, time.time()
    while result is None and time.time() - t0 < 3600:
        log = tp.adb(serial, "logcat", "-d", "-s", "python:I", check=False)
        for line in log.splitlines():
            if "COOP-UX-DONE" in line and result is None:
                result = json.loads(line.split("COOP-UX-DONE", 1)[1])
            elif "Python for android ended" in line and result is None:  # (it ends after its report too)
                result = {"passed": False, "error": "the app ended:\n" + "\n".join(log.splitlines()[-30:])}
        time.sleep(10)
    tar = subprocess.run([tp.ADB, "-s", serial, "exec-out", f"run-as {tp.PKG} tar c -C {tp.PRIV}/ux ultimate"],
                         capture_output=True).stdout
    subprocess.run(["tar", "x", "-C", str(OUT)], input=tar, check=False)
    (OUT / "logcat.txt").write_text(tp.adb(serial, "logcat", "-d", check=False))
    result = result or {"passed": False, "error": "timed out"}
    print(json.dumps(result, indent=1)[:3000])
    print(f"{'PASSED' if result.get('passed') else 'FAILED'} android_ultimate ({time.time() - t0:.0f} s)")
    return 0 if result.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
