"""Plays the launcher like a person would, and photographs every screen (design/M7b-polish.md).

    python launcher/uxdriver.py couch     [--out DIR]   fresh install: disc, lobby, a new game,
                                                        a controller unplugged, pause, leave
    python launcher/uxdriver.py startup   [--out DIR]   Solo from a fresh install: seconds to the
                                                        first picture and to the title (M12 v1.0)
    python launcher/uxdriver.py window    [--out DIR]   every layout, resized,
                                                        maximized, fullscreen; frame times
    python launcher/uxdriver.py menus     [--out DIR]   every menu-bar item (Windows: through the
                                                        real menu bar's window procedure)
    python launcher/uxdriver.py test_castles [--out DIR]  COOP_DATA with test castles: Solo plays one from its start (D127)
    python launcher/uxdriver.py online    [--out DIR]   two launchers on this PC: one hosts, the
                                                        other types the room code; both play
    python launcher/uxdriver.py characters [--out DIR]  Settings › Game files: wrong discs refused in
                                                        plain words, then the DXC disc adds Maria;
                                                        Maria + Richter play (design/M8 criterion 5)

The real launcher runs, in a fresh data folder, with scripted input injected into its event
queue: keys, controller buttons (virtual controllers, launcher/gameview.Pads.virtual), menu-bar
clicks and typed text. A screenshot is saved each time a new screen appears. Screenshots of the
games are of game data: they go to --out (default .env/out/ux/<script>), never into git.
Exit code 0 = every step happened and every check held."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_OUT = ROOT / ".env" / "out" / "ux"


class Failed(Exception):
    pass


def window_image(hwnd, client=False):
    """One window as Windows draws it, frame and menu bar included (PrintWindow): never brought
    to the front, and nothing else on the screen is captured. client: only its client area (what
    the player sees of the games, under the menu bar)."""
    import ctypes
    from ctypes import wintypes
    from PIL import Image
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    r = wintypes.RECT()
    if client:
        u.GetClientRect(hwnd, ctypes.byref(r))
    else:
        u.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = u.GetWindowDC(hwnd)
    mem = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, w, h)
    g.SelectObject(mem, bmp)
    u.PrintWindow(hwnd, mem, 3 if client else 2)  # PW_RENDERFULLCONTENT (| PW_CLIENTONLY)

    class BMI(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
    bmi = BMI(ctypes.sizeof(BMI), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    g.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    g.DeleteObject(bmp)
    g.DeleteDC(mem)
    u.ReleaseDC(hwnd, hdc)
    return Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1)


class Driver:
    """Hooks pygame.event.get: each call, the next step runs once its condition holds."""

    def __init__(self, steps, out, launcher_cls):
        import pygame
        self.pg = pygame
        self.steps = list(steps)
        self.out = out
        self.heading = None
        self.subtitle = ""
        self.first_seen = {}  # screen -> when it first appeared (perf_counter): the startup script
        self.marks = {}
        self.view = None  # the GameView while the games run
        self.log = []
        self.checks = []
        self.shots = []
        self.inputs = 0
        self.waited = 0
        self.t0 = time.time()
        self.launcher = None
        self._real_get = pygame.event.get
        pygame.event.get = self.get
        drv = self
        orig_init = launcher_cls.__init__

        def init(this, *a, **kw):
            orig_init(this, *a, **kw)
            drv.launcher = this
            drv._hook_display(this.display)
            drv._hook_ui(this.ui)
        launcher_cls.__init__ = init
        self.real_settings = False  # a flow that goes through a new castle's settings sets this
        orig_settings = launcher_cls.new_castle_settings
        # the other flows go straight to the game
        launcher_cls.new_castle_settings = lambda this, *a: orig_settings(this, *a) if drv.real_settings else "start"
        import gameview
        orig_overlay = gameview.GameView.overlay

        def overlay(this, title, *a, **kw):
            drv.screen(title)
            return orig_overlay(this, title, *a, **kw)
        gameview.GameView.overlay = overlay
        orig_view_init = gameview.GameView.__init__

        def view_init(this, *a, **kw):
            orig_view_init(this, *a, **kw)
            drv.view = this
        gameview.GameView.__init__ = view_init
        self.game_frames = 0
        self.intervals = []
        self._last_present = None
        self.fps = {}  # screenshot -> frames per second just before it
        self.perf = {}  # perf script: size -> steady frames per second

    def _hook_ui(self, ui):
        orig = ui.frame
        drv = self

        def frame(heading, subtitle=""):
            drv.screen(heading or "Home")
            drv.subtitle = subtitle
            return orig(heading, subtitle)
        ui.frame = frame
        ui.seen = lambda name, about="": (drv.screen(name), setattr(drv, "subtitle", about))  # the screens in the game's style

    def _hook_display(self, display):
        orig_present, orig_games = display.present, display.present_games
        drv = self

        def present(over_games=False):
            orig_present(over_games)
            drv._maybe_shot()

        def present_games(frames, *a, **kw):
            drv.game_frames += 1
            now = time.perf_counter()
            if drv._last_present is not None:
                drv.intervals.append(now - drv._last_present)
            drv._last_present = now
            drv.screen("Game")
            orig_games(frames, *a, **kw)
            drv._maybe_shot()
        orig_pixels = display.present_pixels

        def present_pixels(*a, **kw):
            orig_pixels(*a, **kw)
            drv._maybe_shot()
        display.present, display.present_games, display.present_pixels = present, present_games, present_pixels

    def screen(self, heading):
        if heading != self.heading:
            self.heading = heading
            self._new = True
            self.first_seen.setdefault(heading, time.perf_counter())

    def _maybe_shot(self, name=None):
        if getattr(self, "_new", False) or name:
            self._new = False
            slug = re.sub(r"[^a-z0-9]+", "-", (name or self.heading or "screen").lower()).strip("-")[:40]
            path = self.out / f"{len(self.shots) + 1:02d}-{slug}.png"
            try:
                self.pg.image.save(self.launcher.display.screenshot(), str(path))
                self.shots.append(path.name)
                recent = self.intervals[-60:]
                if self.heading == "Game" and len(recent) >= 20:
                    self.fps[path.name] = round(len(recent) / sum(recent), 1)
                    self.intervals.clear()
            except Exception as e:  # noqa: BLE001
                self.log.append(f"screenshot failed: {e}")

    def check(self, ok, what, **info):
        self.checks.append({"ok": bool(ok), "what": what, **info})
        print(("ok   " if ok else "FAIL ") + what, info if info else "", flush=True)
        if not ok:
            raise Failed(what)

    # --- the steps

    def post_key(self, key, mod=0):
        pg = self.pg
        pg.event.post(pg.event.Event(pg.KEYDOWN, key=key, mod=mod, unicode="", scancode=0))
        pg.event.post(pg.event.Event(pg.KEYUP, key=key, mod=mod, unicode="", scancode=0))

    def post_pad(self, iid, button):
        pg = self.pg
        pads = self.launcher.pads
        pads.virtual.setdefault(iid, {"name": f"Test controller {iid}", "pressed": set()})
        pg.event.post(pg.event.Event(pg.CONTROLLERBUTTONDOWN, instance_id=iid, button=button))
        pg.event.post(pg.event.Event(pg.CONTROLLERBUTTONUP, instance_id=iid, button=button))

    def get(self, *a, **kw):
        try:
            self.tick()
        except Failed:
            raise
        except Exception as e:  # noqa: BLE001
            self.checks.append({"ok": False, "what": f"step crashed: {e!r}"})
            raise
        return self._real_get(*a, **kw)

    def tick(self):
        if not self.steps or self.launcher is None:
            return
        step = self.steps[0]
        kind, args = step[0], step[1:]
        pg = self.pg
        self.waited += 1
        if self.waited > (args[1] if kind == "until" and len(args) > 1 else 6000):  # ("until", cond, polls)
            self.check(False, f"timed out waiting for {step!r}", heading=self.heading)
        if kind == "screen":
            if not (self.heading and args[0].lower() in self.heading.lower()):
                return
        elif kind == "game_frames":
            if self.game_frames < args[0]:
                return
        elif kind == "wait":
            if self.waited < args[0]:
                return
        elif kind == "until":
            if not args[0](self):
                return
        elif kind == "key":
            self.post_key(args[0], args[1] if len(args) > 1 else 0)
            self.inputs += 1
        elif kind == "pad":
            self.post_pad(*args)
            self.inputs += 1
        elif kind == "hold":
            iid, buttons = args
            self.launcher.pads.virtual[iid]["pressed"] = set(buttons.split("+")) if buttons else set()
        elif kind == "unplug":
            self.launcher.pads.virtual.pop(args[0], None)
            pg.event.post(pg.event.Event(pg.CONTROLLERDEVICEREMOVED, instance_id=args[0]))
        elif kind == "menu":
            mb = self.launcher.menubar
            if mb.ok:
                mb.click(args[0])  # through the real window procedure
            else:
                from winmenu import MENU_EVENT
                pg.event.post(pg.event.Event(MENU_EVENT, action=args[0]))
            self.inputs += 1
        elif kind == "type":
            for ch in args[0]:
                pg.event.post(pg.event.Event(pg.TEXTINPUT, text=ch))
            self.inputs += 1
        elif kind == "type_file":
            p = Path(args[0])
            if not p.exists():
                return
            for ch in p.read_text().strip():
                pg.event.post(pg.event.Event(pg.TEXTINPUT, text=ch))
            self.inputs += 1
        elif kind == "call":
            args[0](self)
        elif kind == "shot":
            self._maybe_shot(args[0])
            audio = getattr(self.launcher, "audio", None)
            if audio is not None and hasattr(audio, "stats"):
                print(f"audio at {args[0]}: {audio.stats()}", flush=True)
        elif kind == "winshot":  # Windows: the whole window, title and menu bar too
            if sys.platform == "win32":
                mb = self.launcher.menubar
                img = window_image(mb.hwnd) if mb.ok else None
                if img:
                    img.save(self.out / f"win-{args[0]}.png")
                    self.shots.append(f"win-{args[0]}.png")
                self.check(mb.ok, "the native menu bar is installed")
        elif kind == "expect":
            self.check(args[0](self), args[1])
        elif kind == "count_inputs":
            self.inputs = 0
        self.log.append({"t": round(time.time() - self.t0, 2), "step": repr(step)[:120], "screen": self.heading})
        self.steps.pop(0)
        self.waited = 0

    def report(self, error=None):
        rep = {"passed": error is None and not self.steps and all(c["ok"] for c in self.checks),
               "error": error, "left": [repr(s)[:100] for s in self.steps], "checks": self.checks,
               "inputs": self.inputs, "shots": self.shots, "fps": self.fps, "perf": self.perf, "log": self.log,
               "seconds": round(time.time() - self.t0, 1)}
        (self.out / "report.json").write_text(json.dumps(rep, indent=1, default=str))
        return rep


def run(script, out, retail_cue=None):
    """Runs one scripted session of the real launcher in this process."""
    out.mkdir(parents=True, exist_ok=True)
    import logging  # the connector's steps (link/connect.py), into the test's output and logcat
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(name)s %(message)s")
    for f in out.glob("*.png"):
        f.unlink()
    if "COOP_DATA" not in os.environ:
        os.environ["COOP_DATA"] = tempfile.mkdtemp(prefix="coop-ux-")
    if retail_cue:
        os.environ["COOP_PICK_FILE"] = str(retail_cue)
    if not (ROOT / "bios" / "openbios-fast.bin").exists():  # a dev checkout: the OpenBIOS the release ships
        sys.path.insert(0, str(ROOT / "harness"))
        from coop_env import TOOLS
        openbios = TOOLS["bios_dir"] / "scph5501.bin"   # OpenBIOS, FASTBOOT (scripts/bootstrap.sh)
        if openbios.exists():
            os.environ.setdefault("COOP_DEV_BIOS", str(openbios))
    dev_patch = ROOT / ".env" / "release" / "sotn-coop.bps"
    if not (ROOT / "patcher" / "sotn-coop.bps").exists() and dev_patch.exists():
        os.environ.setdefault("COOP_PATCH", str(dev_patch))
    sys.path.insert(0, str(HERE))
    if os.environ.get("COOP_UX_BEHIND") and sys.platform == "win32":
        # Windows, while someone uses the PC: our windows are made hidden, put behind every other
        # window, then shown without being activated. Never in the way, and PrintWindow can
        # still read them (an off-screen window isn't drawn at all).
        import ctypes
        import pygame._sdl2.video as video
        real = video.Window

        def behind(title, *a, **kw):
            kw["hidden"] = True
            win = real(title, *a, **kw)
            u = ctypes.windll.user32
            hwnd = u.FindWindowW(None, title)
            u.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 0x13)  # HWND_BOTTOM; no move, size or activation
            u.ShowWindow(hwnd, 8)  # SW_SHOWNA
            return win
        video.Window = behind
        import display
        display.Window = behind
    import app
    import pygame
    steps = SCRIPTS[script](pygame)
    drv = Driver(steps, out, app.Launcher)
    error = None
    try:
        launcher = app.Launcher()
        if os.environ.get("COOP_UX_NO_AUDIO"):
            if launcher.audio is not None:
                launcher.audio.close()  # no device left open either (its thread)
            launcher.audio = None
        try:
            launcher.wizard()
            launcher.home()
        except SystemExit:
            pass
        finally:
            launcher.display.remember()
    except Failed as e:
        error = str(e)
    except Exception as e:  # noqa: BLE001
        import traceback
        error = traceback.format_exc()
        print(error)
    finally:
        pygame.event.get = drv._real_get
    rep = drv.report(error)
    if rep["perf"]:
        print("  frames per second:", rep["perf"])
    print(f"{'PASSED' if rep['passed'] else 'FAILED'} {script}: {len(rep['shots'])} screens, "
          f"{rep['inputs']} inputs after the disc, {rep['seconds']} s  ->  {out}")
    if rep["left"]:
        print("  steps left:", rep["left"][:3])
    return rep


# --- the scripts

def first_run(pg, shot=False):
    """A fresh install's first screen: the PlayStation disc's slot (the picker: COOP_PICK_FILE),
    then Continue once it's attached."""
    return [("screen", "Discs"), *([("shot", "discs-first-run")] if shot else []), ("key", pg.K_RETURN),
            ("until", lambda d: d.launcher.disc() is not None and d.heading == "Discs"), ("shot", "discs-attached"),
            ("key", pg.K_RETURN)]


