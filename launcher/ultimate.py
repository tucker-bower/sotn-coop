"""SOTN Ultimate as a mod preset (design/ultimate-coop.md, D238).

The player's PS1, Saturn and PSP discs make the Ultimate disc with Ultimate's own builder.html,
run without a browser (ultimate_builder.mjs), and our patch then makes it the co-op Ultimate disc.
What it needs is downloaded the first time, each file pinned by SHA-256: Ultimate's builder.html
from its GitHub release (patcher/mods/ultimate.json), and Node: on a PC the randomizer's
(randomizer_tool.py), on Android nodejs-mobile (ultimate.json), loaded into the launcher's process.

    PIN                                   the Ultimate release we support
    patch_path(), patch_crc()             our patch for it, and the co-op Ultimate disc's CRC
    missing(saturn, psp) -> [str]         what's missing before it can be made, in words
    tools_ready() -> bool                 the downloads are here
    get_tools(progress)                   downloads them (progress(done, of, what))
    make(ps1, saturn, psp, out_dir, patch, progress) -> .cue   the co-op Ultimate disc
"""

import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

import paths

HERE = Path(__file__).resolve().parent
PIN = json.loads((HERE.parent / "patcher" / "mods" / "ultimate.json").read_text())
NAME = f"SOTN Ultimate v{PIN['version']}"
MEMORY_GB = 4  # the builder peaks at 2.4-2.8 GB (design/ultimate-coop.md)
SPACE_GB = 2   # the Ultimate disc and the co-op one (715 MB each, 1.43 GB at the most) and the downloads (80 MB)


class UltimateError(Exception):
    """Something the player should be told, in plain words."""


def patch_path():
    """Our patch from the Ultimate disc to co-op Ultimate (scripts/build_ultimate.py, shipped in patcher/)."""
    name = f"sotn-coop-ultimate-{PIN['version']}.bps"
    shipped, built = HERE.parent / "patcher" / name, HERE.parent / ".env" / "ultimate" / "out" / name  # (a checkout)
    return Path(os.environ.get("COOP_ULTIMATE_PATCH") or (shipped if shipped.exists() or not built.exists() else built))


def character_patches():
    """The characters' patches built for co-op Ultimate's game (its g_Status layout): Co-op, Ultimate
    and Saturn Maria (scripts/build_ultimate.py), shipped in patcher/ beside the disc's patch."""
    name = f"ultimate-{PIN['version']}-maria"
    shipped, built = HERE.parent / "patcher" / name, HERE.parent / ".env" / "ultimate" / "out" / "maria"  # (a checkout)
    return shipped if shipped.exists() or not built.exists() else built


def patch_crc():
    """The co-op Ultimate disc's CRC-32, from the patch's manifest beside it (None: no patch)."""
    try:
        return int(json.loads(patch_path().with_suffix(".json").read_text())["target_crc32"], 16)
    except (OSError, ValueError, KeyError):
        return None


def android():
    return "ANDROID_ARGUMENT" in os.environ or hasattr(sys, "getandroidapilevel")


def folder():
    d = paths.data_dir() / "ultimate"
    d.mkdir(parents=True, exist_ok=True)
    return d


def builder_path():
    return folder() / f"builder-v{PIN['version']}.html"


def node_path():
    """Node on a PC: the randomizer's (randomizer_tool: ours on Windows, the installed one elsewhere)."""
    if android():
        return None
    import randomizer_tool
    return randomizer_tool._node()


def abi():
    if not android():
        return None
    from jnius import autoclass
    return autoclass("android.os.Build").SUPPORTED_ABIS[0]


def libnode_path():
    return folder() / f"nodejs-mobile-{PIN['node']['version']}" / "libnode.so"


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _ok(path, sha256):
    """A downloaded file is as pinned: checked once, then remembered by a stamp beside it."""
    path = Path(path)
    stamp = path.with_name(path.name + ".ok")
    if not path.exists():
        return False
    return stamp.exists() and stamp.read_text() == f"{sha256} {path.stat().st_size}"


def _stamp(path, sha256):
    Path(path).with_name(Path(path).name + ".ok").write_text(f"{sha256} {Path(path).stat().st_size}")


