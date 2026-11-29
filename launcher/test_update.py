"""Updates (launcher/update.py, design/launcher-overhaul.md criteria 1 and 2) against a fake GitHub on
localhost: a newer release is found, an older or equal one isn't, no answer means no prompt and
no wait; the installer downloads and is checked against SHA256SUMS.txt, a wrong one is refused;
the installer is started silently over the same folder. Nothing is installed.

    python launcher/test_update.py
"""

import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import update  # noqa: E402

failures = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


class GitHub(BaseHTTPRequestHandler):
    files = {}

    def do_GET(self):
        body = self.files.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def main():
    check(update.version("v0.18.0") == (0, 18, 0) and update.version("0.9") == (0, 9, 0) and update.version("beta") == (),
          "versions read from tags")
    check(update.notes("**New**\n- **Play a randomized castle together.** Make a seed on [sotn.io](https://sotn.io). Then more.\n"
                       "- Fixed `this`.\nPlain text") == ["Play a randomized castle together", "Fixed this"],
          "the changelog: each item's first sentence, without its markup")

    server = HTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    installer = b"MZ the new installer" * 1000

    def publish(tag, sums_for=installer):
        GitHub.files.clear()
        GitHub.files["/latest"] = json.dumps({
            "tag_name": tag, "html_url": base + "/page", "body": "### New\n- **A new thing.** More.",
            "assets": [{"name": update.INSTALLER, "browser_download_url": base + "/setup.exe"},
                       {"name": update.SUMS, "browser_download_url": base + "/sums"}]}).encode()
        GitHub.files["/setup.exe"] = installer
        GitHub.files["/sums"] = f"{hashlib.sha256(sums_for).hexdigest()}  {update.INSTALLER}\n0000  other.apk\n".encode()

    publish("v0.18.0")
    r = update.latest(base + "/latest")
    check(r and r.name == "0.18.0" and update.newer(r, "0.17.0") and not update.newer(r, "0.18.0") and not update.newer(r, "0.19.1"),
          "the latest release: newer than 0.17.0, not than 0.18.0 or 0.19.1")
    check(r.notes == ["A new thing"], "with its changelog")

    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    port = dead.getsockname()[1]
    dead.close()
    t0 = time.time()
    check(update.latest(f"http://127.0.0.1:{port}/latest") is None and time.time() - t0 < update.TIMEOUT + 1,
          "nobody answering: no release, within the timeout")
    check(update.latest(base + "/missing") is None, "not a release: none")

    st = {}
    c = update.Checker(st, "0.17.0", url=base + "/latest", installed=False).start()
    check(c.done and c.result is None and "update_seen" not in st, "a dev checkout never looks")
    c = update.Checker(st, "0.17.0", url=base + "/latest", installed=True).start()
    t0 = time.time()
    while not c.done and time.time() - t0 < 5:
        time.sleep(0.05)
    check(c.result and c.result.name == "0.18.0" and st["update_seen"]["newer"], "installed, it looks in the background and finds 0.18.0")
    st["update_seen"] = {"at": time.time(), "newer": False}
    check(not update.Checker(st, "0.17.0", url=base + "/latest", installed=True).wanted(), "looked within the hour, nothing found: not again")

    with tempfile.TemporaryDirectory() as d:
        seen = []
        path = update.download(r, d, lambda got, of: seen.append(got))
        check(path.read_bytes() == installer and path.name == "SOTN-Coop-setup-0.18.0.exe", "the installer downloads, checked against SHA256SUMS.txt")
        publish("v0.18.0", sums_for=b"something else")
        r2 = update.latest(base + "/latest")
        try:
            update.download(r2, Path(d) / "bad")
            check(False, "a download that doesn't match its checksum is refused")
        except OSError as e:
            check("checksum" in str(e) and not (Path(d) / "bad").exists(), f"a download that doesn't match its checksum is refused, and not kept: {e}")
        r2.assets.pop(update.INSTALLER)
        try:
            update.download(r2, d)
            check(False, "a release without an installer: says so")
        except OSError as e:
            check("release page" in str(e), "a release without an installer: says so")

        os.environ["COOP_INSTALL_ROOT"] = str(Path(d) / "Games" / "sotn-coop")
        os.environ["COOP_UPDATE_DRY"] = str(Path(d) / "args.json")
        update.install(path)
        args = json.loads(Path(os.environ["COOP_UPDATE_DRY"]).read_text())
        check(args[0] == str(path) and "/VERYSILENT" in args and f"/DIR={Path(d) / 'Games' / 'sotn-coop'}" in args,
              "the installer is started silently, over the same folder")
        update.tidy(d)
        check(not path.exists(), "the next version's first start deletes the installer that brought it")

        # The player's one press: Update now downloads and starts the installer, with no second
        # screen to press Update on (playtest 1.0.0)
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        os.environ["COOP_DATA"] = str(Path(d) / "data")
        os.remove(os.environ["COOP_UPDATE_DRY"])
        publish("v0.18.0")
        import app
        import test_ui
        from ui import theme as th
        from ui.widgets import Menus
        (Path(d) / "art").mkdir()
        test_ui.made_up_art(Path(d) / "art")
        inputs = test_ui.Inputs([["ok"]] + [[]] * 100000)
        menus = Menus(inputs, th.Theme(Path(d) / "art"), None)
        said = []
        fake = type("Fake", (), {"plain_menus": lambda self: menus, "ui_wait": lambda self, h, t, task: task(lambda *a: None),
                                 "install_release": lambda self, r: app.Launcher.install_release(self, r),
                                 "settings": {}, "updates": None,
                                 "ui": type("UI", (), {"message": lambda self, *a, **k: said.append(a)})()})()
        try:
            app.Launcher.offer_update(fake, update.latest(base + "/latest"))
            quit_ = False
        except SystemExit:
            quit_ = True
        started = Path(os.environ["COOP_UPDATE_DRY"]).exists()
        check(quit_ and started and not said and inputs.names[-1] == "Downloading version 0.18.0",
              f"Update now: it downloads, starts the installer and quits, with nothing more to press: {inputs.names}, {said}")

        # Install another version (design/older-versions.md)
        def rel(tag, apk=True, exe=True, **k):
            assets = [{"name": update.SUMS, "browser_download_url": base + "/sums"}]
            assets += [{"name": update.INSTALLER, "browser_download_url": base + "/setup.exe"}] if exe else []
            assets += [{"name": update.APK, "browser_download_url": base + "/app.apk"}] if apk else []
            return dict({"tag_name": tag, "html_url": f"{base}/page/{tag}", "published_at": "2026-11-29T01:00:00Z",
                         "body": f"- **Fixed {tag}.**", "assets": assets}, **k)
        GitHub.files["/releases"] = listing = json.dumps([
            rel("v1.4.9"), rel("v1.5.1"), rel("v1.5.2", draft=True), rel("v1.5.3", prerelease=True), rel("v1.5.0", apk=False),
            rel("v0.19.0"), rel("v1.0.0", exe=False), rel("v1.4.10")] + [rel(f"v1.3.{n}") for n in range(9)]).encode()
        pc = update.releases(base + "/releases", android=False)
        names = [r.name for r in pc]
        check(names[:4] == ["1.5.1", "1.5.0", "1.4.10", "1.4.9"] and len(names) == update.LISTED and pc[0].date == "2026-11-29",
              f"another version, on a PC: published ones since 1.0.0 with an installer, newest first, at most {update.LISTED}: {names}")
        phone = [r.name for r in update.releases(base + "/releases", android=True)]
        check(phone == ["1.5.1"], f"on Android: only those since 1.5.0 (one version code) with an APK: {phone}")
        check(update.releases(base + "/missing") is None, "GitHub not answering: None, not an empty list")

        st = {"update_skip": "0.18.0"}
        publish("v0.18.0")
        c = update.Checker(st, "0.17.0", url=base + "/latest", installed=True).start()
        while not c.done:
            time.sleep(0.05)
        check(c.result is None, "a skipped version isn't offered again")
        st = {"update_skip": "0.17.5"}
        c = update.Checker(st, "0.17.0", url=base + "/latest", installed=True).start()
        while not c.done:
            time.sleep(0.05)
        check(c.result and c.result.name == "0.18.0", "a newer one than the skipped one is")

        # Skip this one, in the prompt: two presses right, then OK
        st, saved = {}, []
        app.save_settings = lambda s: saved.append(dict(s))
        menus = Menus(test_ui.Inputs([["right"], ["right"], ["ok"]] + [[]] * 1000), th.Theme(Path(d) / "art"), None)
        fake.plain_menus = lambda self=None: menus
        fake.settings, fake.updates = st, type("U", (), {"result": "something"})()
        fake.install_release = lambda r: said.append(("installed", r.name))
        app.Launcher.offer_update(fake, update.latest(base + "/latest"))
        check(st.get("update_skip") == "0.18.0" and saved and fake.updates.result is None and not said,
              f"Skip this one: saved, not installed, and the home menu stops saying it's out: {st}")

        # Install another version: the one before yours is offered first; going back skips yours
        os.environ["COOP_RELEASES_URL"] = base + "/releases"
        GitHub.files["/releases"] = listing  # (publish() cleared it)
        import report
        app.VERSION = "1.5.1"
        asked = []
        class UI:
            def menu(self, heading, items, about="", sel=0):
                asked.append((heading, [i[0] for i in items], sel))
                return sel
            def confirm(self, heading, text, yes="Yes", no="No"):
                asked.append((heading, text))
                return True
            def message(self, *a, **k):
                said.append(a)
        fake.ui, st = UI(), {"update_skip": "1.5.0"}
        fake.settings = st
        said.clear()
        app.Launcher.other_versions(fake)
        heading, labels, sel = asked[0]
        check(labels[0] == "1.5.1  (yours)" and labels[sel] == "1.5.0" and asked[1][0] == "Install version 1.5.0?"
              and said == [("installed", "1.5.0")] and st["update_skip"] == "1.5.1",
              f"Install another version: picks 1.5.0, before yours; installs it; won't offer 1.5.1 again: {asked}, {said}, {st}")
        app.VERSION = report.VERSION
    server.shutdown()
    print(f"\n{'all passed' if not failures else f'{len(failures)} FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