def _couch(pg, quit_at_end=True):
    A = pg.CONTROLLER_BUTTON_A
    B = pg.CONTROLLER_BUTTON_B
    L = pg.CONTROLLER_BUTTON_DPAD_LEFT
    R = pg.CONTROLLER_BUTTON_DPAD_RIGHT
    in_game = lambda d: d.heading == "Game"
    return [
        *first_run(pg, shot=True),
        ("count_inputs",),
        ("screen", "Home"), ("shot", "home"), ("key", pg.K_DOWN), ("key", pg.K_RETURN),  # Couch co-op (Solo is first)
        ("screen", "Couch co-op"), ("shot", "castle-menu"), ("key", pg.K_RETURN),  # New castle (no castles yet: no Continue)
        ("screen", "Name your castle"), ("pad", 0, A),        # A, empty: named at the game's name entry
        ("screen", "Press a button"), ("shot", "lobby-empty"),
        ("pad", 0, A),                                      # player 1 joins (id 0, like the first real controller)
        ("pad", 101, A),                                      # player 2 joins
        ("wait", 3), ("shot", "lobby-joined"),
        ("pad", 101, B),                                      # player 2 leaves...
        ("wait", 3), ("shot", "lobby-p2-left"),
        ("pad", 101, pg.CONTROLLER_BUTTON_X),                 # ...and comes back (any button)
        ("pad", 0, A), ("wait", 2), ("shot", "lobby-p1-ready"),
        ("pad", 101, L), ("pad", 101, pg.CONTROLLER_BUTTON_DPAD_DOWN), ("wait", 3), ("shot", "lobby-maria-locked"),  # Maria, her Saturn version: no Saturn disc yet
        ("pad", 101, A),                                      # can't be ready as him: it opens the discs
        ("screen", "Discs"), ("shot", "discs-from-lobby"),
        ("key", pg.K_ESCAPE), ("screen", "Press a button"),
        ("expect", lambda d: d.launcher.shortcuts(1), "shortcuts start on"),
        ("pad", 101, pg.CONTROLLER_BUTTON_Y), ("wait", 3), ("shot", "lobby-shortcuts-off"),
        ("expect", lambda d: not d.launcher.shortcuts(1) and d.launcher.shortcuts(0), "Triangle / Y: player 2's shortcuts off, player 1's on"),
        ("pad", 101, R), ("pad", 101, R), ("wait", 3), ("shot", "lobby-richter"),  # past Alucard: Richter
        ("pad", 101, A),                                      # both ready
        ("until", in_game), ("expect", lambda d: d.inputs <= 17, "home to playing in 17 inputs or fewer (12, plus the detours to a locked version, Discs and shortcuts, and back past Alucard)"),
        ("expect", lambda d: d.launcher.characters == [0, 1] and d.launcher.options(0) & 1 and not d.launcher.options(1) & 1,
         "player 1 plays Alucard with shortcuts, player 2 Richter without"),
        ("game_frames", 900), ("shot", "both-games"), ("game_frames", 2000), ("shot", "both-games-later"),
        ("hold", 0, "start"), ("game_frames", 2060), ("hold", 0, ""), ("game_frames", 2200),
        ("unplug", 101),
        ("screen", "controller disconnected"), ("shot", "unplugged"),
        ("pad", 102, A),                                      # any controller: it's player 2's now
        ("until", in_game), ("expect", lambda d: d.launcher.pads.assign[1] == 102, "a new controller takes over player 2"),
        ("game_frames", 2300),
        ("key", pg.K_ESCAPE), ("screen", "Paused"), ("shot", "paused"),
        ("key", pg.K_DOWN), ("key", pg.K_RETURN), ("wait", 3),  # Layout: Automatic -> Side by side
        ("expect", lambda d: d.launcher.settings.get("layout") == "side", "the pause menu changes the layout (View, from a controller)"),
        ("call", lambda d: d.launcher.action("layout:auto")),
        ("key", pg.K_DOWN), ("key", pg.K_DOWN), ("key", pg.K_RETURN),  # Castle rules
        ("screen", "Castle settings"), ("shot", "castle-settings"),
        ("expect", lambda d: __import__("rules").difficulty(d.view.rules) == "Medium", "a new castle is on Medium"),
        ("key", pg.K_RIGHT), ("wait", 3),  # Difficulty: Medium -> Hard
        ("expect", lambda d: (d.view.rules["enemy_hp_player_pct"], d.view.rules["taken_pct"], d.view.rules["exp_pct"]) == (150, 150, 50),
         "Hard, chosen in a game, sets enemy HP, damage taken and XP at once, in the game"),
        ("key", pg.K_RIGHT), ("key", pg.K_RIGHT), *[("key", pg.K_DOWN)] * 4, ("key", pg.K_RIGHT), ("wait", 3), ("shot", "castle-settings-custom"),  # Nightmare, Custom; past the defaults row, XP gain is the third slider
        ("expect", lambda d: d.view.rules["exp_pct"] == 75 and d.view.playthrough.info["rules"]["exp_pct"] == 75
         and d.view.playthrough.info["rules"]["difficulty"] == "Custom",
         "Custom shows the sliders: one moved in a game goes to the game and into the castle"),
        ("key", pg.K_ESCAPE), ("screen", "Paused"),
        *[("key", pg.K_UP)] * 4, ("key", pg.K_RETURN),  # Save and go back to the menu
        ("screen", "Home"), ("shot", "home-again"),
    ] + ([("key", pg.K_UP), ("key", pg.K_RETURN)] if quit_at_end else [])  # Quit


