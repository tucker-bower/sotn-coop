"""Manual: an update survives the player starting the launcher meanwhile. Windows only (WSL).

A silent update shows nothing for several seconds, so players click the shortcut again, or have a
second launcher open. Builds two versions of the real installer (the last release's stage, with a
stand-in launcher that opens no window) under another AppId, as test_installer.py does, and
updates one to the other:
  - while the shortcut is clicked as the new files go in, and all through;
  - while a launcher of the old version is still open, closing it or keeping it;
  - while a file can't be replaced.
Each time one version must be whole, and no launcher may find its files gone.

    python3 scripts/test_installer_update.py [--iss FILE]
"""

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

from test_installer import ROOT, iscc, win, windows_temp

APP = '''import os, sys, time
from pathlib import Path
import report
data = Path(__file__).resolve().parents[2] / "data"
data.mkdir(exist_ok=True)
def log(text):
    with open(data / f"log-{os.getpid()}.txt", "a") as f:
        f.write(f"{report.VERSION} {text}\\n")
log("start")
end = time.time() + (60 if "--stay" in sys.argv else 8)
while time.time() < end and not (data / "quit").exists():
    time.sleep(0.1)
try:
    import gameart
    log("whole" if gameart.VERSION == report.VERSION else "mixed")
except ImportError as e:
    log(f"crash {e}")
'''


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--iss", default=ROOT / "installer/sotn-coop.iss", type=Path)
    iss = args.parse_args().iss
    temp = windows_temp().with_name("sotn-coop-update-test")
    shutil.rmtree(temp, ignore_errors=True)
    real = iscc().parent.parent / "SOTN-Coop-release/stage"
    stage, out, home = temp / "stage", temp / "out", temp / "home"
    shutil.copytree(real, stage)
    out.mkdir()
    shutil.copy(iss, temp / "sotn-coop.iss")
    launcher = stage / "app/launcher"
    (launcher / "app.py").write_text(APP)
    for v in ("0.0.1", "0.0.2"):
        for name in ("report.py", "gameart.py"):
            (launcher / name).write_text(f'VERSION = "{v}"\n')
        subprocess.run([str(iscc()), "/Q", f"/DVersion={v}", "/DAppId=SOTN Co-op Update Test", f"/DStage={win(stage)}",
                        f"/DOut={win(out)}", "sotn-coop.iss"], cwd=temp, check=True, stdin=subprocess.DEVNULL)
    failures = []

    def check(ok, what):
        print(("ok   " if ok else "FAIL ") + what, flush=True)
        if not ok:
            failures.append(what)

    def setup(v, *more):  # as launcher/update.py's install() runs it
        return [str(out / f"SOTN-Coop-setup-{v}.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
                "/CLOSEAPPLICATIONS", "/NOLAUNCH=1", "/ONOPEN=close", "/MERGETASKS=!desktopicon", f"/DIR={win(home)}", *more]

    def click(*more):
        try:
            return subprocess.Popen([str(home / "python/pythonw.exe"), win(home) + "\\app\\launcher\\app.py", *more],
                                    cwd=temp, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:  # (not there at this moment)
            return None

    def version(name):
        f = home / "app/launcher" / name
        return f.read_text().split('"')[1] if f.exists() else None

    def update(what, clicking=None, staying=False):
        shutil.rmtree(home / "data", ignore_errors=True)
        subprocess.run(setup("0.0.1"), check=True)
        opened = [click("--stay")] if staying else []
        time.sleep(3)
        began = time.time()
        p = subprocess.Popen(setup("0.0.2", f"/LOG={win(temp)}\\{what.split()[0].strip(':')}.log"))
        while p.poll() is None and time.time() - began < 180:
            if clicking == "always" or clicking == "copying" and version("report.py") == "0.0.2":
                opened.append(click())
            time.sleep(0.5 if clicking == "always" else 0.05)
        print(f"     {what}: the installer took {time.time() - began:.0f} s, exit {p.poll()}")
        (home / "data").mkdir(parents=True, exist_ok=True)
        (home / "data/quit").write_text("")
        for o in opened:
            if o:
                o.wait(90)
        check(not (home / "app.old").exists(), f"{what}: nothing of the old version is left")
        check(p.returncode == 0, f"{what}: the installer finished")
        check(version("report.py") == version("gameart.py") == "0.0.2" and (home / "app/launcher/app.py").exists()
              and (home / "python/pythonw.exe").exists(), f"{what}: the new version is whole")
        logs = [f.read_text() for f in (home / "data").glob("log-*.txt")]
        print("    ", sorted({" / ".join(x.split("\n")[:-1]) for x in logs}))
        check(not any("crash" in x or "mixed" in x for x in logs), f"{what}: no launcher lost its files")

    def keep():
        """The player says no: nothing changes, and the launcher that's open plays on."""
        subprocess.run(setup("0.0.1"), check=True)
        p = click("--stay")
        time.sleep(3)
        code = subprocess.run([x for x in setup("0.0.2") if not x.startswith("/ONOPEN")] + ["/ONOPEN=keep"]).returncode
        check(code != 0 and p.poll() is None, f"kept: the installer stops (exit {code}), the launcher stays open")
        check(version("report.py") == version("gameart.py") == "0.0.1" and not (home / "app.old").exists(), "kept: the old version is whole")
        (home / "data/quit").write_text("")
        p.wait(90)

    def fails():
        """A file that can't be replaced (held open by another program): the old program comes back."""
        shutil.rmtree(home / "data", ignore_errors=True)
        subprocess.run(setup("0.0.1"), check=True)
        held = win(home) + "\\python\\LICENSE.txt"
        ps = subprocess.Popen(["powershell.exe", "-NoProfile", "-Command",
                               f"$f=[IO.File]::Open('{held}','Open','Read','None'); 'held'; Start-Sleep 40; $f.Close()"],
                              stdout=subprocess.PIPE, text=True, cwd="/mnt/c")
        ps.stdout.readline()
        code = subprocess.run(setup("0.0.2")).returncode
        ps.wait()
        check(code != 0, f"failed: the installer gives up (exit {code})")
        check(version("report.py") == version("gameart.py") == "0.0.1" and (home / "app/launcher/app.py").exists()
              and not (home / "app.old").exists(), "failed: the old program is back")
        p = click()
        p.wait(90)
        logs = [f.read_text() for f in (home / "data").glob("log-*.txt")]
        check(len(logs) == 1 and "0.0.1 whole" in logs[0], "failed: and it starts")

    try:
        keep()
        fails()
        update("copying: clicked while the new files go in", clicking="copying")
        update("clicked all through the update", clicking="always")
        update("open: another launcher of the old version", staying=True)
    finally:
        if (home / "unins000.exe").exists():
            subprocess.run([str(home / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES"])
        keep = Path(ROOT / ".env/out/installer_update")
        keep.mkdir(parents=True, exist_ok=True)
        for f in temp.glob("*.log"):
            shutil.copy(f, keep)
        shutil.rmtree(temp, ignore_errors=True)
    print("all passed" if not failures else f"{len(failures)} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
