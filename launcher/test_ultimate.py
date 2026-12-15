"""The SOTN Ultimate preset (launcher/ultimate.py, design/ultimate-coop.md, D238) without discs:
the pin, the pinned downloads against a fake server on localhost (a wrong one is refused), the
preset in the library (named, compared, refused when a disc is missing or the version moved on),
and ultimate_builder.mjs's protocol, run by Node on a tiny page laid out as Ultimate's builder.html
(its "latin1" decoder too, which nodejs-mobile needs). The real builder on the real discs is
scripts/build_ultimate.py's job.

    python launcher/test_ultimate.py
"""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "patcher")]
os.environ["COOP_DATA"] = tempfile.mkdtemp(prefix="coop-ult-")

import library  # noqa: E402
import ultimate  # noqa: E402

failures = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


# --- the pin
pin = ultimate.PIN
check(pin["builder"]["url"].endswith(f"/download/{pin['tag']}/builder.html") and pin["tag"] == f"v{pin['version']}",
      f"the pin names one Ultimate release, v{pin['version']}, and its own builder.html")
check(len(pin["disc"]["md5"]) == 32 and len(pin["commit"]) == 40 and len(pin["node"]["sha256"]) == 64,
      "the pin has the disc's MD5, the source commit and nodejs-mobile's SHA-256")
check("{abi}" in pin["node"]["member"], "nodejs-mobile's library is picked by the phone's ABI")

# --- the pinned downloads, from a fake server
FILES = {}