def game_state(d):
    """Game A's g_GameState while a game view is up, else None."""
    v = d.launcher.view
    return v.games[0].read("g_GameState") if v else None


def _boss_rush(pg):
    """Boss rush (docs/design/boss-rush.md): Home > Solo > Boss rush starts at the first boss's
    door, the status bar counting it (1/22)."""
    A = pg.CONTROLLER_BUTTON_A

    def at_first(d):
        from archive import Castle
        rush = [c for c in Castle.all() if c.info.get("rush") is not None]
        g = d.view.games[0] if d.view and d.view.games else None
        if not rush or g is None:
            return False
        p, want = g.mailbox("self_presence"), rush[0].info["start"]
        return [p.stage, p.room_id] == want[:2] and abs(p.x - want[2]) < 16
    return [
        *first_run(pg),
        ("screen", "Home"), ("key", pg.K_RETURN),
        ("call", lambda d: setattr(d, "real_settings", True)),
        ("screen", "Solo"), ("key", pg.K_RETURN),  # New castle
        ("screen", "Name your castle"), ("pad", 0, A),
        ("screen", "Castle settings"), ("shot", "new-castle-settings"),  # Start, Mode, Difficulty...
        ("key", pg.K_DOWN), ("key", pg.K_RIGHT), ("wait", 3), ("shot", "mode-boss-rush"),  # Mode: Story -> Boss rush
        ("key", pg.K_UP), ("key", pg.K_RETURN),  # Start
        ("screen", "Press a button"), ("pad", 0, A), ("pad", 0, A),
        ("until", lambda d: d.heading == "Game"),
        ("until", lambda d: at_first(d) or d.waited > 20000),
        ("call", lambda d: setattr(d, "arrived", d.view.frame)),
        ("until", lambda d: d.view.frame > d.arrived + 700 or d.waited > 20000), ("shot", "first-boss"),
        ("expect", at_first, "the rush starts outside Slogra & Gaibon"),
        ("expect", lambda d: d.view.rush is not None and d.view.rush.text().startswith("Boss rush 1/22"),
         "the status bar counts it: Boss rush 1/22"),
        ("key", pg.K_ESCAPE), ("screen", "Paused"), ("key", pg.K_UP), ("key", pg.K_RETURN),
        ("screen", "Home"), ("key", pg.K_UP), ("key", pg.K_RETURN),  # Quit
    ]


