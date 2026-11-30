#!/usr/bin/env python3
"""Makes Saturn Maria's patch (docs/design/character-mods.md): what turns the player's own discs
into her overlay. Her code ships; her art doesn't. Every array launcher/saturn_maria.py makes
from the Saturn disc is zeroed in her build ("hollow", as SOTN Ultimate's own release does), and
the patch is from the PS1 disc's RIC.BIN (Richter's art she keeps comes from there) to that.

    make_patches.py <out folder>     (after `make -C characters/maria-saturn`)

For SOTN Ultimate (scripts/build_ultimate.py): COOP_DECOMP=<its tree> COOP_DISC=<its co-op .cue>,
after `make ROOT=<its tree> ULTIMATE=1`. Her patch is then from that disc's own RIC.BIN.

Writes sat-maria.bps, sat-maria-partner.bps (her partner build, the same way) and sat-maria.json:
where each array goes in each (offset, size, MD5), and the MD5 of each Saturn file the converter
reads, to check the player's disc. Needs the dev
machine's Saturn disc in disks/saturn (LOCAL.md).
"""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "patcher"))
sys.path.insert(0, str(REPO / "launcher"))
import bps  # noqa: E402
import saturn_maria  # noqa: E402
import saturn_maria_sounds  # noqa: E402
import saturn_richter  # noqa: E402

DEV = REPO / ".env/src/sotn-decomp"
# COOP_DECOMP: her build in another tree, and COOP_DISC: the disc her patch is from (scripts/
# build_ultimate.py: SOTN Ultimate's tree and its co-op disc, whose Richter is its own)
ROOT = Path(os.environ.get("COOP_DECOMP") or DEV)
DISC = os.environ.get("COOP_DISC")
BUILD = ROOT / "build/coop/maria-saturn"
SATURN = DEV / "disks/saturn"
RICHTER_FILES = ("RICHTER.PRG", "RICHTER.CHR", "RICHTER2.PRG", "RICHTER2.CHR", "RIC_W2.CHR")  # Ultimate Richter's (D184)
RIC2_SIZE = 0x17860  # his blob: RIC2.BIN up to its last change from RIC.BIN (module: the rest is retail's)
SLOT = 0x8013C000  # her file's first byte (sat_maria.ld)
PARTNER_SLOT = 0x80200000  # her partner build's (sat_maria_partner.ld; module/coop_api.h PARTNER_SAT_ADDR)
SATURN_FILES = ("MARIA.PRG", "MARIA.CHR", "MAR_W.CHR", "0.BIN", "STAGE_01.CHR",
                "SD/SD_MARI.CRT", "SD/SD_TEI.CRT", "SD/SD_JO10.CRT", "SD/SDE7.PCM")  # her sounds (D183)


def md5(b):
    return hashlib.md5(b).hexdigest()


def symbols(elf):
    """{name: [(address, size)]} from nm."""
    out = {}
    nm = subprocess.run(["mipsel-linux-gnu-nm", "-S", str(elf)], capture_output=True, text=True, check=True)
    for line in nm.stdout.splitlines():
        p = line.split()
        if len(p) == 4:
            out.setdefault(p[3], []).append((int(p[0], 16), int(p[1], 16)))
    return out