def tools_ready():
    if not _ok(builder_path(), PIN["builder"]["sha256"]):
        return False
    if android():
        return _ok(libnode_path(), "from " + PIN["node"]["sha256"])
    return bool(node_path())


def _download(url, sha256, size_hint, progress, what, opener=None):
    mirror = os.environ.get("COOP_ULTIMATE_MIRROR")  # tests: a local server with the same file names
    if mirror:
        url = mirror.rstrip("/") + "/" + url.rsplit("/", 1)[1]
    req = urllib.request.Request(url, headers={"User-Agent": "sotn-coop"})
    data = bytearray()
    try:
        if opener:
            r = opener(req, timeout=30)
        else:  # the system's roots and certifi's: Android's Python has no CA store of its own (issue 351)
            from link.tls import context
            r = urllib.request.urlopen(req, timeout=30, context=context())
        with r:
            total = int(r.headers.get("Content-Length") or size_hint or 0)
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                data += chunk
                if progress:
                    progress(len(data), total, what)
    except Exception as e:  # noqa: BLE001
        raise UltimateError(f"Couldn't download {what} ({e}). Check your internet and try again.") from e
    if hashlib.sha256(bytes(data)).hexdigest() != sha256:
        raise UltimateError(f"The download of {what} wasn't the file we tested (its checksum differs), so it "
                            "isn't used. Try again later.")
    return bytes(data)


def get_tools(progress=None, opener=None):
    """Downloads what making the disc needs, the first time. Raises UltimateError, in words."""
    b = PIN["builder"]
    if not _ok(builder_path(), b["sha256"]):
        data = _download(b["url"], b["sha256"], b["size"], progress, f"Ultimate's builder (v{PIN['version']})", opener)
        part = builder_path().with_suffix(".part")
        part.write_bytes(data)
        part.replace(builder_path())
        _stamp(builder_path(), b["sha256"])
    if android():
        n = PIN["node"]
        lib = libnode_path()
        if not _ok(lib, "from " + n["sha256"]):
            data = _download(n["url"], n["sha256"], 57_000_000, progress, "nodejs-mobile", opener)
            member = n["member"].format(abi=abi())
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                try:
                    so = z.read(member)
                except KeyError as e:
                    raise UltimateError(f"nodejs-mobile has no build for this phone ({abi()}).") from e
            lib.parent.mkdir(parents=True, exist_ok=True)
            part = lib.with_suffix(".part")
            part.write_bytes(so)
            part.replace(lib)
            os.chmod(lib, 0o444)  # Android 14 loads only read-only code files
            _stamp(lib, "from " + n["sha256"])
        return
    import randomizer_tool
    try:
        randomizer_tool.get_node((lambda d, o: progress(d, o, "Node.js")) if progress else None, opener)
    except OSError as e:
        raise UltimateError(f"Couldn't get Node.js, which runs Ultimate's builder ({e}).") from e


def missing(saturn, psp):
    """What the player must add first, in words (empty: it can be made)."""
    need = []
    if not psp or not Path(psp).exists():
        need.append("your Castlevania: The Dracula X Chronicles disc (PSP, USA)")
    if not saturn or not Path(saturn).exists():
        need.append("your Akumajou Dracula X: Gekka no Yasoukyoku disc (Sega Saturn, Japan)")
    return need


def _track1(path):
    sys.path.insert(0, str(HERE.parent / "patcher"))
    import patcher
    return patcher.find_track1(path)[0]


def _md5(path, progress=None):
    h, size, done = hashlib.md5(), Path(path).stat().st_size, 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, size, "Checking SOTN Ultimate")
    return h.hexdigest()


_started = threading.Event()  # nodejs-mobile starts once per process