def _startup(pg):
    """design/M12-v1-release.md criterion 6 (the launch black screen, D114): from pressing Solo,
    a picture (the "Starting the game" overlay or the game) within 1 s, and the title screen within
    20 s. Times are wall-clock, at the launcher's real 60 fps."""
    A = pg.CONTROLLER_BUTTON_A

    def mark(d, name):
        d.marks.setdefault(name, time.perf_counter())

    def state(d):
        return d.view.games[0].read("g_GameState") if d.view and d.view.games else None  # between frames (events)

    def title(d):
        if state(d) in (1, 2):  # GAME_TITLE_STATE, GAME_PLAY_STATE (harness/emu.py)
            mark(d, "title")
        return "title" in d.marks

    def report(d):
        t0 = d.marks["pressed"]
        first = min(t for k, t in d.first_seen.items() if k in ("Starting the game", "Game") and t >= t0)
        d.startup = {"picture_s": round(first - t0, 2), "game_picture_s": round(d.first_seen["Game"] - t0, 2),
                     "title_s": round(d.marks["title"] - t0, 2), "title_frame": d.view.frame}
        print("startup:", d.startup, flush=True)
    return [
        *first_run(pg),
        ("screen", "Home"), ("key", pg.K_RETURN),
        ("screen", "Solo"), ("key", pg.K_RETURN),  # New castle (D136)
        ("screen", "Name your castle"), ("pad", 0, A),
        ("screen", "Press a button"), ("pad", 0, A), ("call", lambda d: mark(d, "pressed")), ("pad", 0, A),
        ("until", lambda d: "Game" in d.first_seen), ("shot", "first-picture"),
        ("until", title), ("shot", "title"), ("call", report),
        # #322: margins that hold on a busy machine or one with no audio device (no sound pacing):
        # the app's own picture at once, and the title by the game's frames, not the clock
        ("expect", lambda d: d.startup["picture_s"] <= 1.5, "a picture within 1.5 s of pressing Solo"),
        ("expect", lambda d: d.startup["title_frame"] <= 1300, "the title within 1300 game frames (22 s)"),
        ("key", pg.K_ESCAPE), ("screen", "Paused"), ("wait", 10),
        ("expect", lambda d: _gold(d.launcher.display.games_screenshot()) * 20 < _gold(d.launcher.display.screenshot()),
         "a report's picture from the pause menu is the games, without the menu (it showed the room's IP address)"),
        ("key", pg.K_UP), ("key", pg.K_RETURN),
        ("screen", "Home"), ("key", pg.K_UP), ("key", pg.K_RETURN),  # Quit
    ]


