"""Tests that are programs of their own, run by run.py beside the scenarios: the launcher's checks
(no game), its UI flows (launcher/uxdriver.py: the real app, headless) and the patcher's round
trip. One passes when its program exits 0; its output is .env/out/<name>/log.txt, a UI flow's
screens in .env/out/<name>/flow."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI_FLOWS = ("randomizer", "couch", "startup", "boss_rush", "window", "menus")  # (uxdriver's "hud" and streamer flows: by hand)

COMMANDS = {}  # name -> (argv, extra environment); "{out}" in argv: the test's out folder
for _f in sorted((ROOT / "launcher").glob("test_*.py")):
    COMMANDS["launcher_" + _f.stem[len("test_"):]] = ([str(_f)], {})
for _f in sorted((ROOT / "link").glob("test_*.py")):  # the NAT matrix and router port mapping, no games
    COMMANDS["link_" + _f.stem[len("test_"):]] = ([str(_f)], {})
COMMANDS["patcher_round_trip"] = ([str(ROOT / "patcher" / "test_patcher.py")], {})
COMMANDS["patcher_layer"] = ([str(ROOT / "patcher" / "test_layer.py")], {})
COMMANDS["patcher_modded"] = ([str(ROOT / "patcher" / "test_modded.py")], {})
# No fixed DRA address in our code points at something SOTN Ultimate moved (D243): its maps, no game
COMMANDS["sotn_ultimate_fixed_addresses"] = ([str(ROOT / "scripts" / "check_fixed_addresses.py")], {})
for _flow in UI_FLOWS:
    COMMANDS["ui_" + _flow] = ([str(ROOT / "launcher" / "uxdriver.py"), _flow, "--out", "{out}"], {})
# SOTN Ultimate's preset, made for real (design/ultimate-coop.md): its builder runs for minutes, so
# only the full suite (a release) has it
COMMANDS["ui_sotn_ultimate"] = ([str(ROOT / "launcher" / "uxdriver.py"), "ultimate", "--out", "{out}"], {})
COMMANDS["ui_online"] = ([str(ROOT / "launcher" / "uxdriver.py"), "online", "--out", "{out}"], {})
COMMANDS["ui_online_boss_rush"] = (COMMANDS["ui_online"][0], {"COOP_UX_RUSH": "1"})
COMMANDS["ui_online_three_players"] = (COMMANDS["ui_online"][0], {"COOP_UX_PLAYERS": "3"})


def run_command(name):
    """Runs it (each in a fresh data folder: never the player's), writes its report.json."""
    from coop_env import TOOLS
    argv, extra = COMMANDS[name]
    out = TOOLS["out"] / name
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    # on disk, beside the evidence: a flow's data holds disc images (SOTN Ultimate's: 1.4 GB), never /tmp (RAM)
    with tempfile.TemporaryDirectory(prefix="coop-test-", dir=TOOLS["out"], ignore_cleanup_errors=True) as data:
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", COOP_DATA=data, **extra)
        p = subprocess.run([sys.executable] + [a.replace("{out}", str(out / "flow")) for a in argv], env=env,
                           cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    sys.stdout.write(p.stdout)
    tail = "\n".join([line for line in p.stdout.splitlines() if not line.startswith("[")][-12:])
    r = {"passed": p.returncode == 0, "seconds": round(time.time() - started, 1), "checks": [],
         "error": None if p.returncode == 0 else f"exit {p.returncode}:\n{tail}"}
    (out / "report.json").write_text(json.dumps(r, indent=1))
    return r

from scenario import FULL_ONLY  # noqa: E402

FULL_ONLY.add("ui_sotn_ultimate")
FULL_ONLY.add("patcher_round_trip")  # D241: the patch is no game data, and makes our disc: each release, not each PR
FULL_ONLY.add("patcher_modded")  # the shipped hacks are no game data: 0 catches in 76 runs, each release (as D241's round trip)
