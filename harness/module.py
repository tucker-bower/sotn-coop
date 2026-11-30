"""Reads the co-op module's symbols (build/coop/coop.map) and its state block in RAM."""

import os
import re
import struct
from pathlib import Path

from coop_env import REPO, TOOLS

# scripts/build_disc.sh's, or COOP_DISC=<.cue> (e.g. the disc the patcher made: M6 criterion 7)
COOP_DISC = Path(os.environ["COOP_DISC"]) if os.environ.get("COOP_DISC") else TOOLS["out"] / "disc/sotn_coop.us.cue"
COOP_MAGIC = 0x504F4F43  # 'COOP'


def ultimate_disc():
    """Co-op on SOTN Ultimate (scripts/build_ultimate.py: in big_files/ultimate, or .env/ultimate), or
    COOP_ULTIMATE_DISC=<.cue>."""
    if os.environ.get("COOP_ULTIMATE_DISC"):
        return Path(os.environ["COOP_ULTIMATE_DISC"])
    import json
    ours = Path(__file__).resolve().parent.parent  # (coop_env's REPO is the decomp)
    version = json.loads((ours / "patcher/mods/ultimate.json").read_text())["version"]
    name = f"sotn_coop_ultimate_v{version}.cue"
    try:
        import tomllib
        big = tomllib.loads((ours / "env.toml").read_text()).get("paths", {}).get("big_files", "")
    except (OSError, ValueError, ImportError):
        big = ""
    for folder in ([Path(big) / "ultimate"] if big else []) + [TOOLS["out"].parent / "ultimate"]:
        if (folder / name).exists():
            return folder / name
    return TOOLS["out"].parent / "ultimate" / name


def symbols(disc=None):
    """The module's symbols for that disc (default COOP_DISC): build_disc.sh keeps the map next
    to each disc it builds, so a newer build elsewhere can't shift them. Else the build's map."""
    own = Path(str(disc or COOP_DISC)).with_suffix(".coop.map")
    text = (own if own.exists() else REPO / "build/coop/coop.map").read_text()
    return {m[2]: int(m[1], 16) for m in re.finditer(r"^\s+(0x[0-9a-f]{8})\s+(\w+)$", text, re.M)}


def stage_symbol(overlay, name):
    """A symbol's address in a stage or boss overlay of the us build (e.g. "stno3")."""
    text = (REPO / f"build/us/{overlay}.map").read_text()
    m = re.search(rf"^\s+(0x[0-9a-f]{{8}})\s+{name}$", text, re.M)
    return int(m[1], 16)


def coop_state(emu):
    """The g_CoopLink header (module/link.h): (magic, version, heartbeat)."""
    return struct.unpack("<III", emu.read_bytes(symbols()["g_CoopLink"], 12))


def maria_blob(disc=None):
    """Maria's CharBlob for tests (launcher/characters.py), built once from the dev DXC disc
    (disks/sotn.pspus.iso) and characters/maria-dx/make_patches.py's patches; None if they aren't there.
    On the co-op Ultimate disc, the Marias built for its game (scripts/build_ultimate.py's), and its
    own Richter in the Saturn's coat."""
    if disc is not None and Path(str(disc)).resolve() == ultimate_disc().resolve():
        return ultimate_blobs(Path(str(disc)))
    out = TOOLS["out"] / "maria"
    blob = out / "maria.blob"
    iso = REPO / "disks/sotn.pspus.iso"
    if not blob.exists() or (out / "maria.bps").stat().st_mtime > blob.stat().st_mtime:
        if not (out / "maria.bps").exists() or not iso.exists():
            return None
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "launcher"))
        import characters
        characters.maria_blob(iso, out, blob)
    return characters_blobs(blob.read_bytes())


def ultimate_blobs(disc):
    """What the launcher gives a game on the co-op Ultimate disc (app.blob, D238): Co-op and Ultimate
    Maria from its own patches, Saturn Maria from hers and the dev Saturn disc (when it's there,
    LOCAL.md), and Ultimate Richter from its RIC2.BIN. None without its patches."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "launcher"))
    import characters
    out = TOOLS["out"].parent / "ultimate" / "out" / "maria"  # the patches (shipped: never a blob there)
    made = TOOLS["out"] / "ultimate-characters"
    made.mkdir(parents=True, exist_ok=True)
    blob, iso, ric = made / "maria.blob", REPO / "disks/sotn.pspus.iso", made / "ultimate-richter.blob"
    if not (out / "maria.bps").exists() or not iso.exists():
        return None
    if not blob.exists() or (out / "maria.bps").stat().st_mtime > blob.stat().st_mtime:
        characters.maria_blob(iso, out, blob)
    if not ric.exists() or disc.stat().st_mtime > ric.stat().st_mtime:
        characters.ultimate_disc_richter_blob(disc, ric)
    sat, cues = made / "saturn-maria.blob", sorted((REPO / "disks/saturn-disc").glob("*.cue"))
    if cues and (out / "sat-maria.json").exists() and (
            not sat.exists() or max((out / "sat-maria.json").stat().st_mtime, disc.stat().st_mtime) > sat.stat().st_mtime):
        characters.saturn_maria_blob(cues[0], disc, out, sat)
    return characters.blobs(blob.read_bytes(), sat.read_bytes() if sat.exists() else None, ric.read_bytes())


def characters_blobs(maria):
    """Maria's blobs, then Saturn Maria's when the dev Saturn disc is there (LOCAL.md): what the
    launcher gives every game (characters.blobs)."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "launcher"))
    import characters
    out = TOOLS["out"] / "maria"
    sat, cues = out / "saturn-maria.blob", sorted((REPO / "disks/saturn-disc").glob("*.cue"))
    coop = TOOLS["out"] / "disc" / "sotn_coop.us.cue"
    if cues and (out / "sat-maria.json").exists() and coop.exists() and (
            not sat.exists() or (out / "sat-maria.bps").stat().st_mtime > sat.stat().st_mtime):
        characters.saturn_maria_blob(cues[0], coop, out, sat)
    ric = out / "ultimate-richter.blob"
    if cues and (out / "sat-maria.json").exists() and coop.exists() and (
            not ric.exists() or (out / "sat-maria.json").stat().st_mtime > ric.stat().st_mtime):
        characters.ultimate_richter_blob(cues[0], coop, out, ric)
    return characters.blobs(maria, sat.read_bytes() if sat.exists() else None, ric.read_bytes() if ric.exists() else None)
