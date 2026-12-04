"""Headless, frame-stepped SOTN emulator for tests: SwanStation (libretro) driven from Python.

    with Emu(disc) as emu:
        emu.step(60, p1="right")              # hold right for 60 frames
        x = emu.read("g_Player")              # u32 at a decomp symbol
        state = emu.save_state(); emu.load_state(state)

Deterministic by construction: fixed core options, empty memory cards in a fresh temp dir,
no wall-clock input. Two Emu instances fed the same inputs produce identical RAM (lockstep.py).
"""

import logging
import os
import re
import struct
import tempfile
from pathlib import Path

import libretro
from libretro import DictOptionDriver, Session
from libretro.drivers import ExplicitPathDriver
from libretro.drivers.audio.array import ArrayAudioDriver
from libretro.drivers.environment import composite as _composite
from libretro.drivers.input.iterable import IterableInputDriver

from coop_env import BIOS, REPO, TOOLS

# libretro.py 0.12 bug: a NULL frame pointer arrives as value None, not 0. Treat it as "dupe frame".
_orig_video_refresh = _composite.CompositeEnvironmentDriver.video_refresh


def _video_refresh(self, data, width, height, pitch):
    if data is None or data.value is None:
        return self._video.refresh(_composite.FrameBufferSpecial.DUPE, width, height, pitch)
    return _orig_video_refresh(self, data, width, height, pitch)


_composite.CompositeEnvironmentDriver.video_refresh = _video_refresh

KEPT_STATES = 2  # keep_state()
# libretro joypad ids. SwanStation maps cross=B, circle=A, square=Y, triangle=X.
BUTTONS = {
    "cross": 0, "square": 1, "select": 2, "start": 3, "up": 4, "down": 5, "left": 6, "right": 7,
    "circle": 8, "triangle": 9, "l1": 10, "r1": 11, "l2": 12, "r2": 13, "l3": 14, "r3": 15,
}
# Buttons a PlayStation pad lacks (design/M8b §3.2): the game gets them through its mailbox
# (CoopLink.padExtra, PADX_* in module/link.h), written right before the frame like the pad.
EXTRA = {"rs_up": 1, "rs_right": 2, "rs_down": 4, "rs_left": 8}
_JOYPAD_MASK = 256
ENTITY_SIZE = 0xBC


def pad(buttons):
    """'right+cross' / ['right', 'cross'] / int bitmask -> libretro bitmask."""
    if isinstance(buttons, int):
        return buttons
    if isinstance(buttons, str):
        buttons = [b for b in buttons.split("+") if b]
    return sum(1 << BUTTONS[b] for b in buttons if b not in EXTRA)


def pad_extra(buttons):
    """The EXTRA bits in a pad ('up+rs_left' -> 8)."""
    if isinstance(buttons, int):
        return 0
    if isinstance(buttons, str):
        buttons = buttons.split("+")
    return sum(EXTRA.get(b, 0) for b in buttons)


class _PadDriver(IterableInputDriver):
    """Holds the current button mask per port; the harness sets it before each frame."""

    def __init__(self):
        super().__init__(max_users=2)
        self.pads = [0, 0]

    def poll(self):
        pass

    def state(self, port, device, index, id):
        if int(device) != int(libretro.InputDevice.JOYPAD) or not 0 <= port < 2:
            return 0
        mask = self.pads[port]
        return mask if id == _JOYPAD_MASK else (mask >> id) & 1


class _NullAudioDriver(ArrayAudioDriver):
    """Discards audio so long runs don't grow memory."""

    def sample(self, left, right):
        pass

    def sample_batch(self, frames):
        return len(frames) // 2


def load_symbols(files=("symbols.us.txt", "symbols.us.main.txt", "symbols.us.dra.txt")):
    """name -> address from the decomp's linker symbol lists (globals that are always resident)."""
    syms = {}
    for name in files:
        for line in (REPO / "config" / name).read_text().splitlines():
            m = re.match(r"\s*(\w+)\s*=\s*(0x[0-9A-Fa-f]+);", line)
            if m:
                syms[m[1]] = int(m[2], 16)
    return syms