def _run_builder(args, log, progress):
    """Runs ultimate_builder.mjs; returns its last line (a dict)."""
    mjs = HERE / "ultimate_builder.mjs"
    if log.exists():
        log.unlink()
    env = {"ULT_PROGRESS": str(log)}
    if android():
        if _started.is_set():
            raise UltimateError("Close the launcher and open it again to make SOTN Ultimate once more.")
        _started.set()
        import ctypes
        cxx = HERE.parent / "bin" / abi() / "libc++_shared.so"  # the NDK's, beside the core (android/build.sh)
        ctypes.CDLL(str(cxx), mode=ctypes.RTLD_GLOBAL)
        node = ctypes.CDLL(str(libnode_path()))
        start = node._ZN4node5StartEiPPc  # int node::Start(int argc, char** argv)
        start.restype, start.argtypes = ctypes.c_int, [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]
        argv = [b"node", b"--max-old-space-size=3072", str(mjs).encode()] + [str(a).encode() for a in args]
        # Node wants its arguments in one block of memory
        block = ctypes.create_string_buffer(b"\0".join(argv) + b"\0")
        ptrs, at = (ctypes.c_char_p * (len(argv) + 1))(), 0
        for i, a in enumerate(argv):
            ptrs[i] = ctypes.cast(ctypes.addressof(block) + at, ctypes.c_char_p)
            at += len(a) + 1
        os.environ.update(env)
        result = {}
        t = threading.Thread(target=lambda: result.setdefault("code", start(len(argv), ptrs)), daemon=True)
        t.start()
        while t.is_alive():
            _report(log, progress)
            t.join(0.5)
    else:
        node = node_path()
        p = subprocess.Popen([str(node), "--max-old-space-size=4096", str(mjs), *map(str, args)],
                             env={**os.environ, **env}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        while p.poll() is None:
            _report(log, progress)
            time.sleep(0.5)
        err = p.stderr.read().decode(errors="replace")[-1500:]
        if p.returncode and not log.exists():
            raise UltimateError(f"SOTN Ultimate's builder stopped ({err.strip() or p.returncode}).")
    return _report(log, progress)


def _report(log, progress):
    try:
        lines = log.read_text().strip().splitlines()
    except OSError:
        return {}
    last = json.loads(lines[-1]) if lines else {}
    if progress and "step" in last:
        progress(last.get("done", 0), last.get("of", 0), last["step"])
    return last


def make(ps1, saturn, psp, out_dir, patch, progress=None):
    """The co-op Ultimate disc in out_dir, from the player's three discs; returns its .cue.
    Raises UltimateError (or patcher.DiscError), in words."""
    sys.path.insert(0, str(HERE.parent / "patcher"))
    import patcher
    need = missing(saturn, psp)
    if need:
        raise UltimateError("SOTN Ultimate is made from " + " and ".join(need) + ". Add them under Options › Game files.")
    if not tools_ready():
        get_tools(progress)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    free = paths.free_space(out_dir)
    if free is not None and free < SPACE_GB * 1e9:
        raise UltimateError(f"Making SOTN Ultimate needs {SPACE_GB} GB free, and there's {free / 1e9:.1f} GB.")
    base = out_dir / f"sotn_ultimate_v{PIN['version']}.bin"
    disc = PIN["disc"]
    if not (base.exists() and base.stat().st_size == disc["size"]):
        result = _run_builder([builder_path(), _track1(ps1), _track1(saturn), psp, base], out_dir / "builder.log", progress)
        if not result.get("ok"):
            base.unlink(missing_ok=True)
            raise UltimateError(_plain(result.get("error") or "SOTN Ultimate's builder stopped."))
    if _md5(base, progress) != disc["md5"]:
        base.unlink(missing_ok=True)
        raise UltimateError("SOTN Ultimate came out wrong (its checksum differs from the release's). Try again.")
    cue_in = base.with_suffix(".cue")
    cue_in.write_text(f'FILE "{base.name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    cue = patcher.apply(cue_in, patch, out_dir, progress=(lambda d, o: progress(d, o, "Adding co-op")) if progress else None)
    base.unlink(missing_ok=True)  # only the co-op disc is kept
    cue_in.unlink(missing_ok=True)
    (out_dir / "builder.log").unlink(missing_ok=True)
    return cue


def _plain(error):
    """Ultimate's builder's errors, for a player."""
    if "not an ISO 9660" in error or "SLUS" in error or "T-9527G" in error or "ULUS" in error:
        return ("One of your discs isn't the one SOTN Ultimate is made from: it needs the USA PlayStation disc, "
                "the Japanese Saturn disc (T-9527G) and the USA PSP disc (ULUS-10277), as unmodified rips. " + error)
    if "memory" in error.lower() or "allocation" in error.lower():
        return f"There wasn't enough memory to make SOTN Ultimate (it needs about {MEMORY_GB} GB). " + error
    return "SOTN Ultimate's builder stopped: " + error
