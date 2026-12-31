"""SOTN Co-op: the player's launcher (design/M6-playable-build.md, design/M7b-polish.md).

    python launcher/app.py

First run: your disc image, once. Then: Solo, Couch co-op or Online co-op, each on a castle
(design/M11: a playthrough anyone can continue; a joiner keeps a copy of the host's).
- Couch: one lobby screen where each player presses a button on their controller to join and
  picks a character, then the castle.
- Online: Host (pick a castle; you get a room code to give your partner) or Join (you type theirs).
Menus work with a controller (d-pad, cross/A = OK, circle/B = back), the keyboard (arrows,
Enter, Esc) or the mouse. On Windows the window also has a menu bar (launcher/winmenu.py), and
it can be resized, maximized and made fullscreen (F11), with the games laid out side by side,
stacked, or in two windows (launcher/display.py).
"""

import logging
import math
import multiprocessing
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
for sub in ("launcher", "harness", "patcher", ""):
    sys.path.insert(0, str(APP / sub) if sub else str(APP))

import paths  # noqa: E402
from platform_android import ANDROID  # noqa: E402

if sys.platform == "win32":
    # pygame's DLLs (libpng: the icon) are loaded by name, later. Windows looks through PATH,
    # and a process started by the installer refuses to walk past reparse points there
    # (RedirectionGuard: "untrusted mount point"). pygame's folder first finds them at once.
    import importlib.util
    spec = importlib.util.find_spec("pygame")
    if spec and spec.origin:
        os.environ["PATH"] = os.path.dirname(spec.origin) + os.pathsep + os.environ.get("PATH", "")

if sys.stderr is None:  # pythonw (the Start menu shortcut): no console. Errors go to a file.
    sys.stderr = open(paths.data_dir() / "launcher-errors.log", "a", buffering=1, encoding="utf-8")
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")

# Controllers by position: the bottom face button is Cross on every pad (issue 250; also gameview.py)
os.environ.setdefault("SDL_GAMECONTROLLER_USE_BUTTON_LABELS", "0")
import pygame  # noqa: E402

from display import CANVAS, LAYOUT_NAMES, Display  # noqa: E402
from paths import DISK_SPARE, LOW_DISK, free_space, human, load_settings, save_settings  # noqa: E402
from report import VERSION  # noqa: E402
from winmenu import MENU_EVENT, WinMenu  # noqa: E402

TITLE = "Castlevania: Symphony of the Night  —  Co-op"
# A new castle goes straight into the game: the castle menu has replaced the game's own (issue 109).
# Title -> main menu -> file select -> New game -> name "A" (harness/savestates.py's new_game)
# A new castle's way past the title (issue 109): Press Start, File Select, New Game, then at name
# entry "A" and Start. A castle left unnamed stops at name entry instead, so the player types the
# name it takes (D126; issue 149: the script typed "A" for them).
NEW_GAME_TO_NAME_ENTRY = ((600, ""), (2, "start"), (360, ""), (2, "cross"), (300, ""), (2, "cross"), (120, ""))
NEW_GAME_INPUTS = NEW_GAME_TO_NAME_ENTRY + ((2, "cross"), (20, ""), (2, "start"))
WINDOW_TITLE = "SOTN Co-op"
SIZE = CANVAS
PAGE_TOP, PAGE_LINE = 140, 24  # a help page's first line, and its line height
PAGE_COLS = (0, 140, 500)  # a help page's table columns (tab-separated), from its left edge
INK, DIM, GOLD, BLOOD, BG = (230, 225, 215), (150, 145, 140), (240, 205, 120), (150, 20, 30), (12, 8, 14)
OK_GREEN = (140, 200, 120)
BAR_X, BAR_W = SIZE[0] - 220, 180  # a castle rule's slider
# OpenBIOS built with FASTBOOT (scripts/bootstrap.sh): the game starts 5 s sooner than on
# PCSX-Redux's standard build, which stays for savestates made before 0.12 (M12 v1.0)
BUNDLED_BIOS = APP / "bios" / "openbios-fast.bin"
LEGACY_BIOS = APP / "bios" / "openbios.bin"
PATCH = Path(os.environ.get("COOP_PATCH") or APP / "patcher" / "sotn-coop.bps")  # COOP_PATCH: dev checkouts
# Maria's patches (characters/maria-dx/make_patches.py): the installer's, or a dev checkout's build.
MARIA_PATCHES = next((d for d in (APP / "patcher" / "maria", APP / ".env" / "out" / "maria")
                      if (d / "maria.json").exists()), APP / "patcher" / "maria")
CHARACTERS = ("Alucard", "Richter", "Maria (PSP)", "Maria (PSP, Ultimate)", "Maria (Saturn)",
              "Richter (Saturn)")  # index = CHAR_* (module/link.h)
# The lobby's characters, in order (Tucker, 2026-11-11): CHAR_ULT_MARIA (3) isn't offered; one
# remembered from before plays Maria (PSP)
LOBBY = (0, 1, 2, 4, 5)
# Under the name in the lobby: a few words, only where it helps
CHARACTER_NOTES = ("", "Relics unlock Richter's moves (on by default)", "Relics unlock Maria's moves (on by default)",
                   "", "Her Saturn moves", "His Saturn coat, every move")  # #372: co-op's own rule (two lines)
# The lobby's characters (issue 251): left / right picks one, up / down their version
FAMILIES = (("Alucard", (0,)), ("Richter", (1, 5)), ("Maria", (2, 4)))
VERSIONS = {1: "PlayStation", 5: "Saturn", 2: "PSP", 4: "Saturn"}


def family_of(char):
    return next((k for k, (_, chars) in enumerate(FAMILIES) if char in chars), 0)


def lobby_step(char, key, last=None):
    """The character after a left, right, up or down in the lobby. last: {family: the version
    last chosen in it}, kept so going back to a character finds the same version."""
    f = family_of(char)
    chars = FAMILIES[f][1]
    if key in ("up", "down"):
        return chars[(chars.index(char) + (1 if key == "down" else -1)) % len(chars)] if char in chars else chars[0]
    if last is not None:
        last[f] = char
    f = (f + (1 if key == "right" else -1)) % len(FAMILIES)
    return (last or {}).get(f, FAMILIES[f][1][0])
MARIAS = (2, 3)  # made from the player's DXC disc (characters.py)
SATURN_MARIA = 4  # made from the player's Saturn disc (characters.py)
ULTIMATE_RICHTER = 5  # ...and so is he
# what a character needs that the player hasn't added, in the lobby
NEEDS = {2: ("Needs your Dracula X", "Chronicles disc (PSP)"), 3: ("Needs your Dracula X", "Chronicles disc (PSP)"),
         4: ("Needs your Saturn", "disc (Japan)"), 5: ("Needs your Saturn", "disc (Japan)")}
# Alucard's spells for the right stick (design/M8b §3.2): SpellIds, None = nothing there.
SPELL_CHOICES = (None, 0, 1, 2, 3, 5, 7)
DEFAULT_SPELLS = [2, 5, 3, 0]  # up Hellfire, right Soul Steal, down Tetra Spirit, left Dark Metamorphosis
STICK = ("↑", "→", "↓", "←")

log = logging.getLogger("launcher")

HELP_PLAY = """Each player runs their own game. What one of you finds (relics, items, gold, the map),
the other gets too. Items dropped by enemies go to whoever picks them up.
Be in the same room to fight the same enemies. Boss fights pull in both players.

Controls: as on a PlayStation controller. Change your buttons and keys in Options › Your settings.
Your partner is the blue dot on the map. Press Cross on the map to teleport to them.
Saving at a coffin saves both games.

Castles: each playthrough is a castle. Play it solo, on the couch, or host it online.
Whoever joins keeps a copy of your castle.
Save history: the launcher keeps a moment at each new area, boss fight and quit. To go back to
one, press Triangle (H) on a castle in Load castle, pick a moment, then save at a coffin to keep it.
Castle settings: the difficulty (Easy to Nightmare) and every co-op option. Set them when you start
a castle, or from the pause menu. The host's settings apply to both players.

Characters: Alucard and Richter. Maria needs your Dracula X Chronicles disc (PSP). The Saturn
versions of Maria and Richter need your Saturn disc (Japan). On the character screen, left and
right pick a character, up and down their version.
Richter and Maria learn moves from Alucard's relics: Help › Relics and moves lists them.
They level up and wear Alucard's gear (Start: the equipment menu).

Shortcuts (Triangle on the character screen): Richter and Maria high-jump with L2 and dash with
R2. Alucard casts spells with the right stick.

Esc pauses. F9 saves a bug report: please send it to us."""

# Which of Alucard's relics unlocks which of Richter's and Maria's moves (design/M8b-character-balance.md §3,
# the game's own list: module/character.c s_Moves). A tab starts a column (PAGE_COLS), # a heading line.
HELP_RELICS = """Richter and Maria start with walking, jumping, attacks, subweapons, his run and her dashes.
Each of Alucard's relics unlocks the move that matches it. With the castle setting "Relics unlock
Richter's and Maria's moves" off, they have every move from the start.

#Relic\tRichter\tMaria
Leap Stone\tBackflip (Cross again in a jump)\tDouble jump (Cross again in a jump)
Gravity Boots\tHigh jump (Down, Up + Cross)\tHigh jump (Down, Up + Cross)
Soul of Wolf\tSlide (Down + Cross)\tSlide (Down + Cross)
Power of Wolf\tSlide kick (Cross in a slide)\tDive kick (Down + Cross after
\tDive kick (Down + Cross in a jump)\t    her double jump)
Skill of Wolf\tBlade dash (Down, Forward + Square)\tBlade dash (Down, Forward + Square)
Soul of Bat\tChained backflips: he climbs\tEndless double jump: she climbs
Form of Mist\tMist step: keep walking into a grate\tMist step: keep walking into a grate
Power of Mist\tMist step through long grates\tMist step through long grates
Fire of Bat\tFlame whip (fire, +25%)\tFire guardians (fire, +25%)
Echo of Bat\tItem crashes (Triangle)\tGuardian crashes (Triangle)
Force of Echo\tHoly whip, with more reach\tHoming guardians
Gas Cloud\tHoly water crash poisons\tTurtle crash poisons

With shortcuts on, L2 high-jumps and R2 blade-dashes. Richter's dive kick is a castle setting.
So is his directional whip: hold a direction with Square (down only in a jump). Up + Circle then
throws his sub-weapon.
Familiar cards, gear effects, and relics that open the way (Jewel of Open, Merman Statue,
Holy Symbol...) work for them as for Alucard."""

REJOIN_S = 12 * 3600  # a room code stays the castle's, and Rejoin offers it, this long (#318)

HELP_ONLINE = """Hosting: you get a room code like BAT-7K2Q. Send it to your partner.
Joining: type your partner's room code. You both need the same version of SOTN Co-op.
Dropped out? Online co-op offers Rejoin, and a castle hosted again within 12 hours keeps its code.
Hosting, the pause menu shows the room code.
Streaming? Turn on Streamer mode (Options) so viewers can't see your room code or address.

Can't connect? Only one of you needs to fix it:
·  If Windows asks about its firewall, choose Allow.
·  Turn on UPnP in your router's settings (most routers have it on already).
·  Phone hotspots and some internet providers can't connect directly. Try another network.
·  Or forward UDP port 47811 on your router to your PC or phone.
·  Still stuck? Forward the port on the host's router. The joiner then types the host's address
   (ip:port) instead of the room code: the host's pause menu and Help › About show it.
   On the same Wi-Fi that needs no internet at all.
The status bar shows the ping. Under 150 ms plays great; up to 300 ms is fine."""

KEYS_HELP = """Player 1:  arrows to move.  Z Cross,  X Square,  C Circle,  V Triangle,  A L1,  S R1,
               D L2,  W R2,  Enter Start,  Right Shift Select.  Keypad 8 6 2 4: the right stick.
Player 2:  I J K L to move.  F Cross,  G Square,  H Circle,  T Triangle,  Q L1,  E R1,
               R L2,  Y R2,  Space Start,  Tab Select.

Esc: pause.   F9: report a problem.   F11: fullscreen.   F1 (couch): which game plays the music."""


class Navigate(Exception):
    """A menu-bar item that goes somewhere (New game, Savestates, ...): back to the top, there."""

    def __init__(self, action):
        super().__init__(action)
        self.action = action


class ConnectFailed(Exception):
    def __init__(self, why, theirs=None):
        super().__init__(why)
        self.theirs = theirs or {}  # the partner's HELO, when they were refused (their game disc: "mod")


def streamer_typed(text):
    import streamer
    return streamer.typed(text)


def _hide(text):
    """Streamer mode (#327): codes and addresses never drawn (streamer.py)."""
    import streamer
    return streamer.hide(text)