SYMBOLS = load_symbols()

BOOT_SPEEDUP = "2"
GAME_TITLE_STATE, GAME_PLAY_STATE = 1, 2

OPTIONS = {
    "swanstation_Console_Enable8MBRAM": "true",
    "swanstation_BIOS_PathNTSCU": "scph5501.bin",
    "swanstation_GPU_Renderer": "Software",
    "swanstation_CPU_ExecutionMode": "Recompiler",
    "swanstation_CPU_Overclock": os.environ.get("COOP_OVERCLOCK", "200"),
}


if BIOS:
    OPTIONS["swanstation_BIOS_PathNTSCU"] = BIOS.name


logging.getLogger("libretro").setLevel(logging.ERROR)  # format strings without their values: reports filled with them


class Emu:
    def __init__(self, disc, ram_8mb=True, options=None, audio=False, boot_speedup=False):
        """audio: keep the core's sound (take_audio() drains it), for real-time play.
        boot_speedup: read the disc twice as fast until the game is at its title screen or in play,
        then at normal speed (the launcher: about 10 s less black screen at start, Tucker
        2026-10-26). 4x and more break the game's own boot, the retail disc's too."""
        opts = dict(OPTIONS, swanstation_Console_Enable8MBRAM="true" if ram_8mb else "false")
        opts.update(options or {})
        self._boot_speedup = boot_speedup
        self._title_frames = 0  # frames in a row at the title or in play (boot_speedup)
        self.disc, self._status_shift = disc, None
        if boot_speedup:
            opts.update(swanstation_CDROM_ReadSpeedup=BOOT_SPEEDUP, swanstation_CDROM_SeekSpeedup=BOOT_SPEEDUP)
        self._options = DictOptionDriver(variables=opts)
        self._tmp = tempfile.TemporaryDirectory(prefix="coop-emu-")  # fresh, empty memory cards
        self._input = _PadDriver()
        self._audio = ArrayAudioDriver() if audio else _NullAudioDriver()
        self._session = Session(
            str(TOOLS["swanstation_core"]), str(disc),
            input=self._input, audio=self._audio,
            options=self._options,
            log=None,  # libretro.py logs the core's format strings without their values
            path=ExplicitPathDriver(system=str(BIOS.parent if BIOS else TOOLS["bios_dir"]), save=self._tmp.name,
                                    assets=self._tmp.name, playlist=self._tmp.name),
        )
        self.frame = 0
        self._kept = []
        self.pad_extra_addr = None  # CoopLink.padExtra, once the co-op module is known (Mailbox)
        self._extra = 0

    def __enter__(self):
        self._session.__enter__()
        self.ram = self._session.core.get_memory(libretro.RETRO_MEMORY_SYSTEM_RAM)
        self._ram_mask = len(self.ram) - 1  # 2 MB or 16 MB (our build: patches/swanstation.patch), powers of two
        return self

    def __exit__(self, *exc):
        self._session.__exit__(*exc)
        self._tmp.cleanup()

    # --- running
    def step(self, n=1, p1=0, p2=0):
        """Runs n frames holding the given buttons on each port."""
        self._input.pads = [pad(p1), pad(p2)]
        extra = pad_extra(p1)
        if self.pad_extra_addr and (extra or self._extra):
            self.write(self.pad_extra_addr, extra)
        self._extra = extra
        for _ in range(n):
            self._session.run()
            self.frame += 1
        if self._boot_speedup:
            # Booted: the game reads at its own speed from here on. During the BIOS, g_GameState's
            # address holds the BIOS's leftovers: 2 for one frame at frame 113 with 2x reads, which
            # turned the speedup off at once (M12 v1.0). The real title lasts, so it counts after
            # 10 frames in a row.
            booted = self.read("g_GameState") in (GAME_TITLE_STATE, GAME_PLAY_STATE)
            self._title_frames = self._title_frames + n if booted else 0
            if self._title_frames >= 10:
                self._boot_speedup = False
                for key in ("swanstation_CDROM_ReadSpeedup", "swanstation_CDROM_SeekSpeedup"):
                    self._options.set_variable(key.encode(), b"1")

    # --- state
    def save_state(self):
        buf = bytearray(self._session.core.serialize_size())
        self._serialize(buf)
        return struct.pack("<Q", self.frame) + bytes(buf)

    def keep_state(self, tag):
        """A rolling state for F9 (at most KEPT_STATES, in reused buffers, here in this process):
        sending 12.5 MB through a worker's pipe every 5 s was a visible hitch (issue 23)."""
        buf = self._kept.pop(0)[2] if len(self._kept) == KEPT_STATES else bytearray(self._session.core.serialize_size())
        self._serialize(buf)
        self._kept.append((tag, self.frame, buf))

    def kept_states(self):
        """[(tag, a state load_state takes)], oldest first."""
        return [(tag, struct.pack("<Q", frame) + bytes(buf)) for tag, frame, buf in self._kept]

    def load_state(self, blob):
        self.frame = struct.unpack_from("<Q", blob)[0]
        if not self._session.core.unserialize(blob[8:]):
            raise RuntimeError("unserialize failed")

    def _serialize(self, buf):
        # Never inside an assert: the APK's Python runs with -OO, which drops asserts, call and all (#428)
        if not self._session.core.serialize(buf):
            raise RuntimeError("serialize failed")

    def save_state_file(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(self.save_state())

    def load_state_file(self, path):
        self.load_state(Path(path).read_bytes())

    # --- memory
    def addr(self, where):
        return SYMBOLS[where] if isinstance(where, str) else where

    def read_bytes(self, where, size, offset=0):
        a = (self.addr(where) + offset) & self._ram_mask
        return bytes(self.ram[a:a + size])

    def read(self, where, fmt="<I", offset=0):
        """Reads a struct-format value (default u32) at a symbol or address, plus offset."""
        return struct.unpack(fmt, self.read_bytes(where, struct.calcsize(fmt), offset))[0]

    def write(self, where, value, fmt="<I", offset=0):
        """Pokes RAM. Harness-only shortcuts (e.g. skipping the prologue); never used in lockstep tests."""
        a = (self.addr(where) + offset) & self._ram_mask
        self.ram[a:a + struct.calcsize(fmt)] = struct.pack(fmt, value)

    def write_bytes(self, where, data, offset=0):
        a = (self.addr(where) + offset) & self._ram_mask
        self.ram[a:a + len(data)] = data

    def entity(self, slot):
        """Address of g_Entities[slot] (Entity is 0xBC bytes; slot 0 is the player)."""
        return SYMBOLS["g_Entities"] + slot * ENTITY_SIZE

    def snapshot(self):
        """The game state tests usually assert on, as plain ints."""
        player = self.entity(0)
        scroll_x, scroll_y = self.read("g_Tilemap", "<h", 0xA), self.read("g_Tilemap", "<h", 0xE)
        x, y = self.read(player, "<h", 2), self.read(player, "<h", 6)  # integer half of 16.16 posX/posY
        return {
            "frame": self.frame,
            "game_state": self.read("g_GameState"),
            "stage": self.read("g_StageId"),
            "room": (self.read("g_Tilemap", "<i", 0x2C), self.read("g_Tilemap", "<i", 0x30)),  # left, top
            "x": x, "y": y, "world_x": scroll_x + x, "world_y": scroll_y + y,
            "hp": self.read(SYMBOLS["g_Status"] + 0x23C + self.status_shift(), "<i"),
        }

    def status_shift(self):
        """How much later g_Status's fields from saveName on are in this game: 0x14 on SOTN Ultimate
        (design/ultimate-coop.md), else 0. The module says which game it's in (CoopLink.build),
        once it's resident; until then, 0."""
        if self._status_shift is None:
            try:
                from module import COOP_MAGIC, symbols
                link = symbols(self.disc)["g_CoopLink"]
                if self.read(link, "<I") != COOP_MAGIC:
                    return 0
                self._status_shift = 0x14 if self.read(link + 0x225C6, "<H") & 1 else 0  # BUILD_ULTIMATE
            except (KeyError, OSError, ValueError):
                return 0
        return self._status_shift

    def status_size(self):
        """sizeof(PlayerStatus): Ultimate's is the shift and 4 bytes of padding longer."""
        return 0x334 + (self.status_shift() + 4 if self.status_shift() else 0)

    # --- VRAM: 1024 x 1024 16-bit pixels, both banks (our SwanStation build, M13)
    def vram_rect(self, x, y, w, h):
        """Pixels of a VRAM rectangle (y 512 and up: the second bank), row by row, as u16s."""
        mem = self._session.core.get_memory(libretro.RETRO_MEMORY_VIDEO_RAM)
        raw = bytes(mem)
        return [struct.unpack_from(f"<{w}H", raw, ((y + r) * 1024 + x) * 2) for r in range(h)]

    def write_vram(self, x, y, rows):
        """Writes rows of u16 pixels at (x, y), as vram_rect reads them (the GPU draws from it next)."""
        mem = self._session.core.get_memory(libretro.RETRO_MEMORY_VIDEO_RAM)
        for r, row in enumerate(rows):
            o = ((y + r) * 1024 + x) * 2
            mem[o:o + 2 * len(row)] = struct.pack(f"<{len(row)}H", *row)

    # --- memory card 1 (libretro save RAM: 128KB, the raw card image)
    def card(self):
        return bytes(self._session.core.get_memory(libretro.RETRO_MEMORY_SAVE_RAM))

    def load_card(self, image):
        mem = self._session.core.get_memory(libretro.RETRO_MEMORY_SAVE_RAM)
        assert len(image) == len(mem), f"card image is {len(image)} bytes, expected {len(mem)}"
        mem[:] = image

    def ram_hash(self):
        import hashlib
        return hashlib.sha1(bytes(self.ram)).hexdigest()

    def take_audio(self):
        """Sound since the last call: interleaved stereo int16 bytes (empty without audio=True)."""
        buf = getattr(self._audio, "_buffer", None)
        if not buf:
            return b""
        data = buf.tobytes()
        del buf[:]
        return data

    # --- video
    def raw_frame(self):
        """(width, height, pixel format, pitch, bytes) of the current frame, straight from the
        video driver's buffer, or None. libretro.py's screenshot() converts pixel by pixel in
        Python (about 18 ms a frame): far too slow for real-time play. Pixel format is the
        libretro one: 0 = 0RGB1555, 1 = XRGB8888, 2 = RGB565 (SwanStation's)."""
        drv = getattr(self._session.video, "_current", None)
        frame, dims = getattr(drv, "_frame", None), getattr(drv, "_frame_dims", None)
        if not frame or not dims or not dims.width:
            return None
        n = dims.pitch * dims.height
        return dims.width, dims.height, int(drv.pixel_format), dims.pitch, memoryview(frame)[:n].tobytes()

    def screenshot(self, path=None):
        """Current frame as a PIL image (saved to path if given)."""
        from PIL import Image
        shot = self._session.video.screenshot()
        if shot is None or not shot.width or not shot.height:  # e.g. mid mode-switch
            return None
        mode = "RGBA" if len(shot.data) == shot.width * shot.height * 4 else "RGB"
        img = Image.frombytes(mode, (shot.width, shot.height), bytes(shot.data)).convert("RGB")
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            img.save(path)
        return img