def hollow(ovl, elf, arrays, slot=SLOT, optional=()):
    """Her file with every array zeroed, and {name: [offset, size, md5]}. Arrays in `optional` may
    be missing from this build (her HUD's art: player 1's only)."""
    syms, out, where = symbols(elf), bytearray(ovl), {}
    for name, data in sorted(arrays.items()):
        found = syms.get(name)
        if not found and name in optional:
            continue
        if not found or len(found) != 1:
            raise SystemExit(f"{name}: {len(found or [])} symbols of that name in her build")
        addr, size = found[0]
        at = addr - slot
        if size != len(data) or ovl[at:at + size] != data:
            raise SystemExit(f"{name}: the build's bytes aren't the converter's (rebuild her art?)")
        out[at:at + size] = bytes(size)
        where[name] = [at, size, md5(data)]
    return bytes(out), where


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = {n: (SATURN / n).read_bytes() for n in SATURN_FILES}
    ps1 = disc_files() if DISC else lambda p: (ROOT / "disks/us" / p).read_bytes()
    arrays = saturn_maria.arrays(files.__getitem__, ps1, v15=bool(DISC))  # Ultimate's: its v1.5 generator
    # Ultimate's newer build writes her byte-identical animations once, the rest as aliases: not in her build
    alias = ROOT / "build/us/mod/mar/mar_alias.txt"
    aliased = {line.split("=")[0].strip() for line in alias.read_text().splitlines() if "=" in line} if DISC else set()
    ovl, where = hollow((BUILD / "SATMAR.BIN").read_bytes(), BUILD / "satmar.elf", arrays, optional=aliased)
    povl, pwhere = hollow((BUILD / "SATMARP.BIN").read_bytes(), BUILD / "satmarp.elf", arrays, PARTNER_SLOT,
                          optional={"mar_hud_vram"} | aliased)
    if not DISC:  # retail takes v1.5's frame fix (#402): what the launcher writes, where her build has the old
        fixed = saturn_maria.arrays(files.__getitem__, ps1, frames=True)
        for name, (at, size, _) in where.items():
            assert len(fixed[name]) == size, name
            where[name][2] = md5(fixed[name])
    src = ps1("BIN/RIC.BIN")
    stored = []
    for name, target in (("sat-maria.bps", ovl), ("sat-maria-partner.bps", povl)):
        patch = bps.create_moving(src, target, report=stored)
        assert bps.apply(src, patch) == target
        (out / name).write_bytes(patch)
    about = {"source": "BIN/RIC.BIN", "size": len(ovl), "partner_size": len(povl), "stored": sum(n for _, n in stored),
             "saturn_files": {n: md5(b) for n, b in files.items()}, "arrays": where,
             "partner_arrays": {n: w[0] for n, w in pwhere.items()},
             # her sound banks, made the same way on every machine: what the launcher's must be
             # (both with v1.5's sound fixes: her pair voices end, so DRA's channel groups come free; #402)
             "sounds": [md5(b) for b in saturn_maria_sounds.banks(files.__getitem__, ps1, v15=True)]}
    if DISC:
        about["v15"] = True  # the launcher makes her as SOTN Ultimate v1.5 does (launcher/characters.py)
    else:
        about["fixes"] = ["frames", "sounds"]  # just v1.5's frame and sound fixes: her code is df11991's
    if DISC:  # SOTN Ultimate's Richter is its own disc's (launcher/characters.py)
        return write(out, about, where, ovl, povl)
    # Ultimate Richter: no patch (his code is retail's); what the launcher must make, and from what
    rfiles = {n: (SATURN / n).read_bytes() for n in RICHTER_FILES}
    ric2 = saturn_richter.ric2(src, rfiles.__getitem__, (ROOT / "disks/us/BIN/F_GAME2.BIN").read_bytes())
    assert ric2[RIC2_SIZE:] == src[RIC2_SIZE:], "RIC2 changes RIC.BIN past RIC2_SIZE"
    about["richter"] = {"saturn_files": {n: md5(b) for n, b in rfiles.items()}, "size": RIC2_SIZE,
                        "md5": md5(ric2[:RIC2_SIZE])}
    write(out, about, where, ovl, povl)


def disc_files():
    """The disc's own files, as the launcher reads them (launcher/characters.py)."""
    import characters
    disc = characters.RawDisc(characters.track1(DISC))
    cache = {}

    def read(p):
        if p not in cache:
            cache[p] = disc.read(p)
            if not cache[p]:
                raise SystemExit(f"{DISC} has no {p}")
        return cache[p]
    return read


def write(out, about, where, ovl, povl):
    (out / "sat-maria.json").write_text(json.dumps(about, indent=1))
    print(f"sat-maria.bps and -partner.bps: {about['stored']} of {len(ovl) + len(povl)} bytes not from the disc, "
          f"{len(where)} arrays ({sum(w[1] for w in where.values())} bytes) left for the launcher")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else REPO / ".env/out/maria")