class UI:
    """Drawing (on the display's canvas) and input for the menus."""

    def __init__(self, display, on_action):
        self.display = display
        self.screen = display.canvas
        self.page_top = 0  # the line a help page starts at
        self.on_action = on_action  # menu-bar items that don't go anywhere (View, Help...)
        self.title = pygame.font.SysFont("georgia", 34, bold=True)
        self.big = pygame.font.SysFont("georgia", 26)
        self.small = pygame.font.SysFont("georgia", 17)
        self.mono = pygame.font.SysFont("consolas", 14)
        self._rects = []
        self.pads = None  # gameview.Pads, once the launcher has made it
        self.sound = None  # ui/sound.py's MenuSound, once there is one: paused while the window's in the background

    def events(self, raw=False, pixel=False):
        """Menu actions this frame: "up", "down", "left", "right", "ok", "back", "quit", "rules"
        (Square / X, S, or a right click on a row), "history" (Triangle / Y, H), "page_prev" / "page_next" (L1 / R1, Q / E), ("pad", id), ("device", "keys"), ("click", key)
        and ("hover", key). raw: also ("event", ev) for each. pixel: the mouse is on the pixel
        canvas (the screens in the game's style, launcher/ui)."""
        out = []
        for ev in pygame.event.get():
            if raw:
                out.append(("event", ev))
            if self.display.handle(ev):
                continue
            if ev.type in (pygame.QUIT, pygame.WINDOWCLOSE):
                out.append("quit")
            elif ev.type == MENU_EVENT:
                if self.on_action(ev.action) is False:
                    raise Navigate(ev.action)
            elif ev.type in (pygame.WINDOWFOCUSLOST, pygame.WINDOWFOCUSGAINED):
                if self.sound:
                    self.sound.pause(ev.type == pygame.WINDOWFOCUSLOST)
            elif ev.type == pygame.KEYDOWN:
                a = {pygame.K_UP: "up", pygame.K_DOWN: "down", pygame.K_LEFT: "left", pygame.K_RIGHT: "right",
                     pygame.K_RETURN: "ok", pygame.K_SPACE: "ok", pygame.K_ESCAPE: "back", pygame.K_AC_BACK: "back",
                     pygame.K_s: "rules", pygame.K_h: "history", pygame.K_q: "page_prev", pygame.K_e: "page_next"}.get(ev.key)
                out.append(("device", "keys"))
                if a:
                    out.append(a)
            elif ev.type == pygame.CONTROLLERBUTTONDOWN:
                a = {pygame.CONTROLLER_BUTTON_DPAD_UP: "up", pygame.CONTROLLER_BUTTON_DPAD_DOWN: "down",
                     pygame.CONTROLLER_BUTTON_DPAD_LEFT: "left", pygame.CONTROLLER_BUTTON_DPAD_RIGHT: "right",
                     pygame.CONTROLLER_BUTTON_A: "ok", pygame.CONTROLLER_BUTTON_START: "ok",
                     pygame.CONTROLLER_BUTTON_B: "back", pygame.CONTROLLER_BUTTON_X: "rules",
                     pygame.CONTROLLER_BUTTON_Y: "history",
                     pygame.CONTROLLER_BUTTON_LEFTSHOULDER: "page_prev",
                     pygame.CONTROLLER_BUTTON_RIGHTSHOULDER: "page_next"}.get(ev.button)
                out.append(("pad", ev.instance_id))
                if a:
                    out.append(a)
            elif ev.type in (pygame.CONTROLLERDEVICEADDED, pygame.CONTROLLERDEVICEREMOVED):
                # Pads keeps every plugged-in controller open: one opened here and dropped closes
                # again, and sends no buttons. (A DualSense on Windows drops out about 0.5 s after
                # start and comes back as a new device about 7 s later.)
                if self.pads:
                    self.pads.refresh()
            elif ev.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
                pos = (self.display.to_pixels if pixel else self.display.to_canvas)(ev.pos)
                hit = next((k for k, r in self._rects if pos and r.collidepoint(pos)), None)
                if hit is not None:
                    out.append(("click" if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 else "hover", hit))
                    if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3:
                        out.append("rules")
                elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3:
                    out.append("back")
                elif pixel and ev.type == pygame.MOUSEMOTION:
                    out.append(("hover", None))
        return out

    def flip(self, over_games=False):
        self.display.present(over_games)

    def seen(self, name, about=""):
        """A screen in the game's style is being drawn (ui/widgets.py). Tests hook this."""

    def frame(self, heading, subtitle=""):
        s = self.screen
        s.fill(BG)
        for y in range(0, SIZE[1], 4):  # a faint gradient, blood red at the top
            shade = max(0, 40 - y // 8)
            pygame.draw.line(s, (12 + shade, 8, 14), (0, y), (SIZE[0], y), 4)
        t = self.title.render(_hide(TITLE), True, GOLD)
        s.blit(t, ((SIZE[0] - t.get_width()) // 2, 24))
        pygame.draw.line(s, BLOOD, (120, 76), (SIZE[0] - 120, 76), 2)
        if heading:
            h = self.big.render(_hide(heading), True, INK)
            s.blit(h, ((SIZE[0] - h.get_width()) // 2, 92))
        if subtitle:
            for k, line in enumerate(self.wrap(subtitle, self.small, SIZE[0] - 120)):
                t = self.small.render(_hide(line), True, DIM)
                s.blit(t, ((SIZE[0] - t.get_width()) // 2, 128 + k * 22))
        self._rects = []

    @staticmethod
    def wrap(text, font, width):
        """text's lines, each broken at spaces to fit width."""
        out = []
        for para in text.split("\n"):
            line = ""
            for word in para.split(" "):
                trial = f"{line} {word}" if line else word
                if line and font.size(trial)[0] > width:
                    out.append(line)
                    line = word
                else:
                    line = trial
            out.append(line)
        return out

    def items(self, items, sel, top=200, hero=False):
        """hero: the first item is the big button (Couch co-op / Continue)."""
        y = top
        self._rects = []
        rest = [label for k, (label, _) in enumerate(items) if not (hero and k == 0)]
        widest = max((self.big.size("›  " + label)[0] for label in rest), default=0)
        left = max(20, (SIZE[0] - widest) // 2)
        rows = max(1, (SIZE[1] - 100 - top) // 38)  # long lists scroll with the selection
        first = 0 if hero or len(items) <= rows else min(max(0, sel - rows // 2), len(items) - rows)
        if first:
            t = self.small.render(_hide("more above"), True, DIM)
            self.screen.blit(t, (left, y - 24))
        for k, (label, hint) in enumerate(items):
            if not hero and not first <= k < first + rows:
                if k == first + rows:
                    t = self.small.render(_hide("more below"), True, DIM)
                    self.screen.blit(t, (left, y))
                continue
            color = GOLD if k == sel else INK
            if hero and k == 0:
                t = self.title.render(_hide(label), True, color)
                box = pygame.Rect(0, 0, max(t.get_width() + 60, 420), t.get_height() + 24)
                box.center = (SIZE[0] // 2, y + box.height // 2)
                pygame.draw.rect(self.screen, (60, 10, 18) if k == sel else (30, 14, 20), box, border_radius=8)
                pygame.draw.rect(self.screen, GOLD if k == sel else DIM, box, 2, border_radius=8)
                self.screen.blit(t, t.get_rect(center=box.center))
                self._rects.append((k, box))
                y += box.height + 22
                if k == sel and hint:
                    h = self.small.render(_hide(hint), True, DIM)
                    self.screen.blit(h, ((SIZE[0] - h.get_width()) // 2, SIZE[1] - 64))
                continue
            t = self.big.render(_hide(("›  " if k == sel else "   ") + label), True, color)
            self.screen.blit(t, (left, y))
            self._rects.append((k, pygame.Rect(left, y, max(widest, t.get_width()), 34)))
            y += 38
            if k == sel and hint:
                h = self.small.render(_hide(hint), True, DIM)
                self.screen.blit(h, ((SIZE[0] - h.get_width()) // 2, SIZE[1] - 64))

    def footer(self, text):
        t = self.mono.render(_hide(text), True, DIM)
        self.screen.blit(t, ((SIZE[0] - t.get_width()) // 2, SIZE[1] - 30))

    def bar(self, done, total, y=280):
        """Progress: a vial of blood filling up, with the percentage beside it."""
        s, frac = self.screen, max(0.0, min(1.0, done / max(total, 1)))
        t = pygame.time.get_ticks() / 1000
        cx, bw, bh = SIZE[0] // 2, 79, 168  # odd widths: centred on column cx
        body = pygame.Rect(cx - bw // 2, y + 30, bw, bh)
        # the blood, clipped to the body below its level, with a gently moving surface
        level = body.bottom - 4 - int((bh - 8) * frac)
        if frac > 0:
            s.set_clip(body.inflate(-8, -8))
            pygame.draw.rect(s, BLOOD, body.inflate(-8, -8), border_radius=24)
            wave = [(x, level + 3 * math.sin(x / 9 + t * 3)) for x in range(body.left, body.right + 1, 4)]
            pygame.draw.polygon(s, BG, [(body.left, body.top)] + wave + [(body.right, body.top)])
            pygame.draw.lines(s, (200, 40, 50), False, wave, 2)  # the surface catches the light
            for i in range(4):  # bubbles rising through it
                by = body.bottom - 8 - ((t * 22 + i * 37) % max(1, body.bottom - 8 - level))
                pygame.draw.circle(s, (190, 50, 60), (body.left + 16 + i * 11 % (bw - 28), int(by)), 2)
            s.set_clip(None)
        # the glass: body, neck and cork, and a highlight down its side
        pygame.draw.rect(s, DIM, body, 2, border_radius=28)
        neck = pygame.Rect(cx - 13, y + 12, 26, 20)
        pygame.draw.rect(s, BG, neck.inflate(-4, 4))
        pygame.draw.line(s, DIM, neck.topleft, (neck.left, neck.bottom + 1), 2)
        # a 2-px line draws right of its x: the right side at right - 1 keeps the neck centred
        pygame.draw.line(s, DIM, (neck.right - 1, neck.top), (neck.right - 1, neck.bottom + 1), 2)
        pygame.draw.rect(s, (110, 72, 44), (cx - 17, y, 35, 14), border_radius=3)
        pygame.draw.line(s, (235, 230, 225), (body.left + 12, body.top + 18), (body.left + 12, body.bottom - 26), 2)
        pct = self.small.render(_hide(f"{int(frac * 100)}%"), True, DIM)
        s.blit(pct, (body.right + 18, body.centery - pct.get_height() // 2))

    def menu(self, heading, items, subtitle="", footer="", hero=False, sel=0):
        """Returns the chosen index, or None (back)."""
        while True:
            for a in self.events():
                if a == "quit":
                    raise SystemExit
                if a == "up":
                    sel = (sel - 1) % len(items)
                elif a == "down":
                    sel = (sel + 1) % len(items)
                elif a == "ok":
                    return sel
                elif a == "back":
                    return None
                elif isinstance(a, tuple) and a[0] == "hover" and isinstance(a[1], int) and a[1] < len(items):
                    sel = a[1]
                elif isinstance(a, tuple) and a[0] == "click" and isinstance(a[1], int) and a[1] < len(items):
                    return a[1]
            self.frame(heading, subtitle)
            lines = len(self.wrap(subtitle, self.small, SIZE[0] - 120)) if subtitle else 0
            self.items(items, sel, top=(130 if hero else 200) + 22 * max(0, lines - 1), hero=hero)
            if footer:
                self.footer(footer)
            self.flip()
            pygame.time.wait(16)

    def message(self, heading, text, button="OK"):
        self.menu(heading, [(button, "")], text)

    def page(self, heading, text):
        """A page of text (help), then OK. A long one scrolls: up and down, or the mouse wheel."""
        lines = text.split("\n")
        rows = (SIZE[1] - 80 - PAGE_TOP) // PAGE_LINE
        last = max(len(lines) - rows, 0)
        self.page_top = 0
        while True:
            for a in self.events(raw=True):
                if a == "quit":
                    raise SystemExit
                if a in ("ok", "back") or (isinstance(a, tuple) and a[0] == "click"):
                    return
                if a in ("up", "down"):
                    self.page_top += 1 if a == "down" else -1
                elif isinstance(a, tuple) and a[0] == "event" and a[1].type == pygame.MOUSEWHEEL:
                    self.page_top -= a[1].y
                self.page_top = min(max(self.page_top, 0), last)
            self.frame(heading)
            for k, line in enumerate(lines[self.page_top:self.page_top + rows]):
                ink = GOLD if line.startswith("#") else INK
                for col, cell in zip(PAGE_COLS, line.lstrip("#").split("\t")):
                    t = self.small.render(_hide(cell), True, ink)
                    self.screen.blit(t, (90 + col, PAGE_TOP + k * PAGE_LINE))
            if last:
                t = self.small.render(f"Up / down to scroll ({self.page_top + 1}-{self.page_top + rows} of {len(lines)})", True, INK)
                self.screen.blit(t, (SIZE[0] - t.get_width() - 90, PAGE_TOP - PAGE_LINE))
            self.items([("OK", "")], 0, top=SIZE[1] - 80)
            self.flip()
            pygame.time.wait(16)

    def confirm(self, heading, text, yes="Yes", no="No"):
        return self.menu(heading, [(no, ""), (yes, "")], text) == 1

    def wait_for(self, heading, text, task):
        """Runs task(progress) in a thread, with a progress bar; returns its result or raises."""
        state = {"done": 0, "total": 1, "result": None, "error": None, "finished": False}

        def progress(done, total):
            state["done"], state["total"] = done, total

        def work():
            try:
                state["result"] = task(progress)
            except Exception as e:  # noqa: BLE001 - shown to the player
                state["error"] = e
            state["finished"] = True

        threading.Thread(target=work, daemon=True).start()
        while not state["finished"]:
            if "quit" in self.events():
                raise SystemExit
            self.frame(heading, text)
            self.bar(state["done"], state["total"])
            self.flip()
            pygame.time.wait(30)
        if state["error"]:
            raise state["error"]
        return state["result"]


def _pick_file_windows(title, types):
    """Windows' own Open dialog (comdlg32), through ctypes: the bundled Python has no tkinter."""
    import ctypes
    from ctypes import wintypes

    class OFN(ctypes.Structure):
        _fields_ = [("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND), ("hInstance", wintypes.HINSTANCE),
                    ("lpstrFilter", wintypes.LPCWSTR), ("lpstrCustomFilter", wintypes.LPWSTR),
                    ("nMaxCustFilter", wintypes.DWORD), ("nFilterIndex", wintypes.DWORD), ("lpstrFile", wintypes.LPWSTR),
                    ("nMaxFile", wintypes.DWORD), ("lpstrFileTitle", wintypes.LPWSTR), ("nMaxFileTitle", wintypes.DWORD),
                    ("lpstrInitialDir", wintypes.LPCWSTR), ("lpstrTitle", wintypes.LPCWSTR), ("Flags", wintypes.DWORD),
                    ("nFileOffset", wintypes.WORD), ("nFileExtension", wintypes.WORD), ("lpstrDefExt", wintypes.LPCWSTR),
                    ("lCustData", wintypes.LPARAM), ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", wintypes.LPCWSTR),
                    ("pvReserved", ctypes.c_void_p), ("dwReserved", wintypes.DWORD), ("FlagsEx", wintypes.DWORD)]

    filt = "".join(f"{name} ({pattern})\0{pattern.replace(' ', ';')}\0" for name, pattern in types) + "\0"
    buf = ctypes.create_unicode_buffer(1024)
    ofn = OFN()
    ofn.lStructSize = ctypes.sizeof(OFN)
    ofn.lpstrFilter = filt
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = 1024
    ofn.lpstrTitle = title
    ofn.Flags = 0x00001000 | 0x00000800 | 0x00080000  # file must exist, path must exist, explorer
    if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return Path(buf.value)
    return None


def pick_file(title, types, ui=None, android_disc=None):
    """The system's file picker: Windows' own dialog, or tkinter elsewhere. On Android, ui shows
    the copy into the app, and android_disc picks SOTN's disc: "folder" (the folder it's in) or
    "files" (its files one by one)."""
    if os.environ.get("COOP_PICK_FILE"):  # tests (launcher/uxdriver.py)
        return Path(os.environ["COOP_PICK_FILE"])
    if ANDROID:  # the system's picker: the files are copied into the app's folder (design/M9)
        import patcher
        import platform_android
        try:
            run = ui and (lambda task: ui.wait_for("Copying your disc", "Into the app, once. This takes a minute.", task))
            if android_disc == "files":
                return platform_android.pick_disc_files(title, paths.data_dir() / "discs", run)
            if android_disc == "folder":  # one tap, any rip, in folders inside it too
                return platform_android.pick_disc(title, paths.data_dir() / "discs", run)
            got = platform_android.pick_files(title, paths.data_dir() / "discs", run)
        except (patcher.DiscError, OSError):  # said to the player
            raise
        except Exception:  # noqa: BLE001
            log.exception("file picker")
            return None
        cues = [p for p in got if p.suffix.lower() == ".cue"]
        return (cues or got or [None])[0]
    if sys.platform == "win32":
        try:
            return _pick_file_windows(title, types)
        except Exception:  # noqa: BLE001
            log.exception("file picker")
    try:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askopenfilename(title=title, filetypes=types)
        root.destroy()
        return Path(path) if path else None
    except Exception:  # noqa: BLE001
        log.exception("file picker")
        return None



def wide_shape(settings):
    """The screen's shape (link/mailbox.py WIDE_SHAPES): 0 is 4:3, the game as it was."""
    from link.mailbox import WIDE_SHAPES
    v = settings.get("wide", 0)
    return v if isinstance(v, int) and 0 <= v < len(WIDE_SHAPES) else 0


class Launcher:
    def __init__(self):
        pygame.init()
        self.settings = load_settings()
        import streamer
        streamer.on = bool(self.settings.get("streamer"))
        # Each seat's character (CHAR_*, design/M8): picked in the lobby, remembered.
        self.characters = [c if c in LOBBY and self.playable(c) else 2 if c == 3 and self.playable(2) else 0
                           for c in (list(self.settings.get("characters") or []) + [0, 0])[:2]]
        self.display = Display(self.settings, WINDOW_TITLE)
        self.menubar = WinMenu(WINDOW_TITLE)
        self.menubar.update(self.settings)
        self.display.on_fullscreen.append(lambda fs: self.menubar.show(not fs))
        self.ui = UI(self.display, self.action)
        self.screen = self.display.canvas
        self.display.on_report = self.launcher_report
        self._reporting = False
        from gameview import Pads
        self.pads = Pads((None, None))
        self.ui.pads = self.pads
        self.apply_buttons()
        self.audio = None
        self.room_info = ""  # while hosting: the port, for Help › About
        self.room_code = ""  # while hosting online, lobby and game: the pause menu shows it (#317)
        self.new_castle_start = False  # the next game view starts a new game (issue 109)
        self.view = None  # the game view, while one runs
        self.menus = None  # ui/widgets.py's Menus, once the game's art has been read (prepare_art)
        self.sound = None
        import update
        update.tidy(paths.data_dir() / "updates")  # the installer that brought this version, if one did
        self.updates = update.Checker(self.settings, VERSION).start()  # in the background: launcher/update.py
        import report
        report.start_outbox()  # bug reports an earlier run didn't get sent
        self.update_later = False
        try:  # the test castles that ship with the app, when they changed (playtesters: D136)
            from archive import Castle
            Castle.install_bundled()
        except Exception:  # noqa: BLE001 - the game works without them
            log.exception("test castles")
        try:
            from gameview import Audio
            self.audio = Audio()
        except Exception:  # noqa: BLE001 - no sound device: play silent
            log.exception("audio")

    # --- the menu bar's items that don't go anywhere (the rest raise Navigate)

    def action(self, action):
        """Handles a menu-bar item where it stands. False: it goes somewhere (Navigate)."""
        st = self.settings
        if action.startswith("layout:"):
            st["layout"] = action.split(":", 1)[1]
        elif action.startswith("netsim:"):
            st["netsim"] = None if action.endswith("off") else action.split(":", 1)[1]
        elif action == "fullscreen":
            self.display.toggle_fullscreen()
        elif action == "data_folder":
            paths.open_folder(paths.data_dir())
        elif action == "open_log":
            paths.open_folder(paths.data_dir() / "launcher.log")
        elif action == "help_play":
            self.ui.page("How to play", HELP_PLAY)
        elif action == "help_relics":
            self.ui.page("Relics and moves", HELP_RELICS)
        elif action == "help_online":
            self.ui.page("Online troubleshooting", HELP_ONLINE)
        elif action == "keys":
            self.ui.page("Keyboard keys", KEYS_HELP)
        elif action == "about":
            from report import VERSION
            from link.transport import WIRE_VERSION
            self.ui.page("About SOTN Co-op",
                         f"Version {VERSION} (link protocol {WIRE_VERSION}).\n"
                         "A co-op mod of Castlevania: Symphony of the Night, built on sotn-decomp.\n"
                         "No game data is included: the co-op disc is made from your own.\n"
                         f"Your saves and bug reports: {paths.data_dir()}\n{self.room_info}{self.address_info()}")
        elif action == "rules":
            self.open_rules()
        elif action == "check_updates":
            self.check_updates()
        elif action == "other_versions":
            self.other_versions()
        elif action == "player_settings":
            self.player_settings()
        elif action in ("pause", "report", "leave"):
            pass  # these only mean something in a game (gameview.py)
        else:
            return False
        save_settings(st)
        self.menubar.update(st)
        return True

    # --- the environment the games run in

    def bios(self):
        b = self.settings.get("bios") or (None if BUNDLED_BIOS.exists() else os.environ.get("COOP_DEV_BIOS"))
        return Path(b) if b and Path(b).exists() else BUNDLED_BIOS

    def apply_bios(self, bios=None):
        os.environ["COOP_BIOS"] = str(bios or self.bios())

    def disc(self):
        """The disc the games play: the game disc in use once it's made (launcher/library.py), else
        the co-op disc."""
        import library
        g = library.current(self.settings)
        if g and library.ready(g, self.coop_patch_crc()):
            return Path(g["built"]["cue"])
        d = self.settings.get("disc")
        return Path(d) if d and Path(d).exists() else None

    # --- game discs: the co-op disc with mods (launcher/library.py, design/launcher-overhaul.md)

    def randomizer(self):
        """The game disc in use, if it has mods (the name stays from when there was one, a randomizer)."""
        import library
        return library.current(self.settings)

    def mod_line(self):
        """The game disc in use in words (link/host.py set_mod: partners compare it), or None for
        Co-op (no mods)."""
        import library
        g = library.current(self.settings)
        return library.describe(g) if g else None

    def use_disc(self, did, quiet=False):
        """Puts a game disc in use (None: Co-op (no mods)), making its image if it isn't made.
        Returns True if it's ready; says why not, unless quiet."""
        import library
        import patcher
        g = library.get(self.settings, did) if did else None
        if did and not g:
            return False
        if g and not library.ready(g, self.coop_patch_crc()):
            retail, coop = self.settings.get("disc_source"), self.settings.get("disc")
            if not retail or not coop:
                return False
            try:
                self.ui_wait(f"Making {library.name(g)}", "Your disc with these mods, and co-op. About a minute.",
                             lambda progress: library.build(self.settings, g, retail, coop, self.coop_patch_crc(), progress))
            except (patcher.DiscError, OSError) as e:
                log.warning("game disc %s: %s", did, e)
                self.disc_error = str(e)
                save_settings(self.settings)
                if not quiet:
                    self.ui.message("That game disc can't be made", str(e))
                return False
        elif g:
            g["used"] = time.time()
        self.settings["game_disc"] = did
        save_settings(self.settings)
        return True

    def castles_on(self, did):
        from archive import Castle
        return [c for c in Castle.all() if c.info.get("disc") == did]

    def make_randomized(self, source, quiet=False):
        """A game disc from the player's randomized disc (or a seed's .ppf), put in use. Returns
        True if made; says why not, unless quiet."""
        import library
        import patcher
        retail = self.settings.get("disc_source")
        if not retail or not self.settings.get("disc"):
            return False
        try:
            mod = self.ui_wait("Reading your randomized disc", f"From {Path(source).name}",
                               lambda progress: library.keep_randomized(patcher.find_track1(retail)[0], source))
        except (patcher.DiscError, OSError) as e:
            if not quiet:
                self.ui.message("That randomized disc won't work", str(e))
            return False
        g = library.add(self.settings, [mod])
        if not self.use_disc(g["id"], quiet):
            library.remove(self.settings, g["id"])
            save_settings(self.settings)
            return False
        return True

    def randomizer_menu(self):
        """The older screens' randomizer (no game art): choose a randomized disc, or no mods."""
        import library
        ui = self.ui
        while True:
            g = library.current(self.settings)
            rows = [("Choose a randomized disc", "Randomize your own disc on sotn.io, then choose the .cue it made "
                     "(or the seed's .ppf). Your partner needs the same seed and preset."),
                    (f"Use {library.PLAIN}", "The original game, with co-op")]
            k = ui.menu("Randomizer", rows, "In use: " + library.name(g))
            if k is None:
                return
            if k == 0:
                path = pick_file("Your randomized disc (.cue) or the seed's .ppf",
                                 [("Randomized disc or PPF", "*.cue *.bin *.ppf"), ("All", "*.*")], ui)
                if path and self.make_randomized(path):
                    ui.message("Randomizer on", self.mod_line() + "\nNew castles are randomized. Your partner needs this seed too.")
            else:
                self.use_disc(None)

    # --- Mods (issue 232): mod presets, each a game disc (launcher/library.py) with the name it's given

    def preset_rows(self):
        import library
        from ui.theme import DIM, INK
        counts = {}
        from archive import Castle
        for c in Castle.all():
            counts[c.info.get("disc")] = counts.get(c.info.get("disc"), 0) + 1

        def value(did):
            n = counts.get(did, 0)
            return f"{n} castle{'s' * (n != 1)}" if n else ""
        rows = [{"kind": "head", "key": None, "label": "Your mod presets: a new castle picks one"},
                {"kind": "action", "key": "plain", "label": library.PLAIN, "value": value(None), "colour": DIM,
                 "hint": "The original game."}]
        for g in library.discs(self.settings):
            standing = library.standing(g)
            rows.append({"kind": "action", "key": g["id"], "label": library.name(g), "value": value(g["id"]), "colour": INK,
                         "hint": library.describe(g) + (f". {standing[0].upper() + standing[1:]}." if standing else ".")})
        rows.append({"kind": "action", "key": "new", "label": "New mod preset", "value": "",
                     "hint": "Choose mods, name it, and it's built."})
        return rows

    def mods_screen(self):
        """Main menu › Mods: the player's mod presets, and making new ones."""
        from ui.screens.options import options
        sel = 1
        while True:
            got = options(self.menus, self.preset_rows, lambda *_: None, sel, title="Mods",
                          note="Your partner needs the same preset",
                          footer=("{x} select   {o} back", "Enter: select   Esc: back"))
            if got is None:
                return
            kind, key = got
            if kind == "drop":
                self.preset_builder(dropped=key)
                continue
            if kind == "more":
                continue
            sel = key
            key = self.preset_rows()[key]["key"]
            if key == "new":
                self.preset_builder()
            elif key != "plain":
                self.preset_more(key)

    def preset_more(self, did):
        import library
        from ui.screens.pick import pick
        g = library.get(self.settings, did)
        what = pick(self.menus, library.name(g), [("rename", "Rename", "Call it what you like. Partners compare its mods, not its name."),
                                                  ("remove", "Remove", "Its castles stay; to play them, make the same preset again.")])
        if what == "rename":
            text = self.ask_text("Name this mod preset", library.describe(g), initial=g.get("name") or "", limit=24)
            if text is not None:
                g["name"] = text.strip() or None
        elif what == "remove":
            n = len(self.castles_on(did))
            if n and not self.ui.confirm("Remove this mod preset?", f"{n} castle{'s' * (n != 1)} are played on it. They're kept, "
                                         "and you can make the same preset again to play them.", yes="Remove it", no="Keep it"):
                return
            library.remove(self.settings, did)
        save_settings(self.settings)

    def preset_builder(self, dropped=None):
        """A new mod preset: the mods, a name, then "Building modded disc"."""
        import library
        import modded
        import patcher
        import randomizer
        import randomizer_tool
        from ui.screens.options import options
        retail = self.settings.get("disc_source")
        if not retail:
            return
        retail_t1 = patcher.find_track1(retail)[0]
        hacks = modded.hacks()
        presets = library.rando_presets()
        rolls = randomizer_tool.available()
        state = {"preset": None, "seed": "", "file": None, "hacks": set(), "ass": False, "patch": None, "said": "",
                 "ultimate": False}

        def take(path):
            """A dropped or chosen file: a randomizer seed file or disc, ASS, or another patch."""
            path = Path(path)
            try:
                if path.suffix.lower() == ".ppf":
                    if library.keep_ass_file(path):
                        state["ass"], state["said"] = True, "Alternate Scarlet Symphony -Final-: on."
                        return
                    try:
                        state["file"] = self.ui_wait("Reading the seed", path.name, lambda progress: library.keep_randomized(retail_t1, path))
                        state["preset"], state["said"] = None, "Randomizer " + randomizer.describe(state["file"]["info"]) + ": on."
                    except patcher.DiscError:
                        state["patch"] = library.keep_patch(retail_t1, path)
                        state["said"] = f"{path.name}: on (untested with co-op)."
                else:
                    state["file"] = self.ui_wait("Reading your randomized disc", path.name, lambda progress: library.keep_randomized(retail_t1, path))
                    state["preset"], state["said"] = None, "Randomizer " + randomizer.describe(state["file"]["info"]) + ": on."
            except (patcher.DiscError, OSError) as e:
                state["said"] = f"{path.name}: {e}"

        def preset_name(pid):
            return "Surprise me" if pid == randomizer_tool.SURPRISE else presets.get(pid, {}).get("name", pid)

        def rows():
            import ultimate
            out = [{"kind": "action", "key": "build", "label": "Build this mod preset", "value": "",
                    "hint": "Name it, then it's built (about a minute)." if not state["ultimate"] else
                            "Name it, then it's built (about 10 minutes)."},
                   {"kind": "head", "key": None, "label": "SOTN Ultimate"},
                   {"kind": "switch", "key": "ultimate", "label": f"v{ultimate.PIN['version']} (by belaLugosiIsDead)",
                    "value": state["ultimate"],
                    "hint": "The Saturn's areas, items and Marias, and the PSP dub. Made from your PS1, Saturn and "
                            "PSP discs. Not with other mods."},
                   {"kind": "head", "key": None, "label": "Alternate Scarlet Symphony"},
                   {"kind": "switch", "key": "ass", "label": "-Final- (by pddmergilla)", "value": state["ass"],
                    "hint": "A remix of the whole game. Downloads 5 MB. Not with hacks."},
                   {"kind": "head", "key": None, "label": "Randomizer (sotnrando)"}]
            if rolls:
                p = state["preset"]
                out.append({"kind": "action", "key": "preset", "label": "Randomized castle",
                            "value": "Off" if not p and not state["file"] else preset_name(p) if p else "From a seed file",
                            "hint": library.preset_hint(presets.get(p)) if p and p != randomizer_tool.SURPRISE else
                                    "A random preset." if p else "Pick a preset. Casual is a good start."})
                if p:
                    out.append({"kind": "action", "key": "seed", "label": "Seed", "value": state["seed"] or "Random",
                                "hint": "Random, or type one (a friend's)."})
            out.append({"kind": "action", "key": "file", "label": "A seed file from sotn.io",
                        "value": randomizer.describe(state["file"]["info"]) if state["file"] else "None",
                        "hint": "A .ppf or .cue made on sotn.io."})
            out.append({"kind": "head", "key": None, "label": "SOTN Editor's hacks (by pddmergilla)"})
            for hid, h in hacks.items():
                out.append({"kind": "switch", "key": "hack:" + hid, "label": h["label"], "value": hid in state["hacks"],
                            "hint": h["summary"]})
            out += [{"kind": "head", "key": None, "label": "Another patch"},
                    {"kind": "action", "key": "patch", "label": "A .ppf", "value": (state["patch"] or {}).get("name", "None"),
                     "hint": "Any PPF for the USA disc. Untested with co-op."}]
            return out

        def change(key, step):
            if key.startswith("hack:"):
                hid = key[5:]
                on = hid not in state["hacks"] if step == 0 else step > 0
                (state["hacks"].add if on else state["hacks"].discard)(hid)
            elif key == "ass":
                state["ass"] = not state["ass"] if step == 0 else step > 0
            elif key == "ultimate":
                state["ultimate"] = not state["ultimate"] if step == 0 else step > 0
                if state["ultimate"]:
                    import ultimate
                    need = ultimate.missing(self.settings.get("saturn_disc"), self.settings.get("dxc_iso"))
                    state["said"] = ("First add " + " and ".join(need) + " under Options › Game files.") if need else ""

        def choose_preset():
            items = [(None, "Off", "No randomizer.")] + [(randomizer_tool.SURPRISE, "Surprise me", "A random preset.")] + \
                    [(p, presets.get(p, {}).get("name", p), library.preset_hint(presets.get(p))) for p in randomizer_tool.PRESETS]
            rows_ = [{"kind": "action", "key": k, "label": label, "hint": hint, "value": ""} for k, label, hint in items]
            got = options(self.menus, lambda: rows_, lambda *_: None, title="Randomizer preset", note="Each castle gets its own seed")
            if got and got[0] not in ("drop", "more"):  # (an action's key, and its row)
                state["preset"] = rows_[got[1]]["key"]
                if state["preset"]:
                    state["file"] = None
                state["said"] = ""

        if dropped:
            take(dropped)
        sel = 0
        while True:
            got = options(self.menus, rows, change, sel, title="New mod preset", note="Your partner needs the same mods",
                          status=lambda: state["said"])
            if got is None:
                return
            kind, key = got
            if kind == "drop":
                take(key)
                continue
            if kind == "more":
                continue
            sel = key
            key = rows()[key]["key"]
            if key == "preset":
                choose_preset()
            elif key == "seed":
                seed = self.ask_text("Seed", "Leave it empty for a random one.", initial=state["seed"], limit=30)
                if seed is not None:
                    state["seed"] = seed.strip()
            elif key == "file":
                if state["file"]:
                    state["file"], state["said"] = None, "Seed file: off."
                    continue
                path = pick_file("Your randomized disc (.cue) or the seed's .ppf", [("Randomized disc or PPF", "*.cue *.bin *.ppf"), ("All", "*.*")], self.ui)
                if path:
                    take(path)
            elif key == "patch":
                if state["patch"]:
                    state["patch"], state["said"] = None, "Patch: off."
                    continue
                path = pick_file("A PPF patch for the USA disc", [("PPF patch", "*.ppf *.PPF"), ("All", "*.*")], self.ui)
                if path:
                    try:
                        state["patch"] = library.keep_patch(retail_t1, path)
                        state["said"] = f"{path.name}: on (untested with co-op)."
                    except (patcher.DiscError, OSError) as e:
                        state["said"] = str(e)
            elif key == "build":
                others = state["preset"] or state["file"] or state["hacks"] or state["ass"] or state["patch"]
                if not (others or state["ultimate"]):
                    state["said"] = "Choose a mod first: SOTN Ultimate, a randomized castle, a hack, Alternate Scarlet Symphony or a patch."
                    continue
                if state["ultimate"] and others:
                    state["said"] = "SOTN Ultimate rebuilds the whole game, so it can't be combined with other mods yet."
                    continue
                said = self.build_preset(state, retail_t1, presets)
                if said is None:
                    return
                state["said"] = said

    def build_preset(self, state, retail_t1, presets):
        """Builds the preset the builder has: None when it's made, else why not."""
        import library
        import patcher
        import randomizer_tool
        mods = []
        try:
            if state["preset"]:
                if not randomizer_tool.ready():
                    self.ui_wait("Getting the randomizer", "The first time only: Node.js and the randomizer (about 40 MB).",
                                 lambda progress: randomizer_tool.fetch(progress))
                out = library.folder() / "mods" / "rolling.ppf"
                ppf, preset, seed = self.ui_wait("Rolling a randomized castle", "", lambda progress: randomizer_tool.roll(state["preset"], state["seed"], out))
                state["file"] = library.keep_randomized(retail_t1, ppf)
                ppf.unlink(missing_ok=True)
            if state["ass"] and not library.have_ass():
                self.ui_wait("Downloading Alternate Scarlet Symphony", "From its author's release on GitHub (5 MB).",
                             lambda progress: library.download_ass(progress))
        except (OSError, patcher.DiscError) as e:
            return str(e)
        mods = ([state["file"]] if state["file"] else []) + ([{"kind": "ass"}] if state["ass"] else []) + \
               ([state["patch"]] if state["patch"] else []) + ([{"kind": "hacks", "ids": sorted(state["hacks"])}] if state["hacks"] else []) + \
               ([library.ultimate_mod()] if state.get("ultimate") else [])
        if state.get("ultimate"):
            import ultimate
            need = ultimate.missing(self.settings.get("saturn_disc"), self.settings.get("dxc_iso"))
            if need:
                return "First add " + " and ".join(need) + " under Options › Game files."
            if not ultimate.patch_path().exists():
                return "This version of the launcher has no SOTN Ultimate patch."
        name = self.ask_text("Name your mod preset", library.describe({"mods": mods}), initial=library.name({"mods": mods}), limit=24)
        if name is None:
            return "Not built: it needs a name."
        g = library.add(self.settings, mods, name.strip() or None)
        try:
            if library.is_ultimate(g):
                self.ui_wait("Making SOTN Ultimate", "The first time, Ultimate's builder and Node.js download. "
                             "Then about 10 minutes.", lambda progress: library.build(
                                 self.settings, g, self.settings["disc_source"], self.settings["disc"], self.coop_patch_crc(), progress))
            else:
                self.ui_wait("Building modded disc", library.name(g), lambda progress: library.build(
                    self.settings, g, self.settings["disc_source"], self.settings["disc"], self.coop_patch_crc(), progress))
        except (patcher.DiscError, OSError, __import__("ultimate").UltimateError) as e:
            library.remove(self.settings, g["id"], keep_files=True)
            save_settings(self.settings)
            return str(e)
        save_settings(self.settings)
        return None

    # --- characters (design/M8)

    def ultimate_game(self):
        """The game disc in use is SOTN Ultimate's (D238). Its game's g_Status is laid out its own way,
        so its characters are built for it (its own patches, launcher/ultimate.py) and kept apart."""
        import library
        g = library.current(self.settings)
        return bool(g) and library.is_ultimate(g)

    def game_disc_unmade(self):
        """The game disc in use has no image for this version (an update changed its patch, or making
        it stopped part-way): until it's made again, disc() is the plain co-op disc."""
        import library
        g = library.current(self.settings)
        return bool(g) and not library.ready(g, self.coop_patch_crc())

    def char_patches(self, ultimate=None):
        """The characters' patches for the game in use (ultimate: for that one, whatever is in use)."""
        if self.ultimate_game() if ultimate is None else ultimate:
            import ultimate as ult
            return ult.character_patches()
        return MARIA_PATCHES

    def char_dir(self, ultimate=None):
        d = paths.characters_dir()
        if self.ultimate_game() if ultimate is None else ultimate:
            import ultimate as ult
            return d / f"ultimate-{ult.PIN['version']}"
        return d

    def maria_blob_path(self, ultimate=None):
        return self.char_dir(ultimate) / "maria.blob"

    def maria_ready(self):
        """Maria is made (from the player's DXC disc) for this version's patches. A newer launcher
        remakes her from the disc it remembers, quietly."""
        blob, about = self.maria_blob_path(), self.char_patches() / "maria.json"
        if not about.exists():
            return False
        if blob.exists() and blob.stat().st_mtime >= about.stat().st_mtime:
            return True
        iso = self.settings.get("dxc_iso")
        if iso and Path(iso).exists():
            import characters
            try:
                characters.maria_blob(iso, self.char_patches(), blob)
                return True
            except characters.DiscError:
                log.exception("remaking Maria")
        return False

    # --- each player's button shortcuts (design/M8b §3.2): on or off per seat, remembered

    def shortcuts(self, seat):
        return bool((self.settings.get("shortcuts") or [True, True])[seat])

    def set_shortcuts(self, seat, on):
        v = list(self.settings.get("shortcuts") or [True, True])
        v[seat] = on
        self.settings["shortcuts"] = v
        save_settings(self.settings)

    def stick_spells(self, seat):
        """Alucard's spells on the right stick, for that player: theirs to turn off (Your settings),
        once a castle rule (a castle's old stick_spells is ignored)."""
        return bool((self.settings.get("stick_spells") or [True, True])[seat])

    def spells(self, seat):
        v = (self.settings.get("spells") or [DEFAULT_SPELLS, DEFAULT_SPELLS])[seat]
        return list(v) if len(v) == 4 else list(DEFAULT_SPELLS)

    def options(self, seat):
        """The OPT_* bits for that seat's game (link/mailbox.py). The right stick's spells are the
        player's, if they have them on (Your settings)."""
        from link.mailbox import OPT_ALUCARD_HUD, OPT_NO_TINT, OPT_PARTNER_HP, OPT_SHORTCUTS, OPT_SPELL_TRIGGERS, OPT_WIDE_SHIFT, spell_options
        spells = self.spells(seat) if self.stick_spells(seat) else [None] * 4
        return ((OPT_SHORTCUTS if self.shortcuts(seat) else 0) | spell_options(spells) |
                (OPT_PARTNER_HP if self.settings.get("partner_hp", True) else 0) |
                (OPT_SPELL_TRIGGERS if self.settings.get("spell_triggers") else 0) |
                (OPT_ALUCARD_HUD if self.settings.get("alucard_hud") else 0) |
                (0 if self.settings.get("partner_tint", True) else OPT_NO_TINT) |
                (self.wide_shape() << OPT_WIDE_SHIFT))

    def wide_shape(self):
        return wide_shape(self.settings)

    def refresh_players(self):
        """In a game: each player's own options again (a setting, or the castle's rules, changed)."""
        view = self.view
        if view is not None:
            for i, g in enumerate(view.games[:2]):
                try:
                    g.host("set_player", options=self.options(i))
                except Exception:  # noqa: BLE001 - next load has them anyway
                    log.exception("player options")

    def buttons(self, seat):
        """A player's own buttons (issue 250): {"pad": {button: SDL name}, "keys": {button: key name}},
        only where they differ from the defaults."""
        v = (list(self.settings.get("buttons") or []) + [{}, {}])[seat]
        return {"pad": dict(v.get("pad") or {}), "keys": dict(v.get("keys") or {})}

    def set_buttons(self, seat, value):
        v = (list(self.settings.get("buttons") or []) + [{}, {}])[:2]
        v[seat] = value
        self.settings["buttons"] = v
        save_settings(self.settings)
        self.apply_buttons()

    def apply_buttons(self):
        for seat in (0, 1):
            b = self.buttons(seat)
            self.pads.set_buttons(seat, b["pad"], b["keys"])

    def button_rows(self, seat):
        from gameview import BINDABLE, BUTTON_LABELS, PAD_SHOWN
        from rules import button_label  # the game's button glyphs (#279)
        pads, keys = self.pads.pad_maps[seat], self.pads.key_maps[seat]
        rows = []
        for b in BINDABLE:
            key = next((k for k, v in keys.items() if v == b), None)
            # A face button as the PlayStation pad's glyph at its place: the bottom one is Cross (#279)
            pad = {"a": "{x}", "b": "{o}", "x": "{s}", "y": "{t}"}.get(pads.get(b)) or PAD_SHOWN.get(pads.get(b), "-")
            shown = pad + " / " + (pygame.key.name(key).title() if key is not None else "-")
            rows.append({"kind": "action", "key": f"button:{seat}:{b}", "label": button_label(b, BUTTON_LABELS[b]), "value": shown, "colour": (255, 255, 255),
                         "hint": "Select, then press a controller button or a key."})
        rows.append({"kind": "action", "key": f"buttons_default:{seat}", "label": "Back to the defaults", "value": "",
                     "hint": "The standard buttons and keys."})
        return rows

    def capture_button(self, seat, button):
        """Waits for a controller button or a key for button (Esc or 5 s: nothing changes)."""
        from gameview import BUTTON_LABELS, DEFAULT_PAD, KEYS, PAD_NAMES, TRIGGERS, bind
        from rules import button_label
        from ui.theme import DIM, GOLD, INK
        m, t = self.menus, self.menus.theme
        names = {v: k for k, v in PAD_NAMES.items()}
        axes = {v: k for k, v in TRIGGERS.items()}
        until = time.monotonic() + 5
        b = self.buttons(seat)
        while time.monotonic() < until:
            for a in m.ui.events(raw=True):
                if not (isinstance(a, tuple) and a[0] == "event"):
                    continue
                ev = a[1]
                got = None
                if ev.type == pygame.KEYDOWN:
                    if ev.key in (pygame.K_ESCAPE, pygame.K_AC_BACK):
                        return
                    defaults = {v: pygame.key.name(k) for k, v in KEYS[seat].items()}
                    b["keys"] = bind(b["keys"], button, pygame.key.name(ev.key), defaults)
                    got = True
                elif ev.type == pygame.CONTROLLERBUTTONDOWN and ev.button in names:
                    b["pad"] = bind(b["pad"], button, names[ev.button], DEFAULT_PAD)
                    got = True
                elif ev.type == pygame.CONTROLLERAXISMOTION and ev.axis in axes and ev.value > 16000:
                    b["pad"] = bind(b["pad"], button, axes[ev.axis], DEFAULT_PAD)
                    got = True
                if got:
                    if self.sound:
                        self.sound.play("confirm")
                    self.set_buttons(seat, b)
                    return
            m.begin("Press a button", BUTTON_LABELS[button])
            m.window((88, 90, 304, 64))
            t.text_centre(m.s, f"Player {seat + 1}: {button_label(button, BUTTON_LABELS[button])}", 240, 102, GOLD)
            t.text_centre(m.s, "Press a controller button or a key", 240, 120, INK)
            t.text_centre(m.s, f"Esc: cancel ({max(0, int(until - time.monotonic()) + 1)})", 240, 136, DIM)
            m.show()

    def player_rows(self):
        """Your settings: what's each player's own (not the castle's), in the game's style (issue 232)."""
        from link.mailbox import SPELLS
        rows = [r for r in self.option_rows() if r["key"] in ("wide", "partner_vol", "partner_hp", "partner_tint", "spell_triggers", "alucard_hud", "show_ping")]
        rows.insert(0, {"kind": "head", "key": None, "label": "While you play"})
        names = {None: "Nothing", **{k: n for k, n in enumerate(SPELLS) if n}}
        for seat in (0, 1) if not ANDROID else (0,):
            rows.append({"kind": "head", "key": None, "label": f"Player {seat + 1}" if not ANDROID else "Controls"})
            rows.append({"kind": "switch", "key": f"shortcuts:{seat}", "label": "Shortcuts", "value": self.shortcuts(seat),
                         "hint": "Richter and Maria: L2 high jump, R2 dash. Alucard: right-stick spells."})
            rows.append({"kind": "switch", "key": f"stick_spells:{seat}", "label": "Alucard's spells on the right stick",
                         "value": self.stick_spells(seat), "hint": "The right stick casts the spells below."})
            for d, spell in enumerate(self.spells(seat)):
                rows.append({"kind": "choice", "key": f"spell:{seat}:{d}", "label": f"Right stick {'up right down left'.split()[d]}",
                             "value": names.get(spell, "Nothing"), "hint": "Alucard casts it if he knows it and has the MP."})
        for seat in (0, 1) if not ANDROID else (0,):
            rows.append({"kind": "head", "key": None, "label": f"Player {seat + 1} buttons" if not ANDROID else "Buttons"})
            rows += self.button_rows(seat)
        return rows

    def change_player(self, key, step):
        if key.startswith("shortcuts:"):
            seat = int(key.split(":")[1])
            self.set_shortcuts(seat, (not self.shortcuts(seat)) if step == 0 else step > 0)
        elif key.startswith("stick_spells:"):
            seat = int(key.split(":")[1])
            v = [self.stick_spells(0), self.stick_spells(1)]
            v[seat] = (not v[seat]) if step == 0 else step > 0
            self.settings["stick_spells"] = v
            save_settings(self.settings)
        elif key.startswith("spell:"):
            _, seat, d = key.split(":")
            spells = [list(self.spells(0)), list(self.spells(1))]
            cur = spells[int(seat)][int(d)]
            k = SPELL_CHOICES.index(cur) if cur in SPELL_CHOICES else 0
            spells[int(seat)][int(d)] = SPELL_CHOICES[(k + (step or 1)) % len(SPELL_CHOICES)]
            self.settings["spells"] = spells
            save_settings(self.settings)
        else:
            self.change_option(key, step)
        self.refresh_players()

    def player_settings(self):
        """Pause › Your settings, and Options › Your settings: each player's own."""
        from ui.screens.options import options
        if not self.menus:
            return self.controls_menu()
        sel = 0
        while True:
            got = options(self.menus, self.player_rows, self.change_player, sel, title="Your settings",
                          note="Only yours: not the castle's", pages=True)
            if got is None or got[0] in ("drop", "more"):
                if got is None:
                    return
                continue
            key, sel = got
            if key.startswith("button:"):
                _, seat, button = key.split(":")
                self.capture_button(int(seat), button)
            elif key.startswith("buttons_default:"):
                self.set_buttons(int(key.split(":")[1]), {})

    def controls_menu(self):
        """Settings › Controls: each player's shortcuts, and Alucard's spells on the right stick."""
        from link.mailbox import SPELLS
        if self.menus:
            return self.player_settings()
        ui, sel = self.ui, 0
        while True:
            items = []
            for seat in (0, 1):
                items.append((f"Player {seat + 1} shortcuts: {'On' if self.shortcuts(seat) else 'Off'}",
                              "Co-op Richter and Maria: L2 high jump, R2 blade dash. Alucard: spells on the right stick. "
                              "Off: the original controls only."))
                for d, spell in enumerate(self.spells(seat)):
                    items.append((f"Player {seat + 1} right stick {STICK[d]}: {SPELLS[spell] if spell is not None else 'Nothing'}",
                                  "Alucard casts it if he knows the spell and has the MP"))
            k = ui.menu("Controls", items, footer="Also on each player's card in the lobby: Triangle / Y")
            if k is None:
                return
            sel = k
            seat, row = divmod(k, 5)
            if row == 0:
                self.set_shortcuts(seat, not self.shortcuts(seat))
            else:
                spells = [list(self.spells(0)), list(self.spells(1))]
                cur = spells[seat][row - 1]
                spells[seat][row - 1] = SPELL_CHOICES[(SPELL_CHOICES.index(cur) + 1) % len(SPELL_CHOICES)] \
                    if cur in SPELL_CHOICES else None
                self.settings["spells"] = spells
                save_settings(self.settings)

    def playable(self, character):
        if character == ULTIMATE_RICHTER and self.ultimate_game():
            return self.ultimate_richter_ready()  # SOTN Ultimate's own, from its disc
        if character in (SATURN_MARIA, ULTIMATE_RICHTER):
            return self.saturn_maria_ready()
        return character not in MARIAS or self.maria_ready()

    def blob(self):
        """Every made character's blob, for every game: a partner who plays one is drawn from it."""
        import characters
        saturn = self.saturn_maria_ready()
        richter = self.ultimate_richter_ready() if self.ultimate_game() else saturn and self.ultimate_richter_blob_path().exists()
        parts = [self.maria_blob_path().read_bytes() if self.maria_ready() else None,
                 self.saturn_maria_blob_path().read_bytes() if saturn else None,
                 self.ultimate_richter_blob_path().read_bytes() if richter else None]
        return characters.blobs(*parts) if any(parts) else None

    def saturn_maria_blob_path(self, ultimate=None):
        return self.char_dir(ultimate) / "saturn-maria.blob"

    def ultimate_richter_blob_path(self, ultimate=None):
        return self.char_dir(ultimate) / "ultimate-richter.blob"

    def ultimate_richter_ready(self):
        """On SOTN Ultimate's disc, its Richter is its own RIC2.BIN (the Saturn's coat on its Richter),
        taken from the made disc once."""
        if self.game_disc_unmade():  # disc() is the plain co-op disc: no RIC2.BIN there
            return False
        blob, disc = self.ultimate_richter_blob_path(True), self.disc()
        if blob.exists() and disc and blob.stat().st_mtime >= disc.stat().st_mtime:
            return True
        import characters
        try:
            characters.ultimate_disc_richter_blob(disc, blob)
            return True
        except (characters.DiscError, OSError, TypeError):
            log.exception("SOTN Ultimate's Richter")
            return False

    def make_saturn_characters(self, disc, coop, ultimate=None):
        """Saturn Maria and Ultimate Richter, both from the player's Saturn disc (raises DiscError).
        On SOTN Ultimate's disc, Saturn Maria is made from its Richter, and its Richter is its own."""
        import characters
        ultimate = self.ultimate_game() if ultimate is None else ultimate
        characters.saturn_maria_blob(disc, coop, self.char_patches(ultimate), self.saturn_maria_blob_path(ultimate))
        if not ultimate:
            characters.ultimate_richter_blob(disc, coop, MARIA_PATCHES, self.ultimate_richter_blob_path(False))

    def saturn_maria_ready(self):
        """Saturn Maria is made (from the player's Saturn disc and co-op disc) for this version's
        patch. A newer launcher remakes her from the discs it remembers, quietly."""
        blob, about = self.saturn_maria_blob_path(), self.char_patches() / "sat-maria.json"
        if not about.exists():
            return False
        if blob.exists() and blob.stat().st_mtime >= about.stat().st_mtime:
            return True
        if self.ultimate_game() and self.game_disc_unmade():  # her patch is from Ultimate's Richter, not on disc() yet
            return False
        # her patch is from the co-op disc's Richter: on SOTN Ultimate's, its own
        disc, coop = self.settings.get("saturn_disc"), str(self.disc()) if self.ultimate_game() else self.settings.get("disc")
        if disc and coop and Path(disc).exists() and Path(coop).exists():
            import characters
            try:
                self.make_saturn_characters(disc, coop)
                return True
            except (characters.DiscError, OSError):
                log.exception("remaking Saturn Maria")
        return False

    def add_saturn(self):
        """Settings › Game files: the player points at their Saturn disc (Japan), for Saturn Maria."""
        import characters
        if not self.settings.get("disc"):
            self.ui.message("First, your PlayStation disc", "Saturn Maria is made from it and your Saturn disc.")
            return
        path = pick_file("Your Akumajou Dracula X: Gekka no Yasoukyoku disc (Sega Saturn, Japan): its .cue",
                         [("Saturn disc", "*.cue *.CUE *.bin *.BIN"), ("All", "*.*")], self.ui)
        if not path:
            return
        # SOTN Ultimate's game has its own (made from its disc's Richter): made now too, if it's in use
        ultimate = self.ultimate_game() and not self.game_disc_unmade()

        def make(progress):
            self.make_saturn_characters(path, self.settings["disc"], False)
            if ultimate:
                self.make_saturn_characters(path, str(self.disc()), True)
        try:
            self.ui_wait("Adding Maria and Richter (Saturn)", f"From {path.name}\nThis takes about half a minute.", make)
        except characters.DiscError as e:
            self.ui.message("That disc won't work", str(e))
            return
        self.settings["saturn_disc"] = str(path)
        save_settings(self.settings)
        if self.ultimate_game() and not ultimate:
            self.ui.message("Maria and Richter (Saturn) are ready", "For co-op. SOTN Ultimate's disc is made again for this "
                            "version when you start one of its castles, and they're in its game then too.")
            return
        self.ui.message("Maria and Richter (Saturn) are ready", "Pick them in the lobby, as either player.")

    def add_dxc(self):
        """Settings › Game files: the player points at their Dracula X Chronicles .iso."""
        import characters
        try:
            path = pick_file("Your Castlevania: The Dracula X Chronicles disc image (.iso)",
                             [("PSP disc image", "*.iso *.ISO"), ("All", "*.*")], self.ui)
        except OSError as e:  # copying it into the app (Android): most likely a full phone
            log.exception("copying the DXC disc")
            self.ui.message("Couldn't copy your disc", f"{e.strerror or e}.\nThe app needs about 2 GB free for it.")
            return
        if not path:
            return
        try:
            self.ui_wait("Adding Maria", f"From {path.name}\nThis takes a few seconds.",
                             lambda progress: characters.maria_blob(path, MARIA_PATCHES, self.maria_blob_path(False)))
        except characters.DiscError as e:
            self.ui.message("That disc won't work", str(e))
            return
        self.settings["dxc_iso"] = str(path)
        save_settings(self.settings)
        self.ui.message("Maria is ready", "Pick her in the lobby, as either player.")

    def game_files(self):
        ui = self.ui
        while True:
            disc, iso = self.settings.get("disc") and Path(self.settings["disc"]), self.settings.get("dxc_iso")
            bios = "OpenBIOS (free, built in). Your own BIOS works too." if self.bios() == BUNDLED_BIOS \
                else f"Your BIOS: {self.bios().name}"
            k = ui.menu("Game files", [
                (f"Symphony of the Night (PS1, USA):  required, {'set' if disc else 'not set'}",
                 f"{disc.name if disc else 'Not chosen'}   (choose again)"),
                (f"Dracula X Chronicles (PSP, USA):  optional, {'Maria added' if self.maria_ready() else 'adds Maria'}",
                 (Path(iso).name + "   (choose again)") if iso and self.maria_ready()
                 else "Adds Maria as a playable character. Choose your .iso"),
                ("PlayStation BIOS:  included", bios + "   (change)"),
                (f"Randomizer:  optional, {'on' if self.randomizer() else 'off'}",
                 (self.mod_line() + "   (change)") if self.randomizer() else "Co-op on a disc you randomized on sotn.io"),
                (f"Symphony of the Night (Saturn, Japan):  optional, "
                 f"{'Maria and Richter (Saturn) added' if self.saturn_maria_ready() else 'adds Maria and Richter (Saturn)'}",
                 (Path(self.settings["saturn_disc"]).name + "   (choose again)") if self.saturn_maria_ready()
                 and self.settings.get("saturn_disc") else "Adds the Saturn's Maria (from SOTN Ultimate). Choose your .cue")],
                "Only the Symphony of the Night disc is needed to play.")
            if k is None:
                return
            if k == 0:
                self.settings["disc"] = None
                save_settings(self.settings)
                self.wizard()
            elif k == 1:
                self.add_dxc()
            elif k == 2:
                self.choose_bios()
            elif k == 3:
                self.randomizer_menu()
            elif k == 4:
                self.add_saturn()

    def starts_dir(self):
        return paths.debug_starts_dir() / f"{self.disc().stem}@{self.bios().stem}"

    def patch_crc(self):
        """The CRC partners compare (HELO): the game disc's in use, else the co-op disc's."""
        import library
        g = library.current(self.settings)
        return g["built"]["crc"] if g and library.ready(g, self.coop_patch_crc()) else self.coop_patch_crc()

    def coop_patch_crc(self):
        import json
        manifest = APP / "patcher" / "manifest.json"
        if manifest.exists():
            try:
                return int(json.loads(manifest.read_text())["target_crc32"], 16)
            except Exception:  # noqa: BLE001
                return None
        return None

    # --- the game's own art and sound, for the menus (design/launcher-overhaul.md)

    def prepare_art(self):
        """Reads the game's art from the player's disc (once a version: under a second) and its
        music and sounds (in the background: a couple of seconds). With them, the menus are in the
        game's style; without (a disc they can't be read from), they stay as they were."""
        import gameart
        from ui.sound import MenuSound
        from ui.theme import Theme
        from ui.widgets import Menus
        folder = paths.art_dir()
        disc = next((d for d in (self.settings.get("disc_source"), self.settings.get("disc")) if d and Path(d).exists()), None)
        if disc and not gameart.ready(folder):
            try:
                self.ui.wait_for("Reading the game's art", "From your disc, for the menus. Once.",
                                 lambda progress: gameart.rip(disc, folder))
            except Exception:  # noqa: BLE001 - the menus work without it
                log.exception("the game's art")
        self.make_sprites(folder, disc)
        theme = Theme(folder)
        if not theme.ok:
            self.menus = None
            return
        self.sound = self.ui.sound = MenuSound(folder, self.settings)
        self.menus = Menus(self.ui, theme, self.sound)
        import gamesound
        if disc and not gamesound.ready(folder):
            def work():
                try:
                    gamesound.rip(disc, folder)
                except Exception:  # noqa: BLE001
                    log.exception("the game's sounds")
            threading.Thread(target=work, daemon=True).start()

    def make_sprites(self, folder=None, disc=None):
        """The characters standing, for the main menu's title (launcher/sprites.py): each made once,
        from whichever disc has them, as soon as it's attached."""
        import sprites
        folder = folder or paths.art_dir()
        disc = disc or next((d for d in (self.settings.get("disc_source"), self.settings.get("disc")) if d and Path(d).exists()), None)
        try:
            if disc and not (folder / "sprite-alucard.png").exists():
                sprites.ps1(disc, folder)
            iso = self.settings.get("dxc_iso")
            if iso and Path(iso).exists() and not (folder / "sprite-maria.png").exists():
                sprites.psp(iso, folder)
            sat = self.settings.get("saturn_disc")
            if sat and Path(sat).exists() and not (folder / "sprite-maria-saturn.png").exists():
                import json
                about = json.loads((MARIA_PATCHES / "sat-maria.json").read_text())
                sprites.saturn(sat, self.ultimate_richter_blob_path(False), folder, about)
        except Exception:  # noqa: BLE001 - the title has whoever it has
            log.exception("sprites")
        if self.menus:
            self.menus.theme.load_sprites()

    # --- first run

    def update_disc(self):
        """After an update, remakes the co-op disc from the player's own disc for this version's
        patch, once. An old one would play a different game from the partner's, who'd be told
        it's the same (HELO carries this version's patch CRC)."""
        want = self.coop_patch_crc()
        if not self.settings.get("disc") or want is None or self.settings.get("disc_patch") == want:
            return
        import patcher
        src = self.settings.get("disc_source")
        if not src:  # made before 0.9.0: the player's disc is next to it, named as it was
            coop = Path(self.settings["disc"])
            stem = coop.name.replace(" (Co-op).cue", "")
            src = next((p for p in (coop.with_name(stem + ".cue"), coop.with_name(stem + ".bin"),
                                    coop.with_name(stem + " (Track 1).bin")) if p.exists()), coop.with_name(stem + ".cue"))
        src = Path(src)
        try:
            cue = self.ui_wait("Updating the co-op disc",
                                   f"This version of SOTN Co-op changes the co-op disc: it's remade\nfrom {src.name}, once.",
                                   lambda progress: patcher.apply(src, PATCH, progress=progress))
        except (patcher.DiscError, patcher.bps.PatchError, OSError) as e:
            log.warning("updating the co-op disc from %s: %s", src, e)
            self.settings["disc"] = None
            save_settings(self.settings)
            self.ui.message("Your disc again, please", f"This version of SOTN Co-op remakes the co-op disc, and couldn't\n"
                            f"from {src.name}: {e}\nChoose your disc image again.")
            return
        self.settings.update(disc=str(cue), disc_source=str(src), disc_patch=want)
        save_settings(self.settings)
        import library  # the game disc in use: its co-op part changed too, so it's made again, quietly
        if library.current(self.settings) and not self.use_disc(self.settings["game_disc"], quiet=True):
            self.settings["game_disc"] = None
            save_settings(self.settings)

    # --- your discs (ui/screens/discs.py)

    def plain_menus(self):
        """The menus in the game's style, or before the player's disc is there (no art yet) the
        same layout in plain letters."""
        if self.menus:
            return self.menus
        from ui.theme import Theme
        from ui.widgets import Menus
        self._plain = Menus(self.ui, Theme(paths.art_dir()), None)
        return self._plain

    def disc_status(self):
        def name(key):
            p = self.settings.get(key)
            return Path(p).name if p else None
        return {"ps1": name("disc_source") if self.settings.get("disc") else None,
                "psp": name("dxc_iso") if self.maria_ready() else None,
                "saturn": name("saturn_disc") if self.saturn_maria_ready() else None}

    def attach_disc(self, slot, path):
        """The discs screen's attach: (slot it went to or None, what to say, went well?)."""
        import characters
        import discs
        import patcher
        titles = {"ps1": "Your Symphony of the Night disc image (.cue)",
                  "psp": "Your Castlevania: The Dracula X Chronicles disc image (.iso)",
                  "saturn": "Your Akumajou Dracula X: Gekka no Yasoukyoku disc (Sega Saturn, Japan): its .cue"}
        types = {"ps1": [("Disc image", "*.cue *.bin"), ("All", "*.*")], "psp": [("PSP disc image", "*.iso *.ISO"), ("All", "*.*")],
                 "saturn": [("Saturn disc", "*.cue *.CUE *.bin *.BIN"), ("All", "*.*")]}
        if path is None:
            try:
                path = pick_file(titles[slot], types[slot], self.ui, android_disc="folder" if slot == "ps1" else None)
            except patcher.DiscError as e:
                return slot, str(e), False
            except OSError as e:  # copying it into the app (Android): most likely a full phone
                log.exception("copying a disc")
                return slot, f"Couldn't copy your disc: {e.strerror or e}. The app needs about 2 GB free.", False
            if not path:
                return None, "", True
        path = Path(path)
        found = discs.kind(path)
        if slot is None and found is None:
            return None, f"{path.name} isn't a disc image this can use. Drop a .cue, .bin or .iso.", False
        names = {"ps1": "PlayStation", "psp": "Dracula X Chronicles (PSP)", "saturn": "Saturn"}
        moved = f"That's your {names[found]} disc. " if slot and found and found != slot else ""
        slot = found or slot
        if slot == "ps1" and self.disc() and str(path) == self.settings.get("disc_source"):
            return "ps1", moved + "It's already attached.", True
        if slot == "ps1":
            try:
                patcher.find_track1(path)  # (its files are all there: before copying 540 MB)
                if paths.install_root():  # installed: a copy in the folder, so it depends on nothing outside it (D196)
                    path = self.ui_wait("Copying your disc", "Into the SOTN Co-op folder, once (540 MB).",
                                        lambda progress: discs.copy_in(path, paths.data_dir() / "discs", progress))
                cue = self.ui_wait("Making the co-op disc", f"From {path.name}. This takes a few seconds.",
                                   lambda progress: patcher.apply(path, PATCH, progress=progress))
            except (patcher.DiscError, patcher.bps.PatchError) as e:
                return "ps1", str(e), False
            except OSError as e:
                return "ps1", f"Couldn't copy your disc: {e.strerror or e}. The folder needs about 1.2 GB free.", False
            self.settings.update(disc=str(cue), disc_source=str(path), disc_patch=self.coop_patch_crc())
            save_settings(self.settings)
            self.prepare_art()
            if self.menus and getattr(self, "_plain", None):  # the screen on show: the game's style from now on
                self._plain.theme, self._plain.sound = self.menus.theme, self.menus.sound
            return "ps1", moved + "Disc added. Ready to play.", True
        if slot == "psp":
            try:
                self.ui_wait("Adding Maria", f"From {path.name}. This takes a few seconds.",
                             lambda progress: characters.maria_blob(path, MARIA_PATCHES, self.maria_blob_path(False)))
            except characters.DiscError as e:
                return "psp", moved + str(e), False
            self.settings["dxc_iso"] = str(path)
            save_settings(self.settings)
            self.make_sprites()
            return "psp", moved + "Maria (PSP) is unlocked.", True
        if not self.settings.get("disc"):
            return "saturn", "Attach the PlayStation disc first: the Saturn characters are made from both.", False
        try:
            self.ui_wait("Adding Maria and Richter (Saturn)", f"From {path.name}. About half a minute.",
                         lambda progress: self.make_saturn_characters(path, self.settings["disc"], False))
        except characters.DiscError as e:
            return "saturn", moved + str(e), False
        self.settings["saturn_disc"] = str(path)
        save_settings(self.settings)
        self.make_sprites()
        return "saturn", moved + "Maria and Richter (Saturn) are unlocked.", True

    def disc_art(self, slot):
        """An attached disc's picture, from the player's own disc (ui/screens/discs.py)."""
        import gameart
        theme = (self.menus or self.plain_menus()).theme
        try:
            if slot == "ps1":
                return theme.pictures.get("logo")
            if slot == "psp":
                icon = paths.art_dir() / "psp-icon.png"
                if not icon.exists() and self.settings.get("dxc_iso"):
                    gameart.psp_icon(self.settings["dxc_iso"], icon)
                return pygame.image.load(str(icon)) if icon.exists() else None
            if slot == "saturn" and "maria" in theme.pictures:  # the two it unlocks: their portraits
                from ui.screens.lobby import portrait
                pair = [portrait(self.menus, c) for c in (4, 5)] if self.menus else []
                if pair:
                    out = pygame.Surface((pair[0].get_width() + pair[1].get_width() + 6, max(p.get_height() for p in pair)), pygame.SRCALPHA)
                    out.blit(pair[0], (0, 0))
                    out.blit(pair[1], (pair[0].get_width() + 6, 0))
                    return out
        except (pygame.error, OSError):
            pass
        return None

    def ui_wait(self, heading, text, task):
        """A long job with a progress bar: in the game's style once its art is here, else the older one."""
        if self.menus:
            from ui.screens.progress import progress
            return progress(self.menus, heading, " ".join(text.split("\n")), task)
        return self.ui.wait_for(heading, text, task)

    def discs_screen(self, first_run=False):
        """Your discs. First run: until the PlayStation disc is attached (Quit: leaves the app)."""
        from ui.screens.discs import discs
        while True:
            # the randomizer and the BIOS: here until the game discs and the Options screen take them (design steps 7, 8)
            try:
                got = discs(self.plain_menus(), self.disc_status, self.attach_disc, first_run, art=self.disc_art)
            except Navigate:
                if not first_run:
                    raise  # (the home menu's loop goes there)
                continue  # #337: before a disc there's no home menu to go from: stay here
            if got == "quit":
                raise SystemExit
            elif got == "back" or (got == "continue" and self.disc()):
                return

    # --- updates (launcher/update.py)

    def offer_update(self, release):
        """The prompt, and if the player says yes, the update. Later: not again this run."""
        from ui.screens.update import update_prompt
        self.update_later = True
        said = update_prompt(self.plain_menus(), release.name, VERSION, release.notes) if release else None
        if said == "skip":  # not offered again; a newer one is
            self.settings["update_skip"] = release.name
            self.settings["update_seen"] = {"at": time.time(), "newer": False}
            save_settings(self.settings)
            self.updates.result = None
        if said == "update":
            self.install_release(release)

    def install_release(self, release):
        """Downloads release's installer, checks it and starts it (the launcher quits); on Android,
        opens its page, where the system installs the APK."""
        import update
        if ANDROID:  # the system installs an APK: its page has it
            paths.open_url(release.page)
            return
        try:
            from ui.screens.progress import progress
            # the prompt's style (plain before the disc's art is read), and then straight to the installer
            path = progress(self.plain_menus(), f"Downloading version {release.name}",
                            "Then it restarts by itself. If Windows asks, choose Run anyway.",
                            lambda report: update.download(release, paths.data_dir() / "updates", report))
        except OSError as e:
            self.ui.message("The update didn't download", str(e))
            return
        update.install(path)  # at once: the player's yes was the last press
        raise SystemExit

    def other_versions(self):
        """Options › Help › Install another version (design/older-versions.md): back to an earlier
        release when a new one breaks something for a player, or forward again."""
        import update
        if not paths.install_root() and not ANDROID and not os.environ.get("COOP_RELEASES_URL"):
            self.ui.message("Install another version", "This copy wasn't installed (a developer's checkout): use git instead.")
            return
        found = self.ui_wait("Looking for versions", "On GitHub.", lambda progress: update.releases())
        if found == []:
            self.ui.message("Install another version", "There's no other version this device can install yet.")
            return
        if not found:
            self.ui.message("Couldn't look", "GitHub didn't answer. Check your internet, or look at the releases page:\n"
                            + update.PAGE.rsplit("/", 1)[0])
            return
        mine, newest = update.version(VERSION), found[0].version
        def label(r):
            return r.name + ("  (yours)" if r.version == mine else "  (latest)" if r.version == newest else "")
        def hint(r):
            return "  ·  ".join(x for x in (r.date, r.notes[0] if r.notes else "") if x)
        about = "Your partner needs the same version to play online."
        if ANDROID:
            about += " Android can't go back before 1.5.0: Android won't install a version over a newer one."
        sel = next((k for k, r in enumerate(found) if r.version < mine), 0)  # the one before yours
        k = self.ui.menu("Install another version", [(label(r), hint(r)) for r in found], about, sel=sel)
        if k is None:
            return
        r = found[k]
        if r.version == mine:
            self.ui.message("Install another version", f"You have version {r.name} already.")
            return
        back = r.version < mine
        if not self.ui.confirm(f"Install version {r.name}?",
                               "Your castles, saves and discs stay: only the program changes. "
                               + (f"Version {VERSION} won't be offered again; a newer one will. " if back else "")
                               + "Your partner needs the same version to play online.",
                               yes=f"Install {r.name}", no="Cancel"):
            return
        if back:  # don't offer the one being left until there's a newer one
            self.settings["update_skip"] = VERSION
        else:
            self.settings.pop("update_skip", None)
        self.settings["update_seen"] = {"at": time.time(), "newer": False}
        save_settings(self.settings)
        self.install_release(r)

    def check_updates(self):
        """Help › Check for updates: now, whatever the hour."""
        import update
        release = self.ui_wait("Checking for updates", "On GitHub.", lambda progress: update.latest(self.updates.url))
        if release is None:
            self.ui.message("Couldn't check", "GitHub didn't answer. Check your internet, or look at the release page:\n" + update.PAGE)
        elif update.newer(release, VERSION):
            self.updates.result = release
            self.offer_update(release)
        else:
            self.ui.message("Up to date", f"You have the latest version, {VERSION}.")

    def move_old_data(self):
        """The first launch after everything moved into one folder (D196): the player's things come
        from Documents, then their disc is copied in and the co-op disc made there."""
        import move
        if not move.needed():
            return
        ok, said = self.ui_wait("Moving your castles and saves", "Into the SOTN Co-op folder, once.", move.move)
        self.settings.clear()
        self.settings.update(load_settings())
        self.display.settings = self.settings
        self.ui.message("Your castles and saves" if ok else "Your castles and saves stayed where they were", said)
        # (then the wizard copies the disc in)

    def copy_disc_in(self):
        """An installed launcher's PlayStation disc lives in its folder (D196): one outside it is
        copied in, and the co-op disc is made again there. Quietly kept as it was if it can't be."""
        import discs
        import patcher
        src = self.settings.get("disc_source")
        inside = paths.data_dir() / "discs"
        for f in discs.leftovers(inside):  # an older version's stopped copy: it filled the disk (#277)
            log.warning("removing a stopped copy: %s", f.name)
            f.unlink(missing_ok=True)
        if not paths.install_root() or not src or not Path(src).exists() or Path(src).resolve().parent == inside.resolve():
            return
        # The copy and the co-op disc made from it, and room to spare for saves and savestates
        need = 2 * discs.size_of(src) + DISK_SPARE
        inside.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(inside).free < need:
            log.warning("copying the disc in: %s free, %s needed; the disc stays where it is",
                        human(shutil.disk_usage(inside).free), human(need))
            return
        before = set(inside.iterdir())
        try:
            copy = self.ui_wait("Copying your disc", "Into the SOTN Co-op folder, once (540 MB).",
                                lambda progress: discs.copy_in(src, inside, progress))
            cue = self.ui_wait("Making the co-op disc", "In the SOTN Co-op folder.",
                               lambda progress: patcher.apply(copy, PATCH, progress=progress))
        except (patcher.DiscError, patcher.bps.PatchError, OSError) as e:
            log.warning("copying the disc in: %s", e)
            for f in set(inside.iterdir()) - before:  # what this try wrote: never left to fill the disk
                f.unlink(missing_ok=True)
            return
        self.settings.update(disc=str(cue), disc_source=str(copy), disc_patch=self.coop_patch_crc())
        save_settings(self.settings)

    def wizard(self):
        ui = self.ui
        self.move_old_data()
        self.copy_disc_in()  # (a player whose disc is still outside the folder: every start until it's in)
        import library
        if library.migrate(self.settings):  # the randomizer setting from before game discs
            save_settings(self.settings)
        self.update_disc()
        if not self.disc() and not os.environ.get("COOP_OLD_WIZARD"):
            self.discs_screen(first_run=True)
        while not self.disc():
            if ANDROID:  # the folder picker: Android can't see the .bin files next to a .cue
                choice = ui.menu("Welcome", [("Choose my disc's folder", "The folder with your .cue and .bin files (or a .zip of them)"),
                                             ("Pick the files instead", "Not in a folder of their own? Pick the .cue and .bin files together, or the .zip"),
                                             ("Quit", "")],
                                 "Co-op is made from your own copy of the game: a disc image of\n"
                                 "Castlevania: Symphony of the Night, USA version (SLUS-00067), as .cue + .bin.\n"
                                 "Pick the folder it's in, then Use this folder. It's copied into the app.")
            else:
                choice = ui.menu("Welcome", [("Choose my disc image", "Your own Symphony of the Night (USA) rip: the .cue file"),
                                             ("Quit", "")],
                                 "Co-op is made from your own copy of the game: a disc image of\n"
                                 "Castlevania: Symphony of the Night, USA version (SLUS-00067), as .cue + .bin.\n"
                                 "Your file is never changed: the co-op disc is made next to it.")
            if choice not in ((0, 1) if ANDROID else (0,)):
                raise SystemExit
            import patcher
            try:
                path = pick_file("Your Symphony of the Night disc image (.cue)", [("Disc image", "*.cue *.bin"), ("All", "*.*")],
                                 ui, android_disc=("folder", "files")[choice])
            except patcher.DiscError as e:
                ui.message("No disc image there", str(e))
                continue
            except OSError as e:  # copying it into the app (Android): most likely a full phone
                log.exception("copying the disc")
                ui.message("Couldn't copy your disc", f"{e.strerror or e}.\nThe app needs about 1.3 GB free for your disc and its co-op version.")
                continue
            if not path:
                continue
            try:
                cue = ui.wait_for("Making the co-op disc", f"From {path.name}\nThis takes a few seconds.",
                                  lambda progress: patcher.apply(path, PATCH, progress=progress))
            except (patcher.DiscError, patcher.bps.PatchError) as e:
                if ANDROID:  # the copy we made of it: no use, and it's big
                    shutil.rmtree(paths.data_dir() / "discs", ignore_errors=True)
                ui.message("That disc won't work", str(e))
                continue
            self.settings.update(disc=str(cue), disc_source=str(path), disc_patch=self.coop_patch_crc())
            save_settings(self.settings)
            ui.message("Co-op disc ready", "Your disc is set up in the app: you can delete your copy\nfrom the phone's folder now."
                       if ANDROID else f"Made {cue.name}\nnext to your disc image.")
        self.prepare_art()  # with the disc there, the menus can be the game's own

    def install_test_castles(self):
        """The test castles, from the debug starts' joint saves (made with them: debugstarts.py)."""
        import debugstarts
        from archive import Castle
        for name, v in debugstarts.load(self.starts_dir(), self.patch_crc()).items():
            if v.get("save") and (self.starts_dir() / v["save"]).exists():
                Castle.make_test(name, (self.starts_dir() / v["save"]).read_bytes(), v["start"], v["order"], v["about"])

    def make_debug_starts(self):
        import debugstarts
        self.apply_bios()
        proc, queue = debugstarts.start(self.disc(), self.starts_dir(), self.patch_crc())
        text, done, total = "Starting", 0, 1
        while True:
            while not queue.empty():
                kind, done, total, text = queue.get()
                if kind == "error":
                    log.error("debug starts: %s", text)
                    self.ui.message("Couldn't make the debug starts", text.split("\n")[0] +
                                    "\nThe game works without them; they're for testing.")
                    return
                if kind == "done":
                    self.install_test_castles()
                    return
            if "quit" in self.ui.events():
                proc.terminate()
                raise SystemExit
            self.ui.frame("Making the debug starts",
                          "Savestates to start anywhere on the route, for testing and bug reports.\n"
                          f"Made from your disc, once. {text}...")
            self.ui.bar(done, total)
            self.ui.flip()
            pygame.time.wait(30)

    # --- the lobby: who plays with which controller, and as whom

    def lobby(self, slots=2, online=None, subtitle=""):
        """Players join by pressing a button on their controller (or Enter on the keyboard), pick
        a character, and press ✕ / A when ready. Returns each player's controller (instance id,
        or "kb"), or None (back). online: (this player's character so far, or None) -> (text,
        connected, seats) for the partner's card, or a room's seats (room_seats)."""
        ui = self.ui
        joined = [None] * slots   # each player's device
        ready = [False] * slots
        char = list(self.characters[:slots])
        last = [{} for _ in range(slots)]  # each player's version of each character, as last chosen
        names = {}
        while True:
            for a in ui.events(raw=True):
                if a == "quit":
                    raise SystemExit
                if not (isinstance(a, tuple) and a[0] == "event"):
                    continue
                ev = a[1]
                if ev.type == pygame.CONTROLLERBUTTONDOWN:
                    dev = ev.instance_id
                    key = {pygame.CONTROLLER_BUTTON_A: "ok", pygame.CONTROLLER_BUTTON_START: "ok",
                           pygame.CONTROLLER_BUTTON_B: "back", pygame.CONTROLLER_BUTTON_DPAD_LEFT: "left",
                           pygame.CONTROLLER_BUTTON_DPAD_RIGHT: "right", pygame.CONTROLLER_BUTTON_DPAD_UP: "up",
                           pygame.CONTROLLER_BUTTON_DPAD_DOWN: "down",
                           pygame.CONTROLLER_BUTTON_Y: "shortcuts"}.get(ev.button, "any")
                elif ev.type == pygame.KEYDOWN and not ev.mod & pygame.KMOD_ALT:
                    dev = "kb"
                    key = {pygame.K_RETURN: "ok", pygame.K_SPACE: "ok", pygame.K_ESCAPE: "back", pygame.K_AC_BACK: "back",
                           pygame.K_LEFT: "left", pygame.K_RIGHT: "right", pygame.K_UP: "up", pygame.K_DOWN: "down",
                           pygame.K_s: "shortcuts"}.get(ev.key)
                    if key is None:
                        continue
                elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3 and joined.count(None) == slots:
                    return None  # right click: back
                else:
                    continue
                if dev != "kb" and dev not in names:
                    self.pads.refresh()
                    names[dev] = self.pads.name(dev)
                if self.sound and key in ("ok", "back", "left", "right", "up", "down"):
                    self.sound.play({"ok": "confirm", "back": "back"}.get(key, "move"))
                if self.menus:
                    self.menus.device = "keys" if dev == "kb" else "pad"
                mine = [i for i, d in enumerate(joined) if d == dev]
                # A new device joins the first free slot. So does the keyboard again, once its
                # first player is ready (two people, one keyboard: KEYS has two layouts).
                if not mine or (dev == "kb" and key == "ok" and ready[mine[-1]] and None in joined):
                    if key == "back":
                        if joined.count(None) == slots:
                            return None
                    elif None in joined:
                        joined[joined.index(None)] = dev
                    continue
                i = mine[-1]
                if key == "ok":
                    if self.playable(char[i]):
                        ready[i] = True
                    elif char[i] in NEEDS:  # a Maria whose disc isn't added yet
                        self.discs_screen() if self.menus else self.game_files()
                elif key == "back":
                    if ready[i]:
                        ready[i] = False
                    else:
                        joined[i] = None
                elif key == "shortcuts" and not ready[i]:
                    self.set_shortcuts(i, not self.shortcuts(i))
                elif key in ("left", "right", "up", "down") and not ready[i]:
                    char[i] = lobby_step(char[i], key, last[i])
            partner = online(char[0] if joined[0] is not None else None) if online else None
            if None not in joined and all(ready) and (partner is None or partner[1]):
                self.pads.assign = list(joined) + [None] * (2 - slots)
                self.characters[:slots] = char
                self.settings["characters"] = list(self.characters)
                return list(joined)
            if self.menus:
                self.draw_lobby(slots, joined, ready, char, names, partner, online, subtitle)
                continue
            ui.frame("Press a button on your controller to join", subtitle)
            n = slots + (1 if online else 0)
            w = 300
            x0 = (SIZE[0] - n * w - (n - 1) * 30) // 2
            for k in range(n):
                box = pygame.Rect(x0 + k * (w + 30), 180, w, 240)
                if k < slots:
                    self._card(box, "You" if online else f"Player {k + 1}", joined[k], ready[k], char[k], names,
                               self.shortcuts(k))
                else:
                    self._partner_card(box, *partner[:2])
            ui.footer("Joined? Left / right: character. Triangle / Y / S: shortcuts. Cross / A / Enter: ready. Circle / B / Esc: leave."
                      if joined.count(None) < slots else "No controller? Press Enter to play with the keyboard.   Esc: back")
            ui.flip()
            pygame.time.wait(16)

    def controls_line(self, char, shortcuts):
        """The lobby's line under a character: only that the player turned shortcuts off. No list of
        each character's shortcuts: they're optional, and read as if they weren't (Tucker, 1.0.0)."""
        return "" if shortcuts else "Shortcuts off ({t} / S)"

    def draw_lobby(self, slots, joined, ready, char, names, partner, online, subtitle):
        """A frame of the lobby, in the game's style (ui/screens/lobby.py)."""
        from ui.screens.lobby import draw_lobby
        needs = {2: "Attach your Dracula X Chronicles disc (PSP) to unlock her.", 3: "Attach your Dracula X Chronicles disc (PSP) to unlock her.",
                 4: "Attach your Saturn disc (Japan) to unlock her.", 5: "Attach your Saturn disc (Japan) to unlock him."}
        cards = []
        for k in range(slots):
            dev = joined[k]
            cards.append({"title": "You" if online else f"Player {k + 1}", "joined": dev is not None,
                          "device": "Keyboard" if dev == "kb" else names.get(dev, "Controller"), "ready": ready[k],
                          "character": char[k], "name": FAMILIES[family_of(char[k])][0], "playable": self.playable(char[k]),
                          "version": VERSIONS.get(char[k], ""), "versions": len(FAMILIES[family_of(char[k])][1]),
                          "neighbours": [(c, self.playable(c)) for c in (
                              FAMILIES[(family_of(char[k]) + d) % len(FAMILIES)][1][0] for d in (-1, 1))],
                          "note": CHARACTER_NOTES[char[k]], "needs": needs.get(char[k], ""),
                          "controls": self.controls_line(char[k], self.shortcuts(k)), "shortcuts": self.shortcuts(k)})
        card_partner = room = None
        if online:
            text, connected, room = partner
            lines = text.split("\n")
            code = None
            if not connected and len(lines) > 1 and lines[0] in ("Room code", "Room"):
                code, lines = lines[1], lines[2:]
            card_partner = (lines, connected, code)
        anyone = joined.count(None) < slots
        footer = (("{<}{>} character   {^}{v} version   {t} shortcuts   {x} ready", "Arrows: character   S: shortcuts   Enter: ready   Esc: leave")
                  if anyone else ("Any button: join   {o} back", "Enter: play with the keyboard   Esc: back"))
        draw_lobby(self.menus, "Who's playing?", subtitle, cards, card_partner, footer, room)

    def _card(self, box, title, dev, ready, char, names, shortcuts=True):
        s, ui = self.screen, self.ui
        joined = dev is not None  # a controller's instance id can be 0
        pygame.draw.rect(s, (40, 16, 24) if joined else (24, 14, 20), box, border_radius=10)
        pygame.draw.rect(s, OK_GREEN if ready else (GOLD if joined else DIM), box, 2, border_radius=10)
        t = ui.big.render(_hide(title), True, GOLD if joined else DIM)
        s.blit(t, t.get_rect(midtop=(box.centerx, box.y + 14)))
        if not joined:
            for k, line in enumerate(("Press any button", "on a controller", "", "(or Enter: keyboard)")):
                t = ui.small.render(_hide(line), True, DIM)
                s.blit(t, t.get_rect(midtop=(box.centerx, box.y + 80 + k * 24)))
            return
        name = "Keyboard" if dev == "kb" else names.get(dev, "Controller")
        t = ui.small.render(_hide(name[:32]), True, INK)
        s.blit(t, t.get_rect(midtop=(box.centerx, box.y + 56)))
        cname, playable = CHARACTERS[char], self.playable(char)
        t = ui.big.render(_hide(cname), True, INK if playable else DIM)
        r = t.get_rect(midtop=(box.centerx, box.y + 104))
        s.blit(t, r)
        if not ready:  # arrows: the character can be changed
            for sign, x in ((-1, r.left - 22), (1, r.right + 22)):
                cy = r.centery
                pygame.draw.polygon(s, DIM, [(x + sign * 7, cy), (x - sign * 5, cy - 8), (x - sign * 5, cy + 8)])
        from ui.theme import wrap
        note = wrap(CHARACTER_NOTES[char], 32) if playable and CHARACTER_NOTES[char] else []
        for k, line in enumerate(note):
            t = ui.small.render(_hide(line), True, DIM)
            s.blit(t, t.get_rect(midtop=(box.centerx, box.y + 140 + k * 18)))
        if not playable:  # a Maria without her disc
            for k, line in enumerate(NEEDS[char] + ("Cross / A: add it",)):
                t = ui.small.render(_hide(line), True, DIM)
                s.blit(t, t.get_rect(midtop=(box.centerx, box.y + 138 + k * 18)))
        if playable and not shortcuts:  # (no list of the character's shortcuts: they're optional)
            t = ui.small.render(_hide("Shortcuts off (Triangle / Y)"), True, DIM)
            s.blit(t, t.get_rect(midtop=(box.centerx, box.y + 162 + 18 * max(0, len(note) - 1))))
        if ready:
            t = ui.big.render(_hide("Ready!"), True, OK_GREEN)
        elif playable:
            t = ui.small.render(_hide("Cross / A when ready"), True, DIM)
        else:
            return
        s.blit(t, t.get_rect(midtop=(box.centerx, box.y + 188)))

    def _partner_card(self, box, text, connected):
        s, ui = self.screen, self.ui
        pygame.draw.rect(s, (24, 20, 30), box, border_radius=10)
        pygame.draw.rect(s, OK_GREEN if connected else DIM, box, 2, border_radius=10)
        t = ui.big.render(_hide("Your partner"), True, GOLD)
        s.blit(t, t.get_rect(midtop=(box.centerx, box.y + 14)))
        for k, part in enumerate(text.split("\n")):
            big = k == 1 and not connected and "-" in part and len(part) <= 9  # the room code
            t = (ui.title if big else ui.small).render(_hide(part), True, GOLD if big else (OK_GREEN if connected and k == 0 else INK))
            s.blit(t, t.get_rect(midtop=(box.centerx, box.y + 64 + k * 30 + (8 if k > 1 and not connected else 0))))

    # --- home

    def storage_line(self):
        from archive import total_savestates_size
        free = free_space()
        low = f"   ·   Disk nearly full: {human(free)} free" if free is not None and free < LOW_DISK else ""
        return f"Version {VERSION}   ·   Savestates: {human(total_savestates_size())}{low}   ·   {paths.data_dir()}"

    def home_about(self, key):
        """What the main menu shows beside an item (ui/screens/home.py)."""
        from archive import Castle
        if key in ("solo", "couch", "online"):
            castles = Castle.all()
            portrait = ("alucard", "richter", "maria", "maria", "maria", "richter")[self.characters[0]]
            if not castles:
                return {"lines": ["Start your first castle."], "portrait": portrait}
            return {"lines": ["Your last castle"], "castle": castles[0], "portrait": portrait}
        if key == "discs":
            return {"lines": ["PlayStation: attached",
                              "PSP: " + ("attached" if self.maria_ready() else "not added (unlocks Maria)"),
                              "Saturn: " + ("attached" if self.saturn_maria_ready() else "not added (unlocks Saturn Maria and Richter)")]}
        if key == "settings":
            return {"lines": ["Layout, sound, controls, and each castle's rules.",
                              "Also in the window's menu bar."]}
        if key == "mods":
            import library
            names = [library.name(g) for g in library.discs(self.settings)]
            return {"lines": ["Your mod presets: " + (", ".join(names[:4]) + (" and more" if len(names) > 4 else "") if names else "none yet"),
                              "New castles can use one. Online, both players need the same preset."]}
        return {}

    def home_new(self):
        """The main menu, in the game's style."""
        from ui.screens.home import home
        items = [("solo", "Solo", "Play a castle by yourself: any castle, any time."),
                 ("couch", "Couch co-op", "Two players on this PC, each with a controller."),
                 ("online", "Online co-op", "Play with a friend on their own PC or phone."),
                 ("discs", "Discs", "Your discs: Symphony of the Night, and the ones that unlock more characters."),
                 ("mods", "Mods", "Mod presets: a randomized castle, SOTN Editor's hacks, Alternate Scarlet Symphony."),
                 ("settings", "Options", "Layout, sound, controls, castle rules."),
                 ("quit", "Quit", "")]
        if ANDROID:  # one game per device on Android (design/M9)
            items = [i for i in items if i[0] != "couch"]
        def found():
            return "update" if self.updates.result and not self.update_later else None
        while True:
            note = f"Version {self.updates.result.name} is out" if self.updates.result else ""
            choice = home(self.menus, items, self.home_about, VERSION, note=note, interrupt=found)
            if isinstance(choice, tuple) and choice[0] == "link":
                paths.open_url(choice[1])
                continue
            return choice

    def home(self):
        pending = None
        while True:
            try:
                if pending:
                    act, pending = pending, None
                    self.go(act)
                    continue
                if self.menus:
                    choice = self.home_new()
                    if choice == "quit":
                        return
                    if choice:
                        self.go(choice)
                    continue
                items = [("Solo", "Play a castle by yourself: any castle, any time", "solo"),
                         ("Couch co-op", "Two players on this PC, each with a controller", "couch"),
                         ("Online co-op", "Play with a friend on their own PC or phone", "online"),
                         ("Settings", "Layout, music, each castle's rules, game files (Maria), controls", "settings"),
                         ("Quit", "", "quit")]
                if ANDROID:  # one game per device on Android (design/M9)
                    items = [i for i in items if i[2] != "couch"]
                choice = self.ui.menu("", [i[:2] for i in items], footer=self.storage_line(), hero=True)
                if choice is not None:
                    if items[choice][2] == "quit":
                        return
                    self.go(items[choice][2])
            except Navigate as n:
                pending = n.action

    def go(self, act):
        """Where a home choice or a menu-bar item leads."""
        if act in ("couch", "new", "continue"):
            self.couch(act)
        elif act == "solo":
            self.solo()
        elif act == "online":
            self.online_menu()
        elif act == "settings":
            self.settings_menu()
        elif act == "update":
            self.offer_update(self.updates.result)
        elif act == "discs":
            self.discs_screen() if self.menus else self.game_files()
        elif act == "mods":
            self.mods_screen() if self.menus else self.randomizer_menu()
        elif act == "savestates":
            self.savestates()
        elif act == "debug_starts":
            self.debug_starts()
        elif act == "controllers":
            self.lobby()
        elif act == "quit":
            raise SystemExit

    def pick_castle(self, heading, subtitle):
        """The castle list (design/M11): New castle, then castles by last played. Returns
        (castle, fresh), or None (back)."""
        from archive import Castle
        if self.menus:
            return self.pick_castle_new(heading)
        while True:
            castles = Castle.all()[:7]
            # Android can't make them, only get them by joining; a first game goes straight to a new castle
            tests = Castle.tests() or (castles and not ANDROID)
            if not castles and not tests:  # nothing to pick from: a new one
                return self.new_castle()
            items = [("New castle", "A new game, in a castle of its own")] + [(c.name, c.summary()) for c in castles]
            if tests:
                items.append(("Test castles", "Outside each boss and before each story scene, with a typical player's progress"))
            rush = self.boss_rush_available()
            if rush:
                items.append(("Boss rush", "All 22 bosses back to back, each with a typical player's progress, timed"))
            k = self.ui.menu(heading, items, subtitle)
            if k is None:
                return None
            if 0 < k <= len(castles):
                return castles[k - 1], False
            if rush and k == len(items) - 1:
                return self.new_boss_rush(), False
            picked = self.new_castle() if k == 0 else self.pick_test_castle()
            if picked:
                return picked

    def pick_castle_new(self, heading):
        """Continue, New castle or Load castle, in the game's style (ui/screens/castles.py)."""
        import rules as castle_rules
        from archive import Castle
        from ui.screens.castles import castle_list, castle_menu
        while True:
            castles = Castle.all()
            tests = Castle.tests() or (castles and not ANDROID)
            rush = self.boss_rush_available()
            if not castles and not tests and not rush:  # nothing to pick from: a new one
                return self.new_castle()
            choice = castle_menu(self.menus, heading, castles[0] if castles else None, bool(castles), has_tests=bool(tests))
            if choice is None:
                return None
            if choice == "continue":
                return castles[0], False
            if choice == "new":
                picked = self.new_castle()
                if picked:
                    return picked
                continue
            if choice == "tests":
                picked = self.pick_test_castle()
                if picked:
                    return picked
                continue
            sel = 0
            while True:
                extras = []
                castles = Castle.all()
                got = castle_list(self.menus, "Load castle", castles, extras, sel)
                if got is None:
                    break
                if got == "tests":
                    picked = self.pick_test_castle()
                    if picked:
                        return picked
                    continue
                kind, castle = got
                if kind == "castle":
                    return castle, False
                if kind == "history":
                    self.save_history(castle)
                    continue
                sel = castles.index(castle) if castle in castles else 0
                self.rules_menu(castle.name, castle_rules.for_castle(castle, self.settings), castle.set_rules, disc=castle.info.get("disc"))

    def pick_test_castle(self):
        """A test castle (Tucker, 2026-10-28): a fresh copy of it, to play like any castle (solo, on
        the couch, or hosted: the joiner gets it too). Made with the debug starts, from this disc."""
        from archive import Castle
        tests = Castle.tests()
        if not tests:
            if not self.ui.confirm("Test castles", "One castle outside each boss and before each story scene of the\n"
                                   "first castle, made from your disc (a few minutes, once). Make them now?"):
                return None
            self.make_debug_starts()
            tests = Castle.tests()
            if not tests:
                return None
        k = self.ui.menu("Test castles", [(t.info["name"], t.info.get("about") or t.summary()) for t in tests],
                         "Each starts outside its boss or scene, until you save. You play a copy: these stay as they are.")
        return None if k is None else (tests[k].fresh_copy(), False)

    def boss_rush_available(self):
        import bossrush
        return (bossrush.BUNDLE / "index.json").exists()

    def new_boss_rush(self, name=None):
        """A boss rush (docs/design/boss-rush.md): a castle whose save is the first boss's test
        castle; the run (which boss, the time) is kept in it, so Continue goes on from there."""
        import bossrush
        from archive import Castle
        from link.jointsave import write_session
        save, start = bossrush.first_save()
        c = Castle.new(name=name or "Boss rush")
        write_session(c.joint_save, [save])
        c.info.update(start=list(start), rush={"index": 0, "frames": 0, "splits": []}, where="Boss rush")
        c.save_info()
        return c

    def new_castle(self):
        """A new castle, named here (Tucker, 2026-10-28). Left empty, it takes the name typed at
        SOTN's own name entry, at its first save (design/M11). Returns (castle, True), or None."""
        from archive import Castle
        import rules as castle_rules
        while True:
            name = self.ask_text("Name your castle", "Or leave it empty: it takes the name you type when the game starts.",
                                 footer="Type a name  ·  Enter: next  ·  Esc: back", limit=24)
            if name is None:
                return None
            # its settings, before it exists (design/launcher-overhaul.md): the mode is chosen once
            import library
            rules = castle_rules.for_castle(None, self.settings)
            mode = {"mode": "story"} if self.boss_rush_available() else None
            if self.menus:  # its mod preset: Co-op (no mods) unless the player picks one (issue 232)
                mode = dict(mode or {}, preset=None, presets=[(None, library.PLAIN)] + [(g["id"], library.name(g)) for g in library.discs(self.settings)])
            if self.new_castle_settings(name or "New castle", rules, mode) is None:
                continue  # back: to its name
            if mode and "preset" in mode and mode["preset"] != self.settings.get("game_disc") and not self.use_disc(mode["preset"]):
                continue  # its preset couldn't be built: said, and back to its name
            if mode and mode.get("mode") == "rush":
                castle, fresh = self.new_boss_rush(name or None), False
            else:
                castle, fresh = Castle.new(name=name or None), True
            castle.set_rules(castle_rules.clean(rules))
            return castle, fresh

    def new_castle_settings(self, name, rules, mode):
        """A new castle's settings screen: "start", or None (back). rules and mode are changed in place."""
        if not self.menus:  # the older screen has no back from here, and no modes
            self.rules_menu(name, rules, rules.update, start=True)
            return "start"
        return self.rules_menu(name, rules, rules.update, start=True, mode=mode)

    def couch(self, act="couch"):
        from archive import Castle
        castles = Castle.all()
        mode = "couch"
        if act in ("new", "continue"):  # the menu bar's: who plays is asked, never assumed (playtest, 2026-11-14)
            what = castles[0].name if act == "continue" and castles else "A new castle"
            mode = self.pick_mode("Continue" if act == "continue" and castles else "New castle", what, online=True)
            if mode is None:
                return
        if act == "new" or (act == "continue" and not castles):
            picked = self.new_castle()
        elif act == "continue":
            picked = (castles[0], False)
        else:
            picked = self.pick_castle("Couch co-op", "Player 1 is slot 1 of the castle, player 2 slot 2.")
        if picked and mode == "solo":
            return self.solo(picked)
        if picked and mode == "host":
            return self.host_online(*picked)
        # the castle first, then who plays (design/launcher-overhaul.md)
        if picked and self.lobby(subtitle="Player 1: left screen. 2: right.") is not None:
            self.play(*picked)

    def pick_mode(self, heading, about, online=False):
        """Who plays: "solo", "couch", "host" (online: Host online too), or None (back)."""
        items = [("solo", "Solo", "One player."),
                 ("couch", "Couch co-op", "Two players on this PC: left and right screens.")]
        if online:
            items.append(("host", "Host online", "Get a room code for your partner."))
        if self.menus:
            from ui.screens.pick import pick
            return pick(self.menus, heading, items, about)
        k = self.ui.menu(heading, [(label, what) for _, label, what in items], about)
        return None if k is None else items[k][0]

    def play_from(self, mode, a_file, b_file, playthrough, bios=None, goal=""):
        """A savestate (a debug start, a moment of a castle's history) played solo or on the couch.
        Solo plays A's state; couch, A's and B's (A's twice if there's no B: a solo moment)."""
        if mode == "solo":
            if self.lobby(1, subtitle="Playing solo.") is None:
                return
            with self.online_session(str(a_file), playthrough, rank=0, bios=bios) as s:
                s.solo = True
                if playthrough is not None:
                    s.joint.on_write = playthrough.saved
                    self.load_cards(s, playthrough)
                self.run_view(s, playthrough, goal=goal)
            return
        if None in self.pads.assign and self.lobby() is None:
            return
        with self.session((str(a_file), str(b_file or a_file)), playthrough, bios) as s:
            if playthrough is not None:
                s.joint.on_write = playthrough.saved
                self.load_cards(s, playthrough)
            self.run_view(s, playthrough, goal=goal)

    def solo(self, picked=None):
        """One game, no partner: 1× boss HP, full XP (the game's duo balancing waits for a
        partner it never hears from). The castle's slot 2 stays as it was. picked: (castle, fresh)
        already chosen (the menu bar's Continue), else the player picks one."""
        picked = picked or self.pick_castle("Solo", "Any castle: yours, or one you joined.")
        if not picked or self.lobby(1, subtitle="Playing solo.") is None:
            return
        castle, fresh = picked
        if not self.castle_on_disc(castle, fresh):
            return
        castle.played_here()
        try:
            with self.online_session(None, castle, rank=0) as s:
                s.solo = True
                s.joint.on_write = castle.saved
                self.continue_castle(s, castle, fresh)
                self.run_view(s, castle)
        finally:
            castle.tidy()

    def continue_castle(self, s, castle, fresh):
        """Loads a castle's cards and joint save (unless it's new) into the game(s)."""
        import rules as castle_rules
        self.current_rules = castle_rules.for_castle(castle, self.settings)  # (its rules decide the players' options too)
        if fresh:
            self.new_castle_start = True
            return
        self.load_cards(s, castle)
        if castle.joint_save.exists() and self.boot_to_title(s, f"Continuing {castle.name}"):
            self.apply_players(s)
            s.joint.start = castle.info.get("start")  # a test castle not saved yet: outside its boss
            s.joint.resume()

    # --- playing

    def session(self, starts, playthrough, bios=None, session_file=None):
        from session import Session
        self.apply_bios(bios)
        return Session(self.disc(), starts=starts, audio=True,
                       session_file=playthrough.joint_save if playthrough else session_file,
                       characters=tuple(self.characters), blob=self.blob())

    def apply_players(self, s):
        """Each game gets its player's character (online: this player's own), from its next load."""
        blob = self.blob()
        for i, g in enumerate(s.games):
            g.host("set_player", character=self.characters[i], options=self.options(i), blob=blob)

    def run_view(self, s, playthrough, goal="", rules=None, joiner=False):
        import rules as castle_rules
        from gameview import GameView
        if self.sound:
            self.sound.music(False)  # the game's own takes over
        if len(s.games) == 1:  # a castle's slot 1 is this machine's player: card A (design/M11)
            cards = (playthrough.card("A"),) if playthrough else None
        else:
            cards = (playthrough.card("A"), playthrough.card("B")) if playthrough else None
        rush = None
        if playthrough is not None and getattr(playthrough, "info", {}).get("rush") is not None and s.joint:
            import bossrush
            info = playthrough.info

            def changed():  # the run, kept in the castle: Continue goes on from this boss
                if rush.joint.start:
                    info["start"] = list(rush.joint.start)
                else:  # Richter, Dracula: their save is in their room (bossrush.load)
                    info.pop("start", None)
                playthrough.save_info()
            rush = bossrush.BossRush(s.joint, s.games, info["rush"], changed)
            goal = goal or f"Boss rush: {len(rush.rows)} bosses. Beat one and you're both at the next."
        self.current_rules = castle_rules.for_castle(playthrough, self.settings) if rules is None else rules
        self.apply_players(s)
        view = GameView(s, self.display, self.pads, self.audio, playthrough, goal,
                        self.settings.get("music", "auto"),
                        castle_rules.for_castle(playthrough, self.settings) if rules is None else rules, cards,
                        profile=bool(os.environ.get("COOP_PROFILE")), launcher=self,
                        partner_vol=self.settings.get("partner_vol", 60), rush=rush, joiner=joiner,
                        script=self.new_game_script(playthrough, joiner) if self.new_castle_start else ())
        self.new_castle_start = False
        self.view = view
        try:
            result = view.run()
        finally:
            self.view = None
        if result == "quit":
            raise SystemExit
        if isinstance(result, tuple) and result[0] == "navigate":
            raise Navigate(result[1])

    def launcher_report(self):
        """F9 in the launcher's menus: a note, then a report of the window and the logs, sent as
        the game view's are (report.py's outbox). False while a game runs: F9 is the game's."""
        import report
        if self.view is not None or self._reporting:
            return False
        self._reporting = True
        try:
            shot = self.display.screenshot()
            note = self.ask_text("Report a problem", "What happened? (optional)  Enter: save the report   Esc: cancel",
                                 limit=300)
            if note is None:
                return True
            try:
                path = report.write_launcher(shot, note)
            except OSError as e:
                self.ui.message("Bug report not saved", f"{e.strerror or e}.")
                return True
            if not report.can_send():
                self.ui.message("Bug report saved", f"{path.name} is in {path.parent}.\nPlease email it to {report.REPORT_EMAIL}.")
            elif self.ui.confirm("Send this report?", "It emails your note, a screenshot and the launcher's logs to the "
                                 "SOTN Co-op team.\nYour folders and IP address are removed.", yes="Send", no="Keep it here"):
                report.queue_send(path, note)
                self.ui.message("Bug report", "It's being sent in the background. Thank you!")
            else:
                self.ui.message("Bug report kept", f"{path.name} is in {path.parent}.")
            return True
        finally:
            self._reporting = False

    @staticmethod
    def new_game_script(castle, joiner):
        """The host's unnamed castle stops at name entry (D126); a joiner's name isn't the castle's."""
        unnamed = castle is not None and not castle.info.get("name") and not joiner
        return NEW_GAME_TO_NAME_ENTRY if unnamed else NEW_GAME_INPUTS

    def load_cards(self, s, playthrough):
        if len(s.games) == 1:
            card = playthrough.card("A")
            if card.exists():
                s.local.load_card(card.read_bytes())
            return
        for who, g in zip("AB", (s.a, s.b)):
            card = playthrough.card(who)
            if card.exists():
                g.load_card(card.read_bytes())

    def boot_to_title(self, s, heading):
        """Steps the game(s) (unseen) to the title screen, with a progress bar."""
        for k in range(120):
            if all(g.read("g_GameState") == 1 for g in s.games):
                return True
            s.step(60)
            if "quit" in self.ui.events():
                raise SystemExit
            self.ui.frame(heading, "Starting the game" if len(s.games) == 1 else "Starting both games")
            self.ui.bar(k, 60)
            self.ui.flip()
        return False

    def castle_on_disc(self, castle, fresh):
        """A castle keeps the game disc it was made on (castle.json "disc", and "mod": it in words).
        A new one is made on the disc in use; an old one switches to its own, without asking. One
        from before game discs is matched by its words. Returns False if its disc can't be had."""
        import library
        if fresh:
            castle.info["disc"], castle.info["mod"] = self.settings.get("game_disc"), self.mod_line()
            castle.save_info()
            return True
        if "disc" in castle.info:
            did = castle.info["disc"] if castle.info["disc"] is None or library.get(self.settings, castle.info["disc"]) else "gone"
        else:  # from before game discs: its randomizer seed in words, or None
            theirs = castle.info.get("mod")
            match = next((g for g in library.discs(self.settings) if library.describe(g) in (theirs, f"Randomizer {theirs}")), None)
            did = None if not theirs else match["id"] if match else "gone"
        if did == "gone":
            return self.ui.confirm("This castle's game disc isn't here",
                                   f"{castle.name} was made on {castle.info.get('mod')}. Make that disc again in Discs & mods "
                                   "› Game discs to play it as it was. Its items and rooms won't match another. Play it anyway?",
                                   yes="Play anyway", no="Back")
        # its disc in use but not made for this version: made now, not played as the plain co-op disc
        if (did != self.settings.get("game_disc") or self.game_disc_unmade()) and not self.use_disc(did):
            return False
        if "disc" not in castle.info:
            castle.info["disc"] = did
            castle.save_info()
        return True

    def play(self, castle, fresh=False):
        if not self.castle_on_disc(castle, fresh):
            return
        castle.played_here()
        try:
            with self.session((None, None), castle) as s:
                s.joint.on_write = castle.saved
                self.continue_castle(s, castle, fresh)
                self.run_view(s, castle)
        finally:
            castle.tidy()

    # --- online co-op (design/M7, design/M7b-netcode.md)

    def _clip_put(self, text):
        try:
            pygame.scrap.put_text(str(text))
        except Exception:  # noqa: BLE001
            pass

    def _clip_code(self):
        """The room code, connect code or ip:port on the clipboard, or "": never the rest of
        what's there (Tucker, 2026-10-28: the Join box had filled with text from another app)."""
        from link.rendezvous import find_connect_code
        try:
            return find_connect_code(pygame.scrap.get_text() or "")
        except Exception:  # noqa: BLE001
            return ""

    def ask_code(self, heading, subtitle, initial=""):
        """Prompts for a room code or IP:port. Typing, Ctrl+V, or paste from a controller (□ / X)."""
        return self.ask_text(heading, subtitle, initial, paste=self._clip_code,
                             footer="Type the code, or Ctrl+V to paste (Square / X on a controller)"
                                    "  ·  Enter: join  ·  Esc: back")

    def ask_text(self, heading, subtitle, initial="", paste=None, footer="", limit=64):
        """A line of text: typed (the on-screen keyboard on a phone), or pasted when `paste` gives
        it (Ctrl+V; Square / X, or A in an empty box, on a controller). Returns it, or None (back)."""
        if self.menus:  # in the game's style (ui/screens/text_entry.py)
            from ui.screens.text_entry import text_entry
            pad, keys = ("{x} done   {s} paste   {o} back", "Type   Ctrl+V: paste   Enter: done   Esc: back") if paste else ("", "")
            return text_entry(self.menus, heading, subtitle, initial, paste, limit, pad, keys)
        from ui.textline import TextLine, draw_caret, typing
        line = TextLine(initial, limit)
        with typing():
            while True:
                for ev in pygame.event.get():
                    if self.display.handle(ev):
                        continue
                    if ev.type in (pygame.QUIT, pygame.WINDOWCLOSE):
                        raise SystemExit
                    if ev.type == MENU_EVENT and self.action(ev.action) is False:
                        raise Navigate(ev.action)
                    if line.handle(ev):
                        continue
                    if ev.type == pygame.KEYDOWN:
                        if ev.key == pygame.K_RETURN:
                            return line.text.strip()
                        if ev.key in (pygame.K_ESCAPE, pygame.K_AC_BACK):
                            return None
                        if ev.key == pygame.K_v and (ev.mod & pygame.KMOD_CTRL) and paste:
                            line.set(paste() or line.text)
                    elif ev.type == pygame.CONTROLLERBUTTONDOWN:
                        if ev.button == pygame.CONTROLLER_BUTTON_B:
                            return None
                        if ev.button == pygame.CONTROLLER_BUTTON_X and paste:
                            line.set(paste() or line.text)
                        elif ev.button in (pygame.CONTROLLER_BUTTON_A, pygame.CONTROLLER_BUTTON_START):
                            if not line.text and paste:
                                line.set(paste())
                            else:
                                return line.text.strip()
                self.ui.frame(heading, subtitle)
                box = pygame.Rect(SIZE[0] // 2 - 260, 230, 520, 52)
                pygame.draw.rect(self.screen, (30, 18, 26), box, border_radius=6)
                pygame.draw.rect(self.screen, GOLD, box, 2, border_radius=6)
                self.screen.blit(self.ui.big.render(streamer_typed(line.text) if paste else line.text, True, INK), (box.x + 16, box.y + 10))
                draw_caret(self.screen, box.x + 16 + self.ui.big.size(line.text[:line.caret])[0], box.y + 12,
                           self.ui.big.get_height() - 4, INK)
                self.ui.footer(footer)
                self.ui.flip()
                pygame.time.wait(16)

    def online_menu(self):
        if self.menus:  # Host or Join, in the game's style
            from ui.screens.pick import pick
            while True:
                last = self.last_room()
                rejoin = [("rejoin", f"Rejoin {last}", "The room you were in last. Hosting the same castle again keeps its code.")] if last else []
                choice = pick(self.menus, "Online co-op", rejoin + [
                    ("host", "Host", "Get a room code for your partner."),
                    ("join", "Join", "Type your partner's room code.")],
                    "You both need the same version.")
                if choice is None:
                    return
                if choice == "rejoin":
                    self.join_online(last)
                elif choice == "host":
                    picked = self.pick_castle("Online co-op: host", "Your partner joins it, and keeps a copy.")
                    if picked:
                        self.host_online(*picked)
                else:
                    self.join_online()
        while True:
            last = self.last_room()
            items = [("Host", "Pick a castle; you get a room code to give your partner"),
                     ("Join your partner", "Type their room code: you play their castle, and keep a copy"),
                     ("Back", "")] + ([(f"Rejoin {last}", "The room you were in last")] if last else [])
            choice = self.ui.menu("Online co-op", items,
                                  "Each of you plays on your own PC or phone, with the same version of SOTN Co-op.")
            if choice is None or choice == 2:
                return
            if choice == 3:
                self.join_online(last)
            elif choice == 0:
                picked = self.pick_castle("Online co-op: host", "Your partner joins it, and keeps a copy.")
                if picked:
                    self.host_online(*picked)
            else:
                self.join_online()

    def online_session(self, start, playthrough, rank=0, peer=None, bios=None, session_file=None):
        from link.connect import GAME_PORT
        from session import OnlineSession
        self.apply_bios(bios)
        return OnlineSession(
            self.disc(), start=start, rank=rank, peer=peer, audio=True, joint=True,
            session_file=playthrough.joint_save if playthrough else session_file,
            patch_crc=self.patch_crc(), blob=self.blob(), mod=self.mod_line(),
            # tests: a fixed port (Android emulators: design/M9); else the usual one, which the LAN
            # broadcast finds (link/connect.py), or any free one
            port=int(os.environ["COOP_PORT"]) if os.environ.get("COOP_PORT") else (GAME_PORT, 0),
            in_process=ANDROID,  # Android can't start worker processes
        )

    def partner_line(self, s, waiting, choice=None):
        """For the lobby's partner card: (text, connected, room_seats or None), once a frame. choice:
        this player's character so far, told to the others. Raises ConnectFailed."""
        if choice != getattr(s, "choice_told", ""):
            s.choice_told = choice
            s.local.host("set_choice", choice)
        if getattr(s, "room_on", False):
            return self.room_line(s, waiting)
        st = s.local.host("handshake_tick")
        c = s.local.host("connect_status") or {}
        if st.get("mismatch"):
            raise ConnectFailed(st["mismatch"], st.get("partner_hello"))
        if st.get("partner_hello") and c.get("state", "connected") == "connected":
            ping = f"ping {st['rtt_ms']} ms" if st.get("rtt_ms") is not None else "measuring the ping…"
            return f"Connected!\n{ping}", True, None
        if c.get("state") == "failed":
            raise ConnectFailed(c.get("reason") or "")
        if c.get("left_s") is not None:
            # which step it's on: says at once which side is stuck (a real device test, 2026-10-23)
            step = {"starting": "Finding my address", "waiting": "Waiting for your partner's game",
                    "punching": "Found your partner: reaching them"}.get(c.get("state"), "Still looking")
            if c.get("relay_error") and c.get("state") == "waiting":  # say so now, not in five minutes
                step = "Can't reach the room-code server\nLooking on this Wi-Fi"
            waiting += f"\n{step}: {c['left_s'] // 60}:{c['left_s'] % 60:02d} left"
        return waiting, False, None

    def player_id(self):
        """This player's lasting id (M17): a castle gives them back their own slot by it."""
        if not self.settings.get("player_id"):
            import secrets
            self.settings["player_id"] = secrets.token_hex(6)
            save_settings(self.settings)
        return self.settings["player_id"]

    def room_seats(self, st):
        """A room of 3 or 4 for the lobby: {"seats": the other players' places in order, "notice"}.
        Each {"title", "in", "character", "playable", "name", "state", "ping"}. None for a room of
        two, or before a joiner is in (how many it holds isn't known yet)."""
        if st["me"] is None or st.get("max", 2) < 3:
            return None
        seats = []
        for n in range(max(st["max"], *(p + 1 for p in st["players"]))):
            if n == st["me"]:
                continue
            p = st["partners"].get(n) or {}
            hello = p.get("partner_hello")
            who = hello.get("who") if hello and isinstance(hello.get("who"), dict) else {}  # (1.5.17 doesn't say)
            char = who.get("char")
            char = char if type(char) is int and 0 <= char < len(CHARACTERS) else None
            seats.append({"title": "Host" if n == 0 else f"Player {n + 1}", "in": n in st["players"],
                          "character": char, "playable": char is not None and self.playable(char),
                          "name": FAMILIES[family_of(char)][0] if char is not None else "",
                          "state": "Joining" if not hello else "Playing" if who.get("playing") is True else
                                   "Choosing" if who else "Connected",
                          "ping": f"{p['rtt_ms']} ms" if p.get("rtt_ms") is not None else ""})
        return {"seats": seats, "notice": (st.get("waiting") or {}).get("notice") or ""}

    def room_line(self, s, waiting):
        """partner_line for a room of up to four (M17): connected once anyone's in."""
        st = s.room_status(True)
        partners = {n: p for n, p in st["partners"].items() if p.get("partner_hello") and p["state"] == "connected"}
        if partners:
            rtts = [p.get("rtt_ms") for p in partners.values() if p.get("rtt_ms") is not None]
            ping = f"ping {max(rtts)} ms" if rtts else "measuring the ping…"
            n = len(st["players"])
            return f"Connected!\n{n} players\n{ping}" if n > 2 else f"Connected!\n{ping}", True, self.room_seats(st)
        c = st.get("waiting") or {}
        if c.get("mismatch") and st["me"] is None:
            raise ConnectFailed(c["mismatch"], c.get("partner_hello"))
        if c.get("state") == "failed" and st["me"] is None:
            raise ConnectFailed(c.get("reason") or "")
        if c.get("left_s") is not None:
            step = {"starting": "Finding my address", "waiting": "Waiting for your partner's game",
                    "punching": "Found your partner: reaching them"}.get(c.get("state"), "Still looking")
            if c.get("relay_error") and c.get("state") == "waiting":
                step = "Can't reach the room-code server\nLooking on this Wi-Fi"
            waiting += f"\n{step}: {c['left_s'] // 60}:{c['left_s'] % 60:02d} left"
        elif st["me"] == 0:  # hosting: the door stays open as long as the castle is
            waiting += ("\n" + c["notice"] if c.get("notice") else
                        "\nCan't reach the room-code server\nLooking on this Wi-Fi" if c.get("relay_error") else
                        "\nWaiting for your partner's game")
        return waiting, False, self.room_seats(st)

    def host_online(self, castle, fresh=False):
        if not self.castle_on_disc(castle, fresh):
            return
        castle.played_here()
        try:
            self._host_online(castle, fresh)
        finally:
            self.room_code = ""
            castle.tidy()

    def _host_online(self, playthrough, fresh):
        import rules as castle_rules
        from link.rendezvous import make_room_code
        with self.online_session(None, playthrough, rank=0) as s:
            s.joint.on_write = playthrough.saved
            s.local.host("set_castle", playthrough.meta())  # the joiner keeps a copy (design/M11)
            s.local.host("set_fresh", fresh)
            rules = castle_rules.for_castle(playthrough, self.settings)
            s.local.host("set_rules", castle_rules.encode(rules), rules)  # the castle's: for the session (D162)
            room = self.room_code = self.castle_room(playthrough, make_room_code)
            self._clip_put(room)
            # anyone with the code drops in, up to the castle's Max players (M17: 2 unless it's chosen)
            s.start_room(room, True, pid=self.player_id(), app=VERSION, max_players=rules["max_players"])
            self.room_info = f"Hosting room {room}, on UDP port {s.port}."
            self.hosting_session = s
            try:
                pvp_line = "\nPvP is on." if rules["pvp"] else ""
                if self.lobby(1, lambda c: self.partner_line(s, f"Room code\n{room}\nIt's on your clipboard:\nsend it to them.{pvp_line}", c),
                              f"Hosting room {room}") is None:
                    return
            except ConnectFailed as e:
                self.ui.message("Couldn't reach your partner", str(e))
                return
            finally:
                self.room_info = ""
            try:
                self.continue_castle(s, playthrough, fresh)
                self.run_view(s, playthrough)
            finally:
                self.hosting_session = None

    def host_addresses(self):
        """#326: while hosting, (LAN ip:port, internet ip:port or ""): a partner can Join by address."""
        s = getattr(self, "hosting_session", None)
        if s is None:
            return None
        from link.rendezvous import host_addresses
        try:
            room = s.room_status(False) if getattr(s, "room_on", False) else None
        except Exception:  # noqa: BLE001 (the game's worker closing)
            room = None
        return host_addresses(s.port, (room or {}).get("waiting"))

    def address_info(self):
        got = self.host_addresses()
        if not got:
            return ""
        lan, public = got
        return (f"\nYour address on this network: {lan}" +
                (f"\nOver the internet: {public} (with UDP port {lan.rsplit(':', 1)[1]} forwarded to this device)"
                 if public else "") + "\nA partner can type it in Join instead of the room code.")

    def castle_room(self, castle, make):
        """The castle's room code: the one it was last hosted with, while that's recent, so a
        partner who dropped out rejoins with the code they have (#318); else a new one."""
        last = castle.info.get("room") if isinstance(castle.info.get("room"), dict) else {}
        recent = isinstance(last.get("at"), (int, float)) and 0 <= time.time() - last["at"] < REJOIN_S
        code = last.get("code") if recent and isinstance(last.get("code"), str) else make()
        castle.info["room"] = {"code": code, "at": time.time()}
        castle.save_info()
        return code

    def last_room(self):
        """The room code this player last joined, while it's recent (#318), else ""."""
        last = self.settings.get("last_room")
        if not isinstance(last, dict) or not isinstance(last.get("code"), str):
            return ""
        at = last.get("at")
        return last["code"] if isinstance(at, (int, float)) and 0 <= time.time() - at < REJOIN_S else ""

    def offer_their_disc(self, failed):
        """Refused for being on another game disc than the host: if this player has the host's,
        offer to switch to it. True if it was offered (and said what's next)."""
        import library
        if "mod" not in failed.theirs or failed.theirs.get("mod") == self.mod_line():
            return False
        want = failed.theirs.get("mod")
        match = None if want is None else next((g for g in library.discs(self.settings) if library.describe(g) == want), None)
        if want is not None and not match:
            return False
        name = library.name(match)
        if not self.ui.confirm("Your partner is on another game disc", f"{failed}\nYou have it: {name}. Switch to it?",
                               yes="Switch to it", no="Not now"):
            return True
        if self.use_disc(match["id"] if match else None):
            self.ui.message("Switched", f"You're on {name} now. Ask your partner to host again, then join them.")
        return True

    def join_online(self, rejoin=""):
        """rejoin: a room code to join straight away (Rejoin, #318); a failure asks for one."""
        import rules as castle_rules
        from archive import Castle
        from link.rendezvous import ConnectError, parse_connect_input
        code = ""
        while True:
            if rejoin:
                code, rejoin = rejoin, ""
            else:
                code = self.ask_code("Join your partner",
                                     "Type the room code your partner gives you (like BAT-7K2Q).",
                                     initial=code or self._clip_code())
            if code is None:
                return
            try:
                kind, target = parse_connect_input(code)
            except ConnectError as e:
                self.ui.message("Check that code", str(e))
                continue
            with self.online_session(None, None, rank=1) as s:
                if kind == "room":
                    s.start_room(target, False, pid=self.player_id(), app=VERSION)
                    waiting = f"Room\n{target}\nlooking for your partner…"
                else:
                    s.start_room(None, False, pid=self.player_id(), app=VERSION, address=target)
                    waiting = f"{target[0]}:{target[1]}\nconnecting…"
                try:
                    if self.lobby(1, lambda c: self.partner_line(s, waiting, c), "Joining your partner") is None:
                        continue
                except ConnectFailed as e:
                    if not self.offer_their_disc(e):
                        self.ui.message("Couldn't reach your partner", str(e))
                    continue
                if kind == "room":  # Rejoin offers it next time (#318)
                    self.settings["last_room"] = {"code": target, "at": time.time()}
                    save_settings(self.settings)
                # The host's castle: this player's copy of it (design/M11)
                theirs = s.local.host("status").get("partner_hello") or {}
                meta = theirs.get("castle")
                castle = Castle.receive(meta) if meta else Castle.new(received=True)
                rules = castle_rules.clean(theirs.get("rules"))  # the host's castle, the host's rules (D162)
                castle.set_rules(rules)
                castle.info["mod"] = self.mod_line()  # the host's too: HELO refused any other (link/host.py)
                castle.info["disc"] = self.settings.get("game_disc")
                castle.save_info()
                s.joint.path = castle.joint_save
                s.joint.on_write = lambda blobs, c=castle: c.saved(blobs, theirs=True)
                self.load_cards(s, castle)
                self.new_castle_start = bool(theirs.get("fresh"))
                try:
                    changed = castle_rules.changed(rules)
                    self.run_view(s, castle, rules=rules, joiner=True,
                                  goal="This castle's rules differ: " + ", ".join(changed) if changed else "")
                finally:
                    s.joint.on_write = None
                castle.tidy()
                return

    # --- the rest

    def save_history(self, p):
        """A castle's moments (#278: Triangle in Load castle, and Developer › Savestates): pick one,
        and the castle plays from there. Its saves and cards are the castle's own, as they are now."""
        from archive import Castle, load_pair
        ui = self.ui
        pairs = p.savestate_pairs()
        if not pairs:
            ui.message("Save history", f"{p.name}: no moments yet. One is kept at each new area, boss fight and quit.")
            return
        if self.menus:
            from ui.screens.castles import save_history
            k = save_history(self.menus, p.name, [label for label, _, _ in pairs])
        else:  # (a list that doesn't scroll: the newest)
            k = ui.menu(f"Save history: {p.name}", [(label, "") for label, _, _ in pairs[:9]],
                        "Newest first. Play the castle from one of these moments. Then save at a coffin to keep it.")
        if k is None:
            return
        label, fa, fb = pairs[k]
        from ui.screens.castles import moment_label
        mode = self.pick_mode("Play from here", moment_label(label))
        if mode is None:
            return
        a, b = load_pair(fa, fb)
        with tempfile.TemporaryDirectory(prefix="coop-") as tmp:
            (Path(tmp) / "A.state").write_bytes(a)
            if b is not None:  # (a moment of a solo or online game has A's state only)
                (Path(tmp) / "B.state").write_bytes(b)
            bios = Castle.state_bios(fa, BUNDLED_BIOS.parent, self.settings.get("bios") or LEGACY_BIOS)
            self.play_from(mode, Path(tmp) / "A.state", Path(tmp) / "B.state" if b is not None else None, p, bios)

    def savestates(self):
        from archive import Castle, load_pair
        ui = self.ui
        while True:
            pts = Castle.all()
            if not pts:
                ui.message("Savestates", "No castles yet.")
                return
            choice = ui.menu("Savestates", [(f"{p.name}  —  {human(p.savestates_size())}", f"{len(p.savestate_pairs())} moments")
                                            for p in pts],
                             "Made at moments worth going back to: a new area, a boss, quitting. Never deleted unless you ask.",
                             self.storage_line())
            if choice is None:
                return
            p = pts[choice]
            act = ui.menu(p.name, [("Go back to a moment", ""), ("Open the folder", str(p.states)),
                                   ("Delete this playthrough's savestates", "Your saves (memory cards) are kept")],
                          f"{len(p.savestate_pairs())} moments, {human(p.savestates_size())}")
            if act == 0:
                self.save_history(p)
            elif act == 1:
                paths.open_folder(p.states)
            elif act == 2:
                if ui.confirm("Delete savestates?",
                              f"{p.name}: {len(p.savestate_pairs())} moments, {human(p.savestates_size())}.\n"
                              "Your saves (memory cards and joint save) are kept. This can't be undone.",
                              yes="Delete them", no="Keep them"):
                    p.delete_savestates()

    def debug_starts(self):
        import debugstarts
        starts = debugstarts.load(self.starts_dir(), self.patch_crc())
        if not starts or not any(v.get("save") for v in starts.values()):
            ask = ("They haven't been made for this version yet (about a minute). Make them now?" if not starts else
                   "There are new ones: one before each story scene, and one outside each boss, with the\n"
                   "level and gear a player usually has by then. Make them now (about a minute)?")
            if self.ui.confirm("Debug starts", ask):
                self.make_debug_starts()
            starts = debugstarts.load(self.starts_dir(), self.patch_crc())
            if not starts:
                return
        while True:
            groups = [("Bosses", "Outside each boss of the first castle, with a typical player's progress", "boss"),
                      ("Scenes", "Before each story scene of the first castle, with the progress of that point", "scene"),
                      ("Places", "Spots along the route, with the gear from the start", None)]
            group = self.ui.menu("Debug starts", [g[:2] for g in groups],
                                 "Solo or couch, the game(s) start here, with throwaway memory cards. F9 still saves a bug report.")
            if group is None:
                return
            kind = groups[group][2]
            names = [n for n in starts if (kind and starts[n].get(kind)) or
                     (not kind and not starts[n].get("boss") and not starts[n].get("scene"))]
            k = self.ui.menu(groups[group][0],
                             [(n.removeprefix("Boss: ").removeprefix("Scene: "), starts[n]["about"]) for n in names])
            if k is not None:
                break
        start = starts[names[k]]
        mode = self.pick_mode(names[k].removeprefix("Boss: ").removeprefix("Scene: "), start["about"])
        if mode is None:
            return
        goal = f"Debug start: {names[k]} — {start['about']}"
        if start.get("save") and start.get("start") and (self.starts_dir() / start["save"]).exists():
            # its save, loaded, then the arrival at its spot: as a test castle, so the lobby's
            # characters play it (a savestate holds whoever made it: Alucard; playtest 2026-11-14)
            return self.play_save(mode, (self.starts_dir() / start["save"]).read_bytes(), start["start"], goal)
        self.play_from(mode, self.starts_dir() / start["file"], None, None, goal=goal)

    def play_save(self, mode, save, start, goal=""):
        """A save (a debug start's) played solo or on the couch with no castle: loaded from the title
        as a castle's is, then each player arrives at start (stage, room, x, y)."""
        from link.jointsave import write_session
        if mode == "solo" and self.lobby(1, subtitle="Playing solo.") is None:
            return
        if mode != "solo" and None in self.pads.assign and self.lobby() is None:
            return
        with tempfile.TemporaryDirectory(prefix="coop-") as tmp:
            path = Path(tmp) / "start.coop"
            write_session(path, [save])
            s = self.online_session(None, None, rank=0, session_file=path) if mode == "solo" else \
                self.session((None, None), None, session_file=path)
            with s:
                if mode == "solo":
                    s.solo = True
                if not self.boot_to_title(s, "Debug start"):
                    return
                self.apply_players(s)
                s.joint.start = tuple(start)
                s.joint.resume()
                self.run_view(s, None, goal=goal)

    def open_rules(self):
        """Options › Open settings: the rules of the castle being played; from the menus, pick one."""
        import rules as castle_rules
        from archive import Castle
        view = self.view
        if view:
            def apply(rules):
                view.set_rules(rules)
                if view.playthrough:
                    view.playthrough.set_rules(view.rules)
                self.current_rules = view.rules
            self.rules_menu(view.playthrough.name if view.playthrough else "This session", dict(view.rules), apply, view.joiner)
            return
        while True:
            castles = Castle.all()
            if not castles:
                self.ui.message("Castle settings", "Each castle has its own settings: start one first.")
                return
            k = self.ui.menu("Castle rules: which castle?", [(c.name, c.summary()) for c in castles],
                             "Each castle has its own rules. Online, the host's go for both players.")
            if k is None:
                return
            castle = castles[k]
            self.rules_menu(castle.name, castle_rules.for_castle(castle, self.settings), castle.set_rules, disc=castle.info.get("disc"))

    def rules_menu(self, name, rules, apply, read_only=False, start=False, mode=None, disc=False):
        """The rules, one per row: sliders move with left / right (or a click on the bar), toggles
        with OK. Each change goes through apply(rules) at once. disc: the game disc (library id) the
        castle is played on, if not the one in use; SOTN Ultimate's adds its own choices."""
        import library
        import rules as castle_rules
        if self.menus:  # in the game's style (ui/screens/castle_settings.py)
            from ui.screens.castle_settings import castle_settings
            shown = castle_rules.clean(rules)
            if isinstance(mode, dict) and "presets" in mode:  # a new castle: the preset it picks
                ultimate = lambda: library.is_ultimate(library.get(self.settings, mode.get("preset")))  # noqa: E731
            else:
                ultimate = library.is_ultimate(library.get(self.settings, self.settings.get("game_disc") if disc is False else disc))
            return castle_settings(self.menus, name, shown, apply, read_only, start, mode, ultimate)
        ui, sel = self.ui, 0
        rules = castle_rules.clean(rules)
        sliders = {s[0]: s for s in castle_rules.SLIDERS}
        toggles = {t[0]: t for t in castle_rules.TOGGLES}

        def rows():
            out = [("start", "")] if start else []
            out.append(("difficulty", ""))
            if castle_rules.difficulty(rules) == castle_rules.CUSTOM:  # the sliders, only then (#316)
                out += [("slider", key) for key in sliders]
            out += [("toggle", key) for key in toggles]
            if rules["remap"]:
                out += [("button", b) for b in castle_rules.REMAP_BUTTONS]
            return out + ([] if read_only else [("defaults", "")])

        def row_text(kind, key):
            names = castle_rules.BUTTON_NAMES
            if kind == "start":
                return "Start", "Play with these rules"
            if kind == "difficulty":
                return f"Difficulty: {castle_rules.difficulty(rules)}", "Left / right. Custom: set each yourself"
            if kind == "slider":
                return f"{sliders[key][1]}: {rules[key]}%", sliders[key][2]
            if kind == "toggle":
                return f"{toggles[key][1]}: {'on' if rules[key] else 'off'}", toggles[key][2]
            if kind == "button":
                return f"{names[key]} acts as: {names[rules['remap_map'].get(key, key)]}", "For both players"
            return "Back to the defaults", "Every rule as it comes"

        def change(row, step):
            kind, key = row
            if read_only:
                return
            if kind == "difficulty":
                castle_rules.set_difficulty(rules, castle_rules.next_difficulty(rules, step or 1))
            elif kind == "slider":
                _, _, _, _, low, high, each = sliders[key]
                rules[key] = max(low, min(high, rules[key] + step * each))
            elif kind == "toggle":
                castle_rules.toggle(rules, key)
            elif kind == "button":
                castle_rules.set_target(rules, key, castle_rules.next_target(rules, key))
            else:
                rules.clear()
                rules.update(castle_rules.clean({}))
            apply(dict(rules))

        while True:
            table = rows()
            sel = min(sel, len(table) - 1)
            for a in ui.events():
                if a == "quit":
                    raise SystemExit
                if a == "back":
                    return
                if a == "up":
                    sel = (sel - 1) % len(table)
                elif a == "down":
                    sel = (sel + 1) % len(table)
                elif a in ("left", "right"):
                    if table[sel][0] in ("slider", "difficulty"):
                        change(table[sel], 1 if a == "right" else -1)
                elif a == "ok":
                    if table[sel][0] == "start":
                        return
                    if table[sel][0] != "slider":
                        change(table[sel], 0)
                elif isinstance(a, tuple) and a[0] == "hover" and a[1] < len(table):
                    sel = a[1]
                elif isinstance(a, tuple) and a[0] == "click":
                    if a[1] >= 1000:  # a slider's bar: where it was clicked
                        sel = a[1] - 1000
                        low, high, each = sliders[table[sel][1]][4:]
                        at = self.display.to_canvas(pygame.mouse.get_pos())
                        share = ((at[0] if at else BAR_X) - BAR_X) / BAR_W
                        rules[table[sel][1]] = low + round(max(0, min(1, share)) * (high - low) / each) * each
                        if not read_only:
                            apply(dict(rules))
                    elif a[1] < len(table):
                        sel = a[1]
                        if table[sel][0] != "slider":
                            change(table[sel], 0)
                    continue
            table = rows()
            sel = min(sel, len(table) - 1)
            ui.frame("Castle rules", name + ("\nThe host's rules: only the host can change them." if read_only else ""))
            ui.items([row_text(*r) for r in table], sel, top=172)
            for k, rect in list(ui._rects):
                if table[k][0] == "slider":
                    key = table[k][1]
                    low, high = sliders[key][4:6]
                    bar = pygame.Rect(BAR_X, rect.y + 13, BAR_W, 8)
                    pygame.draw.rect(self.screen, (60, 40, 50), bar, border_radius=4)
                    done = pygame.Rect(bar.x, bar.y, bar.w * (rules[key] - low) // (high - low), 8)
                    pygame.draw.rect(self.screen, GOLD if k == sel else DIM, done, border_radius=4)
                    ui._rects.append((1000 + k, bar.inflate(8, 20)))
            ui.footer("Left / right: change a slider   ·   Cross / A / Enter: switch a rule   ·   Esc: back"
                      if not read_only else "Esc: back")
            ui.flip()
            pygame.time.wait(16)

    # --- Options (ui/screens/options.py): the menu bar's items and the app's settings, for a controller too

    NETSIMS = (None, "transatlantic", "wifi", "cellular")
    NETSIM_NAMES = {None: "Off", "transatlantic": "Across an ocean", "wifi": "Bad Wi-Fi", "cellular": "Phone hotspot"}

    def option_rows(self):
        st = self.settings

        def switch(key, label, hint, default=False):
            return {"kind": "switch", "key": key, "label": label, "hint": hint, "value": bool(st.get(key, default))}

        def action(key, label, hint, value=""):
            return {"kind": "action", "key": key, "label": label, "hint": hint, "value": value}
        head = lambda label: {"kind": "head", "key": None, "label": label}  # noqa: E731
        from link.mailbox import WIDE_SHAPES
        rows = [head("View"),
                {"kind": "choice", "key": "layout", "label": "Couch co-op layout", "value": LAYOUT_NAMES[st.get("layout", "auto")],
                 "hint": "How two games share the window."},
                switch("_fullscreen", "Fullscreen", "Also F11 or Alt+Enter."),
                {"kind": "choice", "key": "wide", "label": "Screen shape", "value": WIDE_SHAPES[wide_shape(st)],
                 "hint": "Wider shows more of the castle. Experimental."},
                head("Sound"),
                {"kind": "choice", "key": "music", "label": "Music", "value": {"auto": "Automatic", "left": "Left game", "right": "Right game"}[st.get("music", "auto")],
                 "hint": "Which game's music plays, on the couch."},
                {"kind": "slider", "key": "partner_vol", "label": "Partner's sounds", "value": st.get("partner_vol", 60), "low": 0, "high": 100, "step": 10,
                 "hint": "Your partner's attacks and steps."},
                switch("menu_music", "Menu music", "The title screen's music.", True),
                {"kind": "slider", "key": "menu_volume", "label": "Menu volume", "value": st.get("menu_volume", 70), "low": 0, "high": 100, "step": 10,
                 "hint": "The menus' music and sounds."},
                head("While you play"),
                switch("partner_hp", "Partner's health bar", "Under your own.", True),
                switch("partner_tint", "Tint the partner", "Tells two of the same character apart.", True),
                switch("spell_triggers", "Spells on triggers", "Alucard: R2 or L2 with a face button casts a spell."),
                switch("alucard_hud", "Alucard's health bar", "Richter and Maria get Alucard's display."),
                switch("show_ping", "Show ping", "Online: your partner's ping, top right."),
                switch("streamer", "Streamer mode", "Hides room codes and addresses on screen. They're still copied for you."),
                head("Controls"),
                action("controls", "Your settings", "Each player's buttons, shortcuts and spells. Also in the pause menu."),
                action("controllers", "Who plays with which controller", "Give each controller a player."),
                action("keys", "Default keys", "The keyboard's standard keys. Change them in Your settings."),
                head("PlayStation"),
                action("bios", "BIOS", "Built-in OpenBIOS, or your console's own.",
                       "OpenBIOS" if self.bios() == BUNDLED_BIOS else Path(self.bios()).name),
                head("Help"),
                action("help_play", "How to play", "Playing together, castles, characters."),
                action("help_relics", "Relics and moves", "Which relic unlocks which of Richter's and Maria's moves."),
                action("help_online", "Online troubleshooting", "If you can't connect."),
                action("about", "About SOTN Co-op", "The version, and where your saves are.", VERSION),
                action("check_updates", "Check for updates", "Looks for a newer version now."),
                action("other_versions", "Install another version", "Go back to an earlier version, or forward again."),
                action("data_folder", "Open the data folder", str(paths.data_dir())),
                head("Developer"),
                action("savestates", "Savestates", "Go back to a moment in a castle."),
                action("debug_starts", "Debug starts", "Start anywhere, for testing."),
                {"kind": "choice", "key": "netsim", "label": "Simulate a network", "value": self.NETSIM_NAMES.get(st.get("netsim"), "Off"),
                 "hint": "Online, as if on a worse connection."},
                action("open_log", "Open the log", "The launcher's log.")]
        if ANDROID:  # always fullscreen, no file manager to open folders in, no BIOS file to pick
            rows = [r for r in rows if r["key"] not in ("_fullscreen", "data_folder", "open_log", "bios")]
            rows = [r for k, r in enumerate(rows) if not (r["kind"] == "head" and (k + 1 == len(rows) or rows[k + 1]["kind"] == "head"))]
        return rows

    def change_option(self, key, step):
        st = self.settings
        if key == "layout":
            order = list(LAYOUT_NAMES)
            st["layout"] = order[(order.index(st.get("layout", "auto")) + (step or 1)) % len(order)]
        elif key == "wide":
            from link.mailbox import WIDE_SHAPES
            st["wide"] = (self.wide_shape() + (step or 1)) % len(WIDE_SHAPES)
            self.refresh_players()
        elif key == "music":
            order = ["auto", "left", "right"]
            st["music"] = order[(order.index(st.get("music", "auto")) + (step or 1)) % 3]
        elif key == "netsim":
            order = list(self.NETSIMS)
            now = st.get("netsim") if st.get("netsim") in order else None
            st["netsim"] = order[(order.index(now) + (step or 1)) % len(order)]
        elif key in ("partner_vol", "menu_volume"):
            st[key] = max(0, min(100, st.get(key, 60 if key == "partner_vol" else 70) + step * 10))
        elif key == "_fullscreen":
            if (step == 0) or (step > 0) != self.display.fullscreen:
                self.display.toggle_fullscreen()
        else:  # a switch
            defaults = {"partner_hp": True, "partner_tint": True, "menu_music": True}
            now = bool(st.get(key, defaults.get(key, False)))
            st[key] = (not now) if step == 0 else step > 0
        if key in ("menu_music", "menu_volume") and self.sound:
            self.sound.refresh()
        save_settings(st)
        self.menubar.update(st)
        import streamer
        streamer.on = bool(st.get("streamer"))

    def options_screen(self):
        from ui.screens.options import options
        sel = 0
        while True:
            got = options(self.menus, self.option_rows, self.change_option, sel, pages=True)
            if got is None:
                return
            key, sel = got
            if key == "controls":
                self.controls_menu()
            elif key == "bios":
                self.choose_bios()
            elif key in ("controllers", "savestates", "debug_starts"):
                self.go(key)
            else:
                self.action(key)  # help pages, About, the data folder, the log

    def settings_menu(self):
        if self.menus:
            return self.options_screen()
        ui = self.ui
        sel = 0
        while True:
            st = self.settings
            items = [(f"Layout: {LAYOUT_NAMES[st.get('layout', 'auto')]}", "Couch: how the two games share the window"),
                     (f"Music: {st.get('music', 'auto')}", "Couch: which game plays the music (auto: the left one while it's in play)"),
                     (f"Partner's sounds: {st.get('partner_vol', 60)}%", "How loud your partner's attacks and steps are, in your game"),
                     (f"Partner's health bar: {'on' if st.get('partner_hp', True) else 'off'}", "Under your own health, while you play together"),
                     (f"Tint the partner: {'on' if st.get('partner_tint', True) else 'off'}", "Tell two players of the same character apart"),
                     (f"Spells on triggers: {'on' if st.get('spell_triggers') else 'off'}", "Alucard: hold R2 with Square, Circle, Cross or Triangle: Dark Metamorphosis, Summon Spirit, Hellfire, Tetra Spirit. L2 with Square or Circle: Soul Steal, Sword Brothers"),
                     (f"Alucard's health bar: {'on' if st.get('alucard_hud') else 'off'}", "Richter and Maria: his health and hearts display"),
                     (f"Show ping: {'on' if st.get('show_ping') else 'off'}", "Online: the round trip to your partner, top right while you play"),
                     ("Castle rules", "XP, damage, enemy HP, PvP and everything co-op changes: each castle has its own"),
                     ("Game files", "Your Symphony of the Night disc, Dracula X Chronicles (adds Maria), the BIOS"),
                     ("Controls", "Each player's button shortcuts, and Alucard's spells on the right stick"),
                     ("Open the data folder", str(paths.data_dir()))]
            k = ui.menu("Settings", items, footer=self.storage_line(), sel=sel)
            if k is None:
                return
            sel = k
            if k == 0:
                order = list(LAYOUT_NAMES)
                st["layout"] = order[(order.index(st.get("layout", "auto")) + 1) % len(order)]
            elif k == 1:
                st["music"] = {"auto": "left", "left": "right", "right": "auto"}[st.get("music", "auto")]
            elif k == 2:
                st["partner_vol"] = {20: 40, 40: 60, 60: 80, 80: 100}.get(st.get("partner_vol", 60), 20)
            elif k == 3:
                st["partner_hp"] = not st.get("partner_hp", True)
            elif k == 4:
                st["partner_tint"] = not st.get("partner_tint", True)
            elif k == 5:
                st["spell_triggers"] = not st.get("spell_triggers")
            elif k == 6:
                st["alucard_hud"] = not st.get("alucard_hud")
            elif k == 7:
                st["show_ping"] = not st.get("show_ping")
            elif k == 8:
                self.open_rules()
            elif k == 9:
                self.game_files()
            elif k == 10:
                self.controls_menu()
            elif k == 11:
                paths.open_folder(paths.data_dir())
            save_settings(st)
            self.menubar.update(st)

    def choose_bios(self):
        ui = self.ui
        k = ui.menu("BIOS", [("Use OpenBIOS (included)", "An open-source BIOS; co-op is tested with it"),
                             ("Use my console's BIOS", "")],
                    "A PlayStation BIOS file, dumped from your own console:\n"
                    "USA \"SCPH-1001\", \"SCPH-5501\" or \"SCPH-7001\" (a 512 KB file, e.g. scph5501.bin).")
        if k == 0:
            self.settings["bios"] = None
        elif k == 1:
            path = pick_file("Your PlayStation BIOS", [("BIOS", "*.bin *.BIN"), ("All", "*.*")])
            if path:
                if path.stat().st_size != 512 * 1024:
                    ui.message("That's not a BIOS", f"{path.name} is {human(path.stat().st_size)}: a PlayStation BIOS is 512 KB.")
                    return
                self.settings["bios"] = str(path)
        save_settings(self.settings)


def main():
    if "--crash-window" in sys.argv:  # crash_window.py: the game's stopped, in another process
        import crash_window
        crash_window.run(sys.argv[sys.argv.index("--crash-window") + 1])
        return
    logging.basicConfig(filename=paths.data_dir() / "launcher.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    if ANDROID:  # and to logcat too, where android/device.py log reads it
        logging.getLogger().addHandler(logging.StreamHandler(sys.stderr))
    os.environ["COOP_WORKER_LOG"] = str(paths.data_dir() / "session.log")  # the game processes' log
    log.info("start %s", VERSION)
    app = None
    try:
        app = Launcher()
        app.wizard()
        app.home()
    except SystemExit:
        pass
    except Exception:
        log.exception("crash")
        raise
    finally:
        if app:
            app.display.remember()
            save_settings(app.settings)
        pygame.quit()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