def _gold(surface):
    """How many of a picture's pixels are the menus' gold text (about 232, 200, 120)."""
    import pygame
    small = pygame.transform.scale(surface, (surface.get_width() // 4, surface.get_height() // 4))
    return sum(1 for x in range(small.get_width()) for y in range(small.get_height())
               if (lambda c: c[0] > 190 and 150 < c[1] < 225 and c[2] < 150)(small.get_at((x, y))))


def _window(pg):
    steps = _couch(pg, quit_at_end=False)[:-2]
    i = next(k for k, s in enumerate(steps) if s[0] == "unplug")
    steps = steps[:i]  # into the game, both playing

    for layout in ("side", "stacked", "p1", "p2", "windows", "auto"):
        steps += [("menu", f"layout:{layout}"), ("wait", 20), ("shot", layout)]
    for w, h in ((1280, 720), (1920, 1080), (1080, 1920), (700, 400)):
        steps += [("call", lambda d, w=w, h=h: setattr(d.launcher.display.window, "size", (w, h))),
                  ("wait", 20), ("shot", f"resized-{w}x{h}")]
    steps += [("menu", "fullscreen"), ("wait", 30), ("shot", "fullscreen"), ("menu", "fullscreen"),
              ("call", lambda d: d.launcher.display.window.maximize()), ("wait", 30), ("shot", "maximized"),
              ("key", pg.K_ESCAPE), ("screen", "Paused"), ("key", pg.K_UP), ("key", pg.K_RETURN),
              ("screen", "Home"),
              ("expect", lambda d: d.launcher.settings.get("layout") == "auto", "the layout is remembered"),
              ("key", pg.K_UP), ("key", pg.K_RETURN)]
    return steps


def _menus(pg):
    steps = [*first_run(pg),
             ("screen", "Home"), ("wait", 30), ("winshot", "home")]
    for action, screen in (("help_play", "How to play"), ("help_relics", "Relics and moves"), ("help_online", "Online troubleshooting"),
                           ("keys", "Keyboard keys"), ("about", "About")):
        steps += [("menu", action), ("screen", screen), ("shot", action)]
        if action == "help_play":  # issue 25: longer than the window
            steps += [("key", pg.K_DOWN)] * 40 + [("wait", 5), ("shot", "help_play_end"),
                      ("expect", lambda d: d.launcher.ui.page_top > 0, "the long help page scrolls"),
                      ("key", pg.K_UP), ("wait", 5)]
        steps += [("key", pg.K_RETURN), ("screen", "Home")]
    for action in ("layout:stacked", "netsim:wifi", "netsim:off", "layout:auto"):
        steps += [("menu", action), ("wait", 5)]
    steps += [("expect", lambda d: d.launcher.settings.get("layout") == "auto" and not d.launcher.settings.get("netsim"),
               "View and Developer menu items change the settings")]
    for action, screen in (("savestates", "Savestates"), ("debug_starts", "Debug starts"), ("controllers", "Press a button"),
                           ("new", "New castle"), ("continue", "New castle")):  # who plays first (no castles yet: Continue starts one)
        steps += [("menu", action), ("screen", screen), ("shot", action), ("key", pg.K_ESCAPE),
                  ("screen", "Home")] if screen != "Debug starts" else [
                  ("menu", action), ("until", lambda d: d.heading in ("Debug starts", "Making the debug starts")),
                  ("until", lambda d: d.heading == "Debug starts"), ("shot", action), ("key", pg.K_ESCAPE),
                  ("screen", "Home")]
    def a_castle(d):
        from archive import Castle
        d.castle = Castle.new(name="Rules")

    def saved_rules(d):
        from archive import Castle
        return Castle(d.castle.dir).info.get("rules") or {}
    steps += [("menu", "rules"), ("screen", "Castle settings"), ("key", pg.K_RETURN), ("screen", "Home"),  # no castle yet
              ("call", a_castle), ("menu", "rules"), ("screen", "which castle"), ("key", pg.K_RETURN),
              ("screen", "Castle settings"), ("shot", "rules"), *[("key", pg.K_RIGHT)] * 3,  # Medium, Hard, Nightmare, Custom
              *[("key", pg.K_DOWN)] * 4, ("key", pg.K_RIGHT), ("wait", 3),  # XP gain: Nightmare's 50, then 75
              ("expect", lambda d: saved_rules(d).get("exp_pct") == 75 and saved_rules(d).get("difficulty") == "Custom",
               "Options > Open settings: Custom shows the sliders, and a slider saves to the castle"),
              ("key", pg.K_e), ("key", pg.K_RETURN), ("wait", 3), ("shot", "rules-sharing"),  # E: the Sharing page, One shared level
              ("expect", lambda d: saved_rules(d).get("shared_level") is False, "and a toggle"),
              ("key", pg.K_ESCAPE), ("screen", "which castle"), ("key", pg.K_ESCAPE), ("screen", "Home")]
    def launcher_report(d):
        import zipfile
        from paths import data_dir, reports_dir
        for z in sorted(reports_dir().glob("*.zip"), reverse=True):
            about = json.loads(zipfile.ZipFile(z).read("about.json"))
            logged = "launcher.log" in zipfile.ZipFile(z).namelist() or not (data_dir() / "launcher.log").exists()
            print(f"launcher report {z.name}: {about.get('where')} {about.get('note')!r} log={logged}")
            return about.get("where") == "launcher" and about.get("note") == "ab" and logged
        return False
    steps += [("key", pg.K_F9), ("screen", "Report a problem"), ("shot", "launcher-report"),
              ("type", "ab"), ("key", pg.K_RETURN),
              ("until", lambda d: d.heading in ("Send this report?", "Bug report saved")),
              ("key", pg.K_RETURN),  # Keep it here (the first choice), or OK
              ("until", lambda d: d.heading in ("Bug report kept", "Bug report saved", "Home")),
              ("key", pg.K_RETURN), ("screen", "Home"),
              ("expect", launcher_report, "F9 in the menus saves a launcher report: the note and launcher.log")]
    steps += [("menu", "quit")]
    return steps


def _to_online(pg):
    """Home to Online co-op: after Solo and Couch, or after Solo on Android (no couch there: design/M9)."""
    from platform_android import ANDROID
    return [("key", pg.K_DOWN)] * (1 if ANDROID else 2)


def _picture_lit(d):
    """The game's picture isn't black (its last frame: some pixels lit)."""
    import pygame
    games = d.launcher.display.games
    f = games[0]._last if games else None
    if f is None:
        return False
    small = pygame.transform.scale(f, (64, 48))
    return sum(1 for x in range(64) for y in range(48) if sum(small.get_at((x, y))[:3]) > 60) > 100


def _android_picture(name):
    """On Android, play on to the title and check the game draws (design/M9)."""
    from platform_android import ANDROID
    if not ANDROID:
        return []
    return [("game_frames", 2400), ("shot", name + "-later"),
            ("expect", _picture_lit, "the game draws (the picture isn't black)")]


def _connected(d):
    bar = d.launcher.display._bar_key
    return bar and ("Partner connected" in bar[0][0] or "partners connected" in bar[0][0])


def _online_host(pg, code_file):
    A = pg.CONTROLLER_BUTTON_A

    def write_code(d):
        room = d.host_code = d.launcher.room_code
        Path(code_file).write_text(room)
    before, after = _streamer_steps(lambda d: getattr(d, "host_code", ""))
    return [*first_run(pg),
            ("count_inputs",), *before,
            ("screen", "Home"), *_to_online(pg), ("key", pg.K_RETURN),
            ("screen", "Online co-op"), ("key", pg.K_RETURN),                 # Host
            *(([("call", lambda d: setattr(d, "real_settings", True)),
                 ("screen", "Online co-op: host"), ("key", pg.K_RETURN), ("screen", "Name your castle"), ("key", pg.K_RETURN),
                 ("screen", "Castle settings"), ("key", pg.K_DOWN), ("key", pg.K_RIGHT), ("key", pg.K_UP), ("key", pg.K_RETURN)])  # Mode: Boss rush (D137), Start
              if RUSH else
              [("call", lambda d: setattr(d, "real_settings", True)),
               ("screen", "Online co-op: host"), ("key", pg.K_RETURN), ("screen", "Name your castle"), ("type", "Tucker"),
               ("key", pg.K_RETURN), ("screen", "Castle settings"), *[("key", pg.K_DOWN)] * 5, ("key", pg.K_RIGHT),  # Max players: 3 (under Start, Mode, Mod preset, Difficulty, Back to the defaults)
               *[("key", pg.K_UP)] * 5, ("key", pg.K_RETURN)]
              if PLAYERS == 3 else
              [("screen", "Online co-op: host"), ("key", pg.K_RETURN),       # New castle (D136)
               ("screen", "Name your castle"), ("type", "Tucker"), ("key", pg.K_RETURN)]),
            ("screen", "Press a button"), ("call", write_code), ("shot", "host-waiting"),
            *([("call", _watch_text), ("wait", 10),
               ("expect", lambda d: {"Player 2", "Player 3", "Open"} <= __import__("streamer").drawn and
                "Your partner" not in __import__("streamer").drawn, "the host's lobby has a place for each player (M17)")]
              if PLAYERS == 3 else []),
            ("call", lambda d: d.launcher.settings.__setitem__("show_ping", True)),  # Settings > Show ping
            ("pad", 100, A), ("pad", 100, A),
            # Not after a set number of frames: a slower partner is still starting, and leaves later.
            ("until", lambda d: d.heading == "Game"), ("until", _connected), ("shot", "host-playing"),
            ("expect", lambda d: "Partner connected" in d.launcher.display._bar_key[0][0], "the host sees its partner connected"),
            ("call", lambda d: Path(code_file).with_name("playing.txt").write_text("1")),
            *([("until", lambda d: "2 partners connected" in d.launcher.display._bar_key[0][0] or d.waited > 7200),
               ("shot", "host-three"),
               ("expect", lambda d: "2 partners connected" in d.launcher.display._bar_key[0][0],
                "a third player drops in while the host plays (M17)"),
               ("wait", 1800)] if PLAYERS == 3 else []),  # the third's game starts and plays before we go
            ("until", lambda d: re.fullmatch(r"\d+ ms", d.launcher.display.corner or "") or d.waited > 600),
            ("shot", "host-ping"),
            ("expect", lambda d: re.fullmatch(r"\d+ ms", d.launcher.display.corner or ""),
             "Show ping: the round trip in the top right"),
            *(_rush_online_host() if RUSH else []),
            *_android_picture("host-playing"),
            # The host stays until its partner leaves (a slower partner, a phone, checks later).
            ("until", lambda d: "onnected" not in d.launcher.display._bar_key[0][0] or d.waited > 5000),
            # the game pauses itself to say the partner left (gameview.partner_gone): no Esc
            ("screen", "Paused"),
            ("expect", lambda d: d.launcher.room_code and (("Copy the room code" if STREAMER else f"Room code: {d.launcher.room_code}")
                                                           in d.view.pause_items),
             "the host's pause menu shows the room code (#317), or offers to copy it (streamer mode)"),
            ("key", pg.K_UP), ("key", pg.K_RETURN),
            ("screen", "Online co-op"), ("key", pg.K_ESCAPE), ("screen", "Home"), *after, ("menu", "quit")]


def _online_join(pg, code_file, late=False):
    A = pg.CONTROLLER_BUTTON_A
    before, after = _streamer_steps(lambda d: Path(code_file).read_text().strip() if Path(code_file).exists() else "")
    return [*first_run(pg),
            ("count_inputs",), *before,
            ("screen", "Home"), *_to_online(pg), ("key", pg.K_RETURN),
            ("screen", "Online co-op"), ("key", pg.K_DOWN), ("key", pg.K_RETURN),  # Join your partner
            ("screen", "Join your partner"),
            *[("key", pg.K_BACKSPACE)] * 24,  # the box starts with a code on the clipboard (the host's)
            ("type_file", code_file), ("key", pg.K_RETURN),
            ("screen", "Press a button"), ("shot", "join-lobby"),
            # Tucker's presses on his PC (2026-10-22): A joins, Start readies, on the first real
            # controller (id 0). Not on the lobby's first frame: a press then was lost now and then
            # (the joiner sat on "Press any button", 2026-11-19)
            *([("call", _watch_text), ("until", lambda d: {"Host", "Playing"} <= __import__("streamer").drawn or d.waited > 5000),
               ("shot", "join-room"),
               ("expect", lambda d: {"Host", "Playing", "Alucard"} <= __import__("streamer").drawn,
                "the joiner's lobby shows the host, their character, and that they're playing (M17)"),
               *([("expect", lambda d: "Player 2" in __import__("streamer").drawn, "...and the other joiner")] if late else [])]
              if PLAYERS == 3 else []),
            ("wait", 30), ("pad", 0, A), ("pad", 0, pg.CONTROLLER_BUTTON_START),
            ("until", lambda d: d.heading == "Game"), ("until", _connected), ("shot", "join-playing"),
            ("expect", lambda d: "Partner connected" in d.launcher.display._bar_key[0][0] or
             "2 partners connected" in d.launcher.display._bar_key[0][0], "the joiner sees its partner connected"),
            *([("until", lambda d: "2 partners connected" in d.launcher.display._bar_key[0][0] or d.waited > 7200),
               ("expect", lambda d: "2 partners connected" in d.launcher.display._bar_key[0][0],
                "the joiner hears both partners (M17)"),
               *([] if late else [
                   ("key", pg.K_ESCAPE), ("screen", "Paused"),
                   ("expect", lambda d: "In the room: you and 2 partners" in d.view.pause_items,
                    "the pause menu says who's in (M17)"),
                   ("key", pg.K_ESCAPE), ("screen", "Game")]),
               ("wait", 60 if late else 1500)] if PLAYERS == 3 else []),  # the late one leaves first
            ("wait", 300),  # the host, a little behind, sees the partner too before this one leaves
            ("expect", lambda d: (_received_castle() or "").startswith("Boss rush_" if RUSH else "Tucker_"),
             "the joiner keeps a copy of the host's castle, with the name the host gave it (design/M11)"),
            *(_rush_online_join() if RUSH else []),
            *_android_picture("join-playing"),
            ("key", pg.K_ESCAPE), ("screen", "Paused"),
            ("expect", lambda d: not any(i.startswith("Room code") for i in d.view.pause_items),
             "a joiner's pause menu has no room code"),
            *([("expect", lambda d: not any("2 partners" in i for i in d.view.pause_items),
                "...and not the one who left")] if PLAYERS == 3 and not late else []),
            ("key", pg.K_UP), ("key", pg.K_RETURN),
            ("screen", "Online co-op"),
            *(([("expect", lambda d: any("Rejoin" in t for t in __import__("streamer").drawn), "Rejoin is offered")]) if STREAMER else []),
            ("key", pg.K_ESCAPE), ("screen", "Home"), *after, ("menu", "quit")]


PLAYERS = int(os.environ.get("COOP_UX_PLAYERS", "2"))  # 3: a third launcher drops in (M17 step 6)
RUSH = bool(os.environ.get("COOP_UX_RUSH"))  # online with a boss rush: uxdriver.py online, COOP_UX_RUSH=1 (D137)
STREAMER = bool(os.environ.get("COOP_UX_STREAMER"))  # streamer mode on in both (#327): COOP_UX_STREAMER=1


def _watch_text(d):
    """From here on, every text drawn is kept (streamer.drawn), for a step to look for."""
    import streamer
    streamer.drawn = set()


def _streamer_on(d):
    import streamer
    d.launcher.settings["streamer"] = True
    streamer.on, streamer.drawn = True, set()


def _streamer_steps(code):
    """Streamer mode: on from the start; at the end, no text drawn held the room code."""
    if not STREAMER:
        return [], []

    def clean(d):
        import streamer
        c = code(d)
        return c and not any(c in t or c.replace("-", "") in t for t in streamer.drawn)
    return [("call", _streamer_on)], [("expect", clean, "streamer mode: the room code was never on screen (#327)")]


def _rush_at(d, k):
    """d's game is at boss k's start (bossrush.bosses())."""
    import bossrush
    start = bossrush.bosses()[k]["start"]
    p = d.view.games[0].mailbox("self_presence") if d.view and d.view.games else None
    return p is not None and [p.stage, p.room_id] == start[:2]


def _rush_online_host():
    """The host's rush: at the first boss; its win (its record, written here: the fight is the
    harness's) loads both players into the second, through the online load."""
    def win(d):
        d.view.games[0].write("g_Settings", 1, "<i", 0x30 + 4 * 6)  # Slogra & Gaibon's record
    def partner_there(d):
        import bossrush
        start = bossrush.bosses()[0]["start"]
        p = d.view.games[0].mailbox("partner_presence")
        return [p.stage, p.room_id] == start[:2]
    return [("until", lambda d: _rush_at(d, 0) or d.waited > 20000),
            ("expect", lambda d: _rush_at(d, 0), "the host is at the first boss"),
            ("until", lambda d: partner_there(d) or d.waited > 20000),  # the joiner too, before the win
            ("game_frames", 300), ("call", win),
            ("until", lambda d: _rush_at(d, 1) or d.waited > 20000), ("shot", "host-second-boss"),
            ("expect", lambda d: _rush_at(d, 1) and d.view.rush.text().startswith("Boss rush 2/"),
             "the host is at the second boss (Boss rush 2/22)")]


def _rush_online_join():
    return [("until", lambda d: _rush_at(d, 0) or d.waited > 20000),
            ("expect", lambda d: _rush_at(d, 0), "the joiner is at the first boss"),
            ("until", lambda d: _rush_at(d, 1) or d.waited > 20000), ("shot", "join-second-boss"),
            ("expect", lambda d: _rush_at(d, 1), "the joiner followed the host to the second boss")]


def _received_castle():
    """The joiner's copy of the host's castle (Castle.receive, at connect): its name and id."""
    from archive import Castle
    got = [c for c in Castle.all() if c.info.get("received") and c.info.get("id")]
    return got and got[0].name


def _perf(pg):
    """Steady frame rate at the sizes people play at: 5 s each, after 1 s to settle."""
    steps = _couch(pg, quit_at_end=False)
    steps = steps[:next(k for k, s in enumerate(steps) if s[0] == "unplug")]

    def size(w, h):
        return ("call", lambda d: setattr(d.launcher.display.window, "size", (w, h)))

    def measure(name):
        return [("wait", 60), ("call", lambda d: d.intervals.clear()), ("wait", 300),
                ("call", lambda d, name=name: d.perf.__setitem__(name, round(len(d.intervals) / max(1e-6, sum(d.intervals)), 1)))]
    for layout in ("auto", "windows"):
        steps += [("menu", f"layout:{layout}")]
        for name, how in (("1032x592", size(1032, 592)), ("1920x1080", size(1920, 1080)),
                          ("maximized", ("call", lambda d: d.launcher.display.window.maximize())),
                          ("fullscreen", ("menu", "fullscreen"))):
            steps += [how] + measure(f"{layout} {name}")
            if name == "fullscreen":
                steps += [("menu", "fullscreen"), ("call", lambda d: d.launcher.display.window.restore())]
    steps += [("menu", "layout:auto"),
              ("expect", lambda d: min(d.perf.values()) >= 55, "60 fps (55+) at every size and layout"),
              ("key", pg.K_ESCAPE), ("screen", "Paused"), ("key", pg.K_UP), ("key", pg.K_RETURN),
              ("screen", "Home"), ("key", pg.K_UP), ("key", pg.K_RETURN)]
    return steps


def hud_check(name):
    """Both games' pictures, top rows included (each HUD), are on screen as drawn: the window's
    client area (Windows: PrintWindow, under the menu bar) matches what we rendered, at the size
    we laid it out for (design/M8 §5)."""
    def check(d):
        from display import cells
        disp = d.launcher.display
        drawn = disp.screenshot()  # what we rendered, at the size SDL says the window has
        if drawn is None:
            return d.check(False, f"{name}: the window can be read back")
        from PIL import Image
        drawn = Image.frombytes("RGBA", drawn.get_size(), pygame_bytes(drawn)).convert("RGB")
        mb = d.launcher.menubar
        shown = window_image(mb.hwnd, client=True) if sys.platform == "win32" and mb.ok else drawn
        shown.save(d.out / f"hud-{name}.png")
        drawn.save(d.out / f"hud-{name}-drawn.png")
        d.shots.append(f"hud-{name}.png")
        d.check(shown.size == drawn.size, f"{name}: the window shows all {drawn.size[1]} rows we draw",
                shown=shown.size, drawn=drawn.size)
        if shown.size != drawn.size:
            return
        for k, rect in enumerate(cells(disp.layout, disp.window.size, len(disp.games))):
            if rect is None or rect.w == 0:
                continue
            top = (rect.x, rect.y, rect.right, rect.y + max(8, rect.h // 6))  # the HUD's rows
            a, b = drawn.crop(top), shown.crop(top)
            diff = sum(abs(x - y) for p, q in zip(a.getdata(), b.getdata()) for x, y in zip(p, q))
            mean = diff / max(1, a.size[0] * a.size[1] * 3)
            lit = sum(1 for p in a.getdata() if sum(p) > 150)
            d.check(mean < 8 and lit > 20, f"{name}: game {k + 1}'s top rows (its HUD) are on screen",
                    mean_diff=round(mean, 2), lit=lit)
            # ...and they're the core's own top rows: nothing of its frame is cut on the way.
            frame = disp.games[k]._last
            if frame is not None:
                core = Image.frombytes("RGB", frame.get_size(), pygame_bytes(frame, "RGB"))
                core = core.resize((rect.w, rect.h), Image.BILINEAR).crop((0, 0, rect.w, top[3] - rect.y))
                diff = sum(abs(x - y) for p, q in zip(core.getdata(), a.getdata()) for x, y in zip(p, q))
                mean = diff / max(1, a.size[0] * a.size[1] * 3)
                d.check(mean < 20, f"{name}: game {k + 1}'s top rows are the core's frame's", mean_diff=round(mean, 2))
    return ("call", check)


def pygame_bytes(surface, fmt="RGBA"):
    import pygame
    return pygame.image.tobytes(surface, fmt)


def make_starts(d):
    import pygame as pg
    if d.subtitle.startswith(("They", "There")):
        d.post_key(pg.K_DOWN)
        d.post_key(pg.K_RETURN)


def _hud(pg):
    """Both games in play (a debug start at the castle entrance: each HUD on screen), then every
    layout (two windows too), both pixel modes and three window sizes: hud_check()."""
    A = pg.CONTROLLER_BUTTON_A
    steps = [*first_run(pg),
             ("screen", "Home"), ("menu", "debug_starts"),
             ("until", lambda d: d.heading == "Debug starts"),
             ("call", make_starts),                               # not made yet: Yes, make them
             ("until", lambda d: d.heading == "Debug starts" and d.subtitle.startswith("Solo or couch")),
             ("key", pg.K_DOWN), ("key", pg.K_DOWN), ("key", pg.K_RETURN),  # Places (after Bosses, Scenes)
             ("screen", "Places"), ("key", pg.K_RETURN),           # the first: the castle entrance
             ("until", lambda d: d.heading not in ("Places", "Debug starts")),  # who plays: Couch co-op
             ("key", pg.K_DOWN), ("key", pg.K_RETURN),
             ("screen", "Press a button"), ("pad", 0, A), ("pad", 101, A), ("pad", 0, A), ("pad", 101, A),
             ("until", lambda d: d.heading == "Game"), ("game_frames", 240)]
    for w, h in ((1032, 592), (1600, 900), (800, 1000)):
        steps += [("call", lambda d, w=w, h=h: setattr(d.launcher.display.window, "size", (w, h))), ("wait", 20)]
        for layout in ("side", "stacked", "p1", "p2", "windows", "auto"):
            steps += [("menu", f"layout:{layout}"), ("wait", 20), hud_check(f"{w}x{h}-{layout}")]
    steps += [("menu", "layout:auto"),
              ("key", pg.K_ESCAPE), ("screen", "Paused"), ("key", pg.K_UP), ("key", pg.K_RETURN),
              ("screen", "Home"), ("key", pg.K_UP), ("key", pg.K_RETURN)]
    return steps


def _randomizer(pg):
    """design/M20-randomizer.md criterion 5, issue 232: Mods › New mod preset. A seed file that's the
    retail disc is refused; a casual seed rolled in one click (the randomizer here) and Fast Warp are
    named and built; a new solo castle picks that preset and plays it, its game holding the
    randomizer's items; with another preset in use, Continue puts the castle's own back."""
    sys.path.insert(0, str(ROOT / "harness"))
    sys.path.insert(0, str(ROOT / "patcher"))
    import layer
    import mods
    A = pg.CONTROLLER_BUTTON_A

    def pick(path):
        return ("call", lambda d: os.environ.__setitem__("COOP_PICK_FILE", str(path)))

    def forget_disc(d):
        """The game disc's image (540 MB) is deleted: disk space (AGENTS.md)."""
        import library
        for g in library.discs(d.launcher.settings):
            library._drop_image(g)

    def in_ram(d):
        """The running game's collectibles table (the module's, from COOP.BIN) is the randomized disc's."""
        r = d.launcher.randomizer()
        g = d.launcher.view.games[0]
        n = layer.COLLECTIBLES["n"]
        from module import symbols
        raw = g.read_bytes(symbols()["g_Collectibles"], 12 + 2 * n)[12:]
        cue = Path(r["built"]["cue"])
        want = layer.collectibles(cue.with_name(cue.stem + " (Track 1).bin").read_bytes())
        return [int.from_bytes(raw[2 * i:2 * i + 2], "little") for i in range(n)] == want

    def on_disc(d):
        from archive import Castle
        c = Castle.all()
        return bool(c) and c[0].info.get("disc") and c[0].info["disc"] == d.launcher.settings.get("game_disc")

    os.environ["COOP_RANDOMIZER_DIR"] = str(mods.source("randomizer"))  # (rolled with the checkout here: no download in a test)
    to_mods = [("screen", "Home"), *[("key", pg.K_DOWN)] * 4, ("key", pg.K_RETURN), ("screen", "Mods")]  # after Discs

    def preset_made(d):
        import library
        g = library.discs(d.launcher.settings)
        return len(g) == 1 and "casual" in library.describe(g[0]) and "Fast Warp" in library.describe(g[0]) and library.ready(g[0], d.launcher.coop_patch_crc())
    return [
        *first_run(pg),
        *to_mods, ("shot", "mods-empty"),
        ("key", pg.K_DOWN), ("key", pg.K_RETURN),  # New mod preset (after Co-op (no mods))
        ("screen", "New mod preset"), ("shot", "builder"),
        *[("key", pg.K_DOWN)] * 4,  # A seed file from sotn.io (after SOTN Ultimate, ASS -Final- and Randomized castle)
        pick(next((ROOT / "disks").glob("*(USA)*.cue"), ROOT / "disks" / "sotn.us.cue")), ("key", pg.K_RETURN),
        ("until", lambda d: d.heading == "New mod preset" and "isn't randomized" in d.subtitle), ("shot", "retail-refused"),
        ("expect", lambda d: "isn't randomized" in d.subtitle, "a seed file that's the retail disc: it isn't randomized"),
        ("key", pg.K_UP), ("key", pg.K_RETURN),  # Randomized castle: the preset list
        ("screen", "Randomizer preset"), ("shot", "presets"),
        ("key", pg.K_DOWN), ("key", pg.K_DOWN), ("key", pg.K_RETURN),  # Off, Surprise me, Casual
        ("screen", "New mod preset"),
        *[("key", pg.K_DOWN)] * 4, ("key", pg.K_RETURN), ("wait", 3), ("shot", "casual-and-fast-warp"),  # Seed, seed file, MiniMap, Fast Warp
        *[("key", pg.K_UP)] * 7, ("key", pg.K_RETURN),  # Build this mod preset (past ASS and SOTN Ultimate)
        ("screen", "Name your mod preset"), ("shot", "name-it"), ("key", pg.K_RETURN),  # the name it offers
        ("until", lambda d: d.heading == "Mods"), ("shot", "mods-with-preset"),
        ("expect", preset_made, "one click: a casual seed rolled, Fast Warp added, named and built"),
        ("key", pg.K_ESCAPE),
        ("screen", "Home"), ("key", pg.K_RETURN),  # Solo
        ("screen", "Solo"), ("call", lambda d: setattr(d, "real_settings", True)), ("key", pg.K_RETURN),  # New castle
        ("screen", "Name your castle"), ("pad", 0, A),
        ("screen", "Castle settings"), ("key", pg.K_DOWN), ("key", pg.K_DOWN), ("key", pg.K_RIGHT), ("wait", 3), ("shot", "castle-preset"),
        ("key", pg.K_UP), ("key", pg.K_UP), ("key", pg.K_RETURN),  # Start (Mode, then Mod preset: the one made)
        ("call", lambda d: setattr(d, "real_settings", False)),
        ("screen", "Press a button"), ("pad", 0, A), ("pad", 0, A),
        ("until", lambda d: d.heading == "Game"), ("game_frames", 600), ("shot", "randomized-game"),
        ("expect", in_ram, "the game's collectibles are the randomizer's"),
        ("expect", lambda d: "casual" in (d.view.playthrough.info.get("mod") or "") and on_disc(d), "the castle keeps its mod preset"),
        ("key", pg.K_ESCAPE), ("screen", "Paused"), ("key", pg.K_UP), ("key", pg.K_RETURN),
        # Another preset in use: Continue puts the castle's own back, without asking
        ("screen", "Home"), ("call", lambda d: d.launcher.use_disc(None)),
        ("expect", lambda d: d.launcher.settings.get("game_disc") is None, "Co-op (no mods) is in use"),
        ("key", pg.K_RETURN), ("screen", "Solo"), ("key", pg.K_RETURN),  # Continue
        ("screen", "Press a button"), ("pad", 0, A), ("pad", 0, A), ("until", lambda d: d.heading == "Game"), ("game_frames", 300),
        ("expect", on_disc, "Continue put the castle's own mod preset back in use"),
        ("expect", in_ram, "and the game is the randomized one"),
        ("key", pg.K_ESCAPE), ("screen", "Paused"), ("key", pg.K_UP), ("key", pg.K_RETURN),
        ("screen", "Home"), ("call", forget_disc), ("key", pg.K_UP), ("key", pg.K_RETURN)]


def _ultimate(pg):
    """design/ultimate-coop.md, D238: Mods › New preset › SOTN Ultimate, from this machine's PS1,
    Saturn and PSP discs. Ultimate's real builder.html and the Node it needs download (on Android,
    nodejs-mobile, run in the app's own process), the disc is made and checked, and only the co-op
    one is kept. Then a new solo castle on it goes past Ultimate's Player Select by itself, as
    Alucard, with the castle's choices in the game's choice byte. Long: the builder takes minutes."""
    A = pg.CONTROLLER_BUTTON_A
    dev = ROOT / ".env" / "src" / "sotn-decomp" / "disks"

    def discs(d):
        """The Saturn and PSP discs, as Options › Game files keeps them (here: COOP_UX_SATURN and
        COOP_UX_PSP, or the dev machine's)."""
        s = d.launcher.settings
        s["saturn_disc"] = os.environ.get("COOP_UX_SATURN") or str(next((dev / "saturn-disc").glob("*.cue")))
        s["dxc_iso"] = os.environ.get("COOP_UX_PSP") or str(dev / "sotn.pspus.iso")

    def made(d):
        import library
        g = library.discs(d.launcher.settings)
        return len(g) == 1 and library.is_ultimate(g[0]) and library.ready(g[0], d.launcher.coop_patch_crc())

    def kept(d):
        import library
        g = library.discs(d.launcher.settings)[0]
        files = sorted(p.name for p in Path(g["built"]["cue"]).parent.iterdir())
        return len(files) == 2 and all("Co-op" in f for f in files)

    def alucard_with_choices(d):
        g = d.launcher.view.games[0]
        import rules
        want = rules.encode_ultimate(rules.DEFAULTS) & 0xFF
        return (g.read("g_GameState") in (2, 5) and g.read("g_PlayableCharacter") == 0 and
                g.read(0x80097B90 + 0x14 + 11, "<B") & 0x6D == want)

    def forget_disc(d):
        import library
        for g in library.discs(d.launcher.settings):
            library._drop_image(g)

    from platform_android import ANDROID
    to_mods = [("screen", "Home"), *[("key", pg.K_DOWN)] * (3 if ANDROID else 4),  # (Android has no Couch)
               ("key", pg.K_RETURN), ("screen", "Mods")]
    return [
        *first_run(pg), ("call", discs),
        *to_mods, ("key", pg.K_DOWN), ("key", pg.K_RETURN),  # New mod preset
        ("screen", "New mod preset"), ("key", pg.K_DOWN), ("key", pg.K_RETURN),  # SOTN Ultimate: on
        ("shot", "ultimate-on"), ("key", pg.K_UP), ("key", pg.K_RETURN),  # Build
        ("screen", "Name your mod preset"), ("shot", "name-it"), ("key", pg.K_RETURN),
        # made: back to Mods; not (a message says why): back to the builder
        ("until", lambda d: d.heading in ("Mods", "New mod preset"), 200000), ("shot", "mods-with-ultimate"),
        ("expect", made, "SOTN Ultimate is made, checked and ready"),
        ("expect", kept, "and only the co-op disc is kept"),
        ("key", pg.K_ESCAPE),
        ("screen", "Home"), ("key", pg.K_RETURN), ("screen", "Solo"),
        ("call", lambda d: setattr(d, "real_settings", True)), ("key", pg.K_RETURN),  # New castle
        ("screen", "Name your castle"), ("type", "Ult"), ("key", pg.K_RETURN),  # named: the game types it (D126)
        ("screen", "Castle settings"), ("key", pg.K_DOWN), ("key", pg.K_DOWN), ("key", pg.K_RIGHT), ("wait", 3),
        ("shot", "castle-on-ultimate"),
        ("key", pg.K_UP), ("key", pg.K_UP), ("key", pg.K_RETURN),  # Start
        ("call", lambda d: setattr(d, "real_settings", False)),
        ("screen", "Press a button"), ("pad", 0, A), ("pad", 0, A),
        ("until", lambda d: d.heading == "Game"),
        ("until", lambda d: d.view.games[0].read("g_GameState") in (2, 5), 40000),  # the opening video, or play
        ("shot", "ultimate-game"),
        ("expect", alucard_with_choices, "past Player Select by itself, as Alucard, with the castle's choices"),
        ("key", pg.K_ESCAPE), ("screen", "Paused"), ("key", pg.K_UP), ("key", pg.K_RETURN),
        ("screen", "Home"), ("call", forget_disc), ("key", pg.K_UP), ("key", pg.K_RETURN)]


SCRIPTS = {"randomizer": _randomizer, "ultimate": _ultimate, "couch": _couch, "boss_rush": _boss_rush, "startup": _startup, "hud": _hud, "perf": _perf, "window": _window, "menus": _menus,
           "online_host": lambda pg: _online_host(pg, os.environ["COOP_UX_CODE"]),
           "online_join": lambda pg: _online_join(pg, os.environ["COOP_UX_CODE"]),
           "online_join2": lambda pg: _online_join(pg, os.environ["COOP_UX_CODE"], late=True)}


def online(out, retail_cue, python=sys.executable, real_relay=False):
    """Two launchers, two data folders, one relay folder (or the real ntfy.sh): one hosts, the
    other joins."""
    tmp = Path(tempfile.mkdtemp(prefix="coop-ux-online-"))
    env = dict(os.environ, COOP_UX_CODE=str(tmp / "code.txt"))
    if not real_relay:
        env["COOP_RELAY_DIR"] = str(tmp / "relay")
    procs = []
    roles = ("host", "join", "join2")[:PLAYERS]
    for role in roles:
        e = dict(env, COOP_DATA=str(tmp / role))
        if role == "join2":  # drops in once the other two play (M17 step 6)
            for _ in range(1500):
                if (tmp / "playing.txt").exists() or procs[0].poll() is not None:
                    break
                time.sleep(0.2)
        procs.append(subprocess.Popen([python, __file__, f"online_{role}", "--out", str(out / role),
                                       "--disc", str(retail_cue)], env=e))
        for _ in range(600):  # the joiner starts once the host waits in its lobby (one disc folder)
            if role != "host" or Path(env["COOP_UX_CODE"]).exists() or procs[0].poll() is not None:
                break
            time.sleep(0.2)
    codes = [p.wait(timeout=900) for p in procs]
    ok = all(c == 0 for c in codes)
    print(f"{'PASSED' if ok else 'FAILED'} online: " + ", ".join(f"{r} {c}" for r, c in zip(roles, codes)))
    return ok


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("script", choices=sorted(SCRIPTS) + ["online"])
    ap.add_argument("--out")
    ap.add_argument("--disc", help="the retail .cue (default: disks/sotn.us.cue)")
    ap.add_argument("--real-relay", action="store_true", help="online: meet on ntfy.sh, as players do")
    args = ap.parse_args()
    disc = Path(args.disc) if args.disc else ROOT / "disks" / "sotn.us.cue"
    out = Path(args.out) if args.out else DEFAULT_OUT / args.script
    if args.script == "online":
        sys.exit(0 if online(out, disc, real_relay=args.real_relay) else 1)
    rep = run(args.script, out, disc)
    sys.exit(0 if rep["passed"] else 1)


if __name__ == "__main__":
    main()