class Serve(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        data = FILES.get(self.path.rsplit("/", 1)[1])
        self.send_response(200 if data is not None else 404)
        self.send_header("Content-Length", str(len(data or b"")))
        self.end_headers()
        self.wfile.write(data or b"")

    def log_message(self, *a):
        pass


s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
server = HTTPServer(("127.0.0.1", port), Serve)
threading.Thread(target=server.serve_forever, daemon=True).start()
os.environ["COOP_ULTIMATE_MIRROR"] = f"http://127.0.0.1:{port}/"

FILES["builder.html"] = b"<html>not the one</html>"
try:
    ultimate.get_tools()
    check(False, "a builder.html with another checksum is refused")
except ultimate.UltimateError as e:
    check("checksum" in str(e) and not ultimate.builder_path().exists(),
          f"a builder.html with another checksum is refused, and not kept ({e})")
page = b"<html>the pinned page</html>"
FILES["builder.html"] = page
real = dict(pin["builder"])
pin["builder"]["sha256"] = hashlib.sha256(page).hexdigest()
try:
    ultimate.get_tools()
    check(ultimate.builder_path().read_bytes() == page and ultimate._ok(ultimate.builder_path(), pin["builder"]["sha256"]),
          "the pinned builder.html downloads, is checked and kept")
except ultimate.UltimateError as e:
    check(False, f"the pinned builder.html downloads ({e})")
check(ultimate.tools_ready() == bool(ultimate.node_path()), "ready once the page is here and there's a Node")
ultimate.builder_path().write_bytes(page + b"changed")
check(not ultimate._ok(ultimate.builder_path(), pin["builder"]["sha256"]), "a kept page that changed size isn't trusted")
pin["builder"].update(real)
server.shutdown()

# --- the preset in the library
settings = {}
g = library.add(settings, [library.ultimate_mod()], None)
check(library.is_ultimate(g) and library.name(g) == f"SOTN Ultimate {pin['version']}"
      and library.describe(g) == f"SOTN Ultimate v{pin['version']}",
      f"the preset is named for its Ultimate version ({library.name(g)!r}, partners compare {library.describe(g)!r})")
check(not library.ready(g, 123), "not ready before it's made")
fake_cue = Path(os.environ["COOP_DATA"]) / "x.cue"
fake_cue.write_text("")
g["built"] = {"cue": str(fake_cue), "crc": 1, "patch": ultimate.patch_crc()}
g2 = json.loads(json.dumps(g))
g2["mods"][0]["version"] = "0.9"
check(not library.ready(g2, 123), "a preset made for another Ultimate version is made again")
try:
    library.build_ultimate({"saturn_disc": None, "dxc_iso": None}, library.add(settings, [library.ultimate_mod()]), "x.cue")
    check(False, "without the Saturn and PSP discs, it says what to add")
except ultimate.UltimateError as e:
    check("Saturn" in str(e) and "PSP" in str(e) and "Game files" in str(e), f"without the Saturn and PSP discs, it says what to add ({e})")

# --- ultimate_builder.mjs, on a page laid out as Ultimate's
node = shutil.which("node")
if not node:
    print("skip the runner's protocol: no node here")
else:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "out.bin"
        manifest = {"name": "Fake", "target": {"md5": "x"}}
        fake = f"""<html><body>
<script>var AudioCore = (() => async (m) => ({{}}))();</script>
<script>var SaturnAssets = (() => async (m) => ({{}}))();</script>
<script>// generated
var SotnBuilder = (() => {{
  const disc = {{ IsoFs: {{ open: async (src) => {{ if (src.size < 4) throw new Error("not an ISO 9660 disc image"); return {{ src }}; }} }} }};
  const build = {{ buildDisc: async (discs, patch, m, tools, log) => {{
    log("Applying the patch to your PS1 disc", 1, 2);
    const latin1 = new TextDecoder("latin1").decode(new Uint8Array([0x41, 0x80, 0xe9]));
    log("Checking the finished disc", 2, 2);
    await tools.audio(); await tools.satconv();
    const b = new TextEncoder().encode(latin1 + new TextDecoder("latin1").decode(patch));
    return b; }} }};
  return {{ disc, build }};
}})();
</script>
<script>
const MANIFEST = {json.dumps(manifest)};
const PATCH_B64 = "{__import__('base64').b64encode(b'PATCH').decode()}";
document.getElementById("x");
</script></body></html>"""
        page = tmp / "builder.html"
        page.write_text(fake)
        disc = tmp / "disc.bin"
        disc.write_bytes(b"0123456789")
        log = tmp / "progress.jsonl"
        r = subprocess.run([node, str(HERE / "ultimate_builder.mjs"), page, disc, disc, disc, out], capture_output=True,
                           text=True, env={**os.environ, "ULT_PROGRESS": str(log)})
        lines = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
        check(r.returncode == 0 and lines and lines[-1].get("ok") and [x["step"] for x in lines if "step" in x] ==
              ["Applying the patch to your PS1 disc", "Checking the finished disc"],
              f"the runner reads the page's scripts, manifest and patch, and reports each step to ULT_PROGRESS ({r.stderr[-300:]})")
        check(out.exists() and out.read_text(encoding="utf-8") == "A€éPATCH",
              "its \"latin1\" is WHATWG's windows-1252 (0x80 is the euro sign), as browsers and full-ICU Node decode it")
        tiny = tmp / "tiny.bin"
        tiny.write_bytes(b"x")
        r = subprocess.run([node, str(HERE / "ultimate_builder.mjs"), page, tiny, disc, disc, out], capture_output=True, text=True)
        last = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
        check(r.returncode == 1 and "ISO 9660" in last.get("error", ""), "a builder error comes back as a line, and exit code 1")
        check("is made from" in ultimate._plain("not an ISO 9660 disc image"),
              "and the launcher tells the player which discs Ultimate is made from")

# --- the host reads a joint save's level and XP where its layout has them
from link import jointsave  # noqa: E402
retail, ult = bytearray(0x11CC), bytearray(0x11CC)
struct_ = __import__("struct")
struct_.pack_into("<II", retail, 0x238 + 0x284, 7, 700)
struct_.pack_into("<II", ult, 0x238 + 0x284 + 0x14, 9, 900)
ult[0x238 + 0x330:0x238 + 0x334] = b"SAT3"
check(jointsave.save_fields(bytes(retail))[2:] == (7, 700) and jointsave.save_fields(bytes(ult))[2:] == (9, 900),
      "a joint save's level and XP are read from retail's layout, or Ultimate's (marked SAT3)")
raised = jointsave.with_exp(bytes(ult), 1234)
check(struct_.unpack_from("<I", raised, 0x238 + 0x288 + 0x14)[0] == 1234, "and an Ultimate save's XP is raised where it is")

# --- Saturn Maria and Ultimate Richter while the Ultimate preset in use isn't made for this version
# (an update changed its patch, or making it stopped part-way): disc() is then the plain co-op disc,
# which has retail's Richter and no RIC2.BIN. 1.5.9-1.5.11 made them from it anyway, failing every
# frame, and Game files › Saturn said "ready" with nothing made for Ultimate's game.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import types  # noqa: E402
import app  # noqa: E402
data = Path(os.environ["COOP_DATA"])
for f in ("coop.cue", "saturn.cue"):
    (data / f).write_text("")
st = {"disc": str(data / "coop.cue"), "saturn_disc": str(data / "saturn.cue")}
g3 = library.add(st, [library.ultimate_mod()])
st["game_disc"] = g3["id"]
made, said = [], []
fake = types.SimpleNamespace(settings=st, coop_patch_crc=lambda: 1,
                             ui=types.SimpleNamespace(message=lambda title, text: said.append(text)),
                             ui_wait=lambda title, text, fn: fn(None),
                             make_saturn_characters=lambda disc, coop, ultimate=None: made.append((str(coop), ultimate)))
for name in ("disc", "ultimate_game", "game_disc_unmade", "char_patches", "char_dir", "saturn_maria_blob_path",
             "ultimate_richter_blob_path", "saturn_maria_ready", "ultimate_richter_ready"):
    setattr(fake, name, getattr(app.Launcher, name).__get__(fake))
check(fake.ultimate_game() and fake.game_disc_unmade() and fake.disc() == data / "coop.cue",
      "an Ultimate preset not made for this version: disc() is the plain co-op disc")
if (ultimate.character_patches() / "sat-maria.json").exists():  # (a checkout without build_ultimate.py's: no patches)
    check(not fake.saturn_maria_ready() and not made, "Saturn Maria isn't made for Ultimate's game from the plain co-op disc")
check(not fake.ultimate_richter_ready(), "nor Ultimate Richter (it has no RIC2.BIN)")
app.pick_file, pick = (lambda *a, **k: data / "saturn.cue"), app.pick_file
try:
    app.Launcher.add_saturn(fake)
    check(made == [(str(data / "coop.cue"), False)] and "SOTN Ultimate" in said[-1],
          f"Game files › Saturn makes co-op's, and says Ultimate's disc is made again first ({said[-1:]})")
    built = data / "ult.cue"
    built.write_text("")
    g3["built"] = {"cue": str(built), "crc": 2, "patch": ultimate.patch_crc()}
    made.clear()
    app.Launcher.add_saturn(fake)
    check(made == [(str(data / "coop.cue"), False), (str(built), True)],
          f"with Ultimate's disc made, Game files › Saturn makes Ultimate's game's too, from its disc ({made})")
finally:
    app.pick_file = pick

# --- shipped
for script in ("scripts/build_release.sh", "android/build.sh"):
    text = (HERE.parent / script).read_text()
    check(all(x in text for x in ("patcher/mods/ultimate.json", "ultimate_builder.mjs", "sotn-coop-ultimate-")),
          f"{script} ships the Ultimate pin, the runner and the patch")
    check("out/maria/*.{bps,json}" in text, f"{script} ships the Ultimate Marias' patches only: never a blob, which holds game data")
    check("ultimate/out/maria" in text and "-maria" in text and ultimate.character_patches().name in
          ("maria", f"ultimate-{pin['version']}-maria"), f"{script} ships the Marias built for Ultimate's game, where the launcher looks")
check("libc++_shared.so" in (HERE.parent / "android/build.sh").read_text(), "the APK carries libc++_shared.so for nodejs-mobile")

print(f"{'FAIL' if failures else 'ok'}: {len(failures)} failed")
sys.exit(1 if failures else 0)
