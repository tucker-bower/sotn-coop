"""Builds co-op on SOTN Ultimate, and the patch players apply to their Ultimate disc
(design/ultimate-coop.md, D238).

    python scripts/build_ultimate.py            the co-op Ultimate disc and its patch
    python scripts/build_ultimate.py --record   after resolving a new merge conflict by hand: keep it

What it does, in .env/ultimate (the tree, about 3.5 GB) and the big-files folder (two disc images):
1. Ultimate's source at the pinned release (patcher/mods/ultimate.json), with our hooks:
   patches/sotn-decomp.patch is cherry-picked onto it, and git's rerere replays the recorded
   resolutions of where Ultimate changed the same lines (patches/ultimate/rr-cache). A conflict
   it has no resolution for stops the build: resolve the files it names in the tree, then run
   with --record. patches/ultimate/sotn-ultimate.patch, if there is one, then changes Ultimate's own
   mod code (none yet: our patch's mariapsp-forpsx change applies to Ultimate's copy too).
2. The first time, on Ultimate's source as it is: its setup (research.md, "Building SOTN Ultimate
   from source"), and its own build, which must make the release's exact disc. That disc is the
   patch's source, and its DRA map is what the co-op build is checked against (D33).
3. Ultimate's build with COOP=1, our module and Richters, and the disc mastered as Ultimate
   masters it, with our four files after its last one.
4. If that disc is gone: the Ultimate release disc, made from our own discs by Ultimate's own
   builder.html, run by launcher/ultimate_builder.mjs as the launcher runs it (needs node).
5. The patch from that disc to the co-op one (patcher.py): our code and hooks, no game data.

Needs the env's sotn-decomp (bootstrap.sh): its extracted discs, cc1 and the Saturn's sprite
headers. Writes about 1.5 GB of disc images: scripts/disk_space.py first.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "patcher"))
sys.path.insert(0, str(HERE))
PIN = json.loads((REPO / "patcher/mods/ultimate.json").read_text())
ENV = REPO / ".env"
DECOMP = ENV / "src/sotn-decomp"
TREE = ENV / "ultimate/src"
CACHE = ENV / "ultimate/cache"
RR_CACHE = REPO / "patches/ultimate/rr-cache"
OUR_ULT_PATCH = REPO / "patches/ultimate/sotn-ultimate.patch"
LBA = ENV / "ultimate/lba_us.h"  # Ultimate's include/lba_us.h as its own build wrote it (setup)
DRA_END = 0x801B9870  # DRA's image ends here, as on retail; our boot stub is linked to run right behind it
WHO = ["-c", "user.name=co-op build", "-c", "user.email=coop@localhost"]


def log(msg):
    print(f"== {msg}", flush=True)


def run(*cmd, cwd=TREE, env=None, check=True, quiet=False, **kw):
    full = {**os.environ, **(env or {})}
    out = subprocess.DEVNULL if quiet else None
    return subprocess.run([str(c) for c in cmd], cwd=cwd, env=full, check=check, stdout=out, **kw)


def git(*args, cwd=TREE, **kw):
    return run("git", *args, cwd=cwd, **kw)


def git_out(*args, cwd=TREE):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def big_folder():
    import disk_space
    big = disk_space.big_files()
    folder = (Path(big) if big else ENV) / "ultimate"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def decomp_rev():
    m = re.search(r"^SOTN_DECOMP_REV=(\w+)", (HERE / "bootstrap.sh").read_text(), re.M)
    return m.group(1)


def file_md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url, sha256, dest):
    """A pinned download, kept in the cache; checked by SHA-256 every time it's used."""
    dest = Path(dest)
    if not dest.exists() or hashlib.sha256(dest.read_bytes()).hexdigest() != sha256:
        log(f"download {url}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != sha256:
            sys.exit(f"{url} isn't the file we pinned (SHA-256 differs)")
        dest.write_bytes(data)
    return dest


def builder_page():
    b = PIN["builder"]
    return fetch(b["url"], b["sha256"], CACHE / f"builder-v{PIN['version']}.html")


# --- 1. the source, with our hooks

def source():
    """Ultimate's source at the pinned release, as it is."""
    if not (TREE / ".git").exists():
        log(f"clone {PIN['repo']}")
        TREE.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "-q", "--no-checkout", PIN["repo"], TREE, cwd=TREE.parent)
    if subprocess.run(["git", "cat-file", "-e", PIN["commit"] + "^{commit}"], cwd=TREE).returncode:
        git("fetch", "-q", "origin", "tag", PIN["tag"])
    rev = decomp_rev()
    if subprocess.run(["git", "cat-file", "-e", rev + "^{commit}"], cwd=TREE).returncode:
        git("fetch", "-q", "https://github.com/Xeeynamo/sotn-decomp", rev)
    log(f"Ultimate {PIN['tag']}")
    git("checkout", "-q", "-f", "--detach", PIN["commit"])
    git("clean", "-fdq", "-e", "src/saturn/zero/gen", "--", "src", "include", "tools", "config",
        "mods/sotn-ultimate", "mods/mariapsp-forpsx")
    git("submodule", "update", "-q", "--init", "--recursive")
    done = TREE / ".coop-setup"
    if LBA.exists() and done.exists() and done.read_text().strip() == PIN["commit"]:
        shutil.copy2(LBA, TREE / "include/lba_us.h")  # its new files' sectors (setup)


def hooks():
    """Our hooks merged in (and Ultimate's own code changed, if sotn-ultimate.patch says how)."""
    rev = decomp_rev()
    # Our hooks as a commit on the upstream commit they were made for, so cherry-pick merges only them
    with tempfile.TemporaryDirectory() as tmp:
        idx = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        run("git", "read-tree", rev, env=idx)
        run("git", "apply", "--cached", REPO / "patches/sotn-decomp.patch", env=idx)
        tree = subprocess.run(["git", "write-tree"], cwd=TREE, env={**os.environ, **idx}, check=True,
                              capture_output=True, text=True).stdout.strip()
    hooks = subprocess.run(["git", *WHO, "commit-tree", tree, "-p", rev, "-m", "co-op hooks"], cwd=TREE,
                           check=True, capture_output=True, text=True).stdout.strip()
    rr = Path(git_out("rev-parse", "--git-common-dir")) / "rr-cache"
    rr = rr if rr.is_absolute() else TREE / rr
    shutil.rmtree(rr, ignore_errors=True)
    shutil.copytree(RR_CACHE, rr)
    run("git", "-c", "rerere.enabled=true", *WHO, "cherry-pick", "-n", hooks, check=False,
        stderr=subprocess.DEVNULL, quiet=True)
    left = [f for f in git_out("diff", "--name-only", "--diff-filter=U").splitlines()
            if re.search(r"^(<{7}|>{7}) ", (TREE / f).read_text(errors="replace"), re.M)]
    if left:
        sys.exit("Ultimate changed lines our hooks change, and there's no recorded resolution for:\n  " +
                 "\n  ".join(left) + f"\nResolve them in {TREE} (keep both sides' changes), then run "
                 "scripts/build_ultimate.py --record.")
    log("with patches/sotn-decomp.patch")
    git("reset", "-q")  # the merged files stay; the index forgets the merge
    if OUR_ULT_PATCH.exists():  # hooks into Ultimate's own code, if we need any (none yet)
        git("apply", OUR_ULT_PATCH)
    mod = TREE / "mods/co-op"
    if not mod.is_symlink():
        mod.symlink_to(REPO)


def record():
    """Keeps the resolutions made by hand in the tree (rerere), for the next build."""
    run("git", "-c", "rerere.enabled=true", "rerere")
    rr = Path(git_out("rev-parse", "--git-common-dir")) / "rr-cache"
    rr = rr if rr.is_absolute() else TREE / rr
    shutil.rmtree(RR_CACHE, ignore_errors=True)
    shutil.copytree(rr, RR_CACHE)
    print(f"Kept {len(list(RR_CACHE.iterdir()))} resolutions in {RR_CACHE.relative_to(REPO)}: commit them, "
          "then run scripts/build_ultimate.py again.")


# --- 2. Ultimate's setup, once per release

def setup():
    done = TREE / ".coop-setup"
    if done.exists() and done.read_text().strip() == PIN["commit"]:
        return
    log("Ultimate's setup (once per release: about 30 minutes)")
    if not (TREE / ".venv/bin/python").exists():
        run(sys.executable, "-m", "venv", ".venv")
        run(".venv/bin/pip", "install", "-q", "-r", "tools/requirements-python.txt",
            "-r", "mods/sotn-ultimate/tools/requirements.txt")
    (TREE / "bin").mkdir(exist_ok=True)
    for f in ("cc1-psx-26", "cc1-psx-26.tag"):
        if (DECOMP / "bin" / f).exists() and not (TREE / "bin" / f).exists():
            shutil.copy2(DECOMP / "bin" / f, TREE / "bin" / f)
    run("cargo", "build", "-q", "--release", cwd=TREE / "tools/sotn_str")
    # Ultimate's XA encoder: gen_saturn_music.py compiles it, but an earlier step already runs it
    run("gcc", "-O2", "-Wall", "-o", "bin/satxa", "mods/sotn-ultimate/tools/satxa.c", "-lm", quiet=True)
    disks = TREE / "disks"
    disks.mkdir(exist_ok=True)
    for name, target in (("us", DECOMP / "disks/us"), ("saturn", DECOMP / "disks/saturn"),
                         ("psp", DECOMP / "disks/pspus/PSP_GAME/USRDIR/res/ps")):
        if not target.exists():
            sys.exit(f"{target} is missing: the env's sotn-decomp needs its {name} disc extracted")
        if not (disks / name).exists():
            (disks / name).symlink_to(target.resolve())
    gen = TREE / "src/saturn/zero/gen"
    if not gen.exists():
        shutil.copytree(DECOMP / "src/saturn/zero/gen", gen)
    work = TREE / "build/mod-work/builder"
    page = builder_page().read_text()
    scripts = re.findall(r"<script>([\s\S]*?)</script>", page)
    for sub, name, head in (("audio", "audio_core.js", "var AudioCore"), ("satconv", "saturn_assets.js", "var SaturnAssets")):
        (work / sub).mkdir(parents=True, exist_ok=True)
        (work / sub / name).write_text(next(s for s in scripts if s.lstrip().startswith(head)))
    env = venv_env()
    ptbr = TREE / "mods/sotn-ultimate/include/mod_ptbr_build.h"  # build_disc.sh writes it; extract needs it first
    if not ptbr.exists():
        ptbr.write_text("// Written by mods/sotn-ultimate/tools/build_ptbr.py --header\n")
    run("make", "extract", env=env, quiet=True)
    run("make", "build_assets", env=env, quiet=True)
    # The plain game once, for the stage maps Ultimate's generators read; DRA and a few stages
    # don't link this way, which is fine
    game_h = TREE / "include/game.h"
    text = game_h.read_text()
    lines = text.splitlines(keepends=True)
    at = next(i for i, l in enumerate(lines) if "MOD_ULTIMATE" in l and l.startswith("#"))
    game_h.write_text("".join(lines[:at] + ["#define NO_MOD_ULTIMATE\n"] + lines[at:]))
    try:
        run("./sotn.sh", "build", "us", env=env, check=False, quiet=True, stderr=subprocess.DEVNULL)
        run("ninja", "-k", "0", env=env, check=False, quiet=True, stderr=subprocess.DEVNULL)
    finally:
        game_h.write_text(text)
    # Its objects are the plain game's: NO_MOD_ULTIMATE was in game.h, not on the command line, so
    # ninja wouldn't remake them for Ultimate's build. Only the stage maps were wanted
    for o in (TREE / "build/us").rglob("*.c.o"):
        o.unlink()
    log("Ultimate's own build: the release disc, and its DRA map")
    plain = big_folder() / f"sotn_ultimate_v{PIN['version']}.bin"
    for attempt in range(3):
        # On a fresh tree, Ultimate's charmenu step reads sectors and DRA symbols only make disk has
        # written yet: it fails twice, with Ultimate's own steps by hand between (2026-11-29)
        if ultimate_build(coop=False, out=plain, check=attempt == 2):
            break
        env = {**env, "SOTN_MOD_NO_DIRT": "1"}
        run(env["VIRTUAL_PYTHON"], "build_selric2.py", cwd=TREE / "mods/sotn-ultimate/tools", env=env,
            check=False, quiet=True, stderr=subprocess.DEVNULL)
        run("make", "disk", env=env, check=False, quiet=True, stderr=subprocess.DEVNULL)
    if file_md5(plain) != PIN["disc"]["md5"]:
        sys.exit("Ultimate's own build here doesn't make the release's disc (its MD5 differs)")
    plain.with_suffix(".cue").write_text(f'FILE "{plain.name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    shutil.copy2(TREE / "build/us/dra.map", TREE.parent / "ultimate-dra.map")
    # Ultimate's repo keeps lba_us.h without its new files' sectors (OFF_BIN_RIC2, ...): its make
    # disk writes them, and DRA's code for them compiles only then. Kept for every checkout (source)
    shutil.copy2(TREE / "include/lba_us.h", LBA)
    git("checkout", "-q", "--", "config")
    done.write_text(PIN["commit"] + "\n")


def venv_env():
    v = TREE / ".venv"
    return {"VIRTUAL_ENV": str(v), "VIRTUAL_PYTHON": str(v / "bin/python"),
            "PATH": f"{v / 'bin'}:{os.environ['PATH']}", "NODE": shutil.which("node") or "node", "VERSION": "us"}


def ultimate_build(coop, out, check=True):
    env = {**venv_env(), "SOTN_MOD_NO_DIRT": "1", "MOD_OUT": str(out)}
    if coop:
        env["COOP"] = "1"
    for o in (TREE / "build/us/src/dra").glob("*.o"):
        o.unlink()  # DRA's objects depend on coop_api.h through a link, which ninja doesn't always see change
    r = run("bash", "mods/sotn-ultimate/tools/build_disc.sh", env=env, check=False, capture_output=True, text=True)
    log_file = TREE.parent / f"build_disc{'-coop' if coop else ''}.log"
    if log_file.exists():
        log_file.replace(log_file.with_suffix(".log.1"))  # the attempt before, kept
    log_file.write_text(r.stdout + r.stderr)
    if r.returncode and check:
        sys.exit(f"Ultimate's build_disc.sh failed:\n{(r.stdout + r.stderr)[-3000:]}")
    return r.returncode == 0


# --- 3. co-op Ultimate

def coop_build(out):
    log("Ultimate's build, with COOP=1")
    ultimate_build(coop=True, out=out.with_suffix(".base.bin"))
    out.with_suffix(".base.bin").unlink(missing_ok=True)
    dra_map = TREE / "build/us/dra.map"
    end = next(l.split()[0] for l in dra_map.read_text().splitlines() if l.split()[1:2] == ["dra_data_VRAM_END"])
    if int(end, 16) != DRA_END:
        sys.exit(f"Ultimate's DRA with our hooks ends at {end}, not {DRA_END:#x}: a hook changed DRA's size")
    run(sys.executable, HERE / "check_dra_symbols.py", TREE.parent / "ultimate-dra.map", dra_map)
    log("the module and our Richters")
    run("make", "-s", "-C", "mods/co-op/module", f"ROOT={TREE}", env=venv_env())
    run("make", "-s", "-C", "mods/co-op/characters/richter-ps1", f"ROOT={TREE}", env=venv_env(), quiet=True)
    same_symbols(TREE / "build/coop/coop.map", DECOMP / "build/coop/coop.map")
    run(sys.executable, HERE / "check_fixed_addresses.py", DECOMP / "build/us/dra.map", TREE.parent / "ultimate-dra.map")
    us = TREE / "build/us"
    boot = (TREE / "build/coop/boot.bin").read_bytes()
    for f, src in (("COOP.BIN", "build/coop/COOP.BIN"), ("COOPRIC.BIN", "build/coop/ric/COOPRIC.BIN"),
                   ("COOPRICP.BIN", "build/coop/ric/COOPRICP.BIN")):
        shutil.copy2(TREE / src, us / f)
    (us / "COOPPAD.").write_bytes(bytes(150 * 2336))  # 150 raw XA sectors, as on retail
    lst = TREE / "config/disk.us.lba"
    text = lst.read_text()
    ours = ("COOPPAD.;1,X,20261018-000000-36\nCOOP.BIN;1,N,20261018-000000-36\n"
            "COOPRIC.BIN;1,N,20261021-000000-36\nCOOPRICP.BIN;1,N,20261028-000000-36\n")
    if not re.search(r"^SD/CD1\.DA;1,A,", text, re.M):
        sys.exit("Ultimate's disk.us.lba has no SD/CD1.DA line to put our files before")
    lst.write_text(re.sub(r"^(SD/CD1\.DA;1,A,)", ours.replace("\\", "\\\\") + r"\1", text, count=1, flags=re.M))
    lba = (TREE / "include/lba_us.h").read_bytes()
    env = {**venv_env(), "SOTN_MOD_NO_DIRT": "1", "COOP": "1"}

    def stub():  # DRA.BIN as linked, cut to DRA_END, with our boot stub behind it
        dra = us / "DRA.BIN"
        with open(dra, "r+b") as f:
            f.truncate(DRA_END - 0x800A0000)
            f.seek(0, 2)
            f.write(boot)
    try:
        log("master the disc, as Ultimate does")
        stub()
        run("make", "disk", env=env, quiet=True)
        tools = TREE / "mods/sotn-ultimate/tools"
        py = env["VIRTUAL_PYTHON"]
        run(py, tools / "psp_script.py", "--apply", env=env, quiet=True)
        run(py, tools / "prologue_scroll.py", "--apply", env=env, quiet=True)
        run(py, "build_selric2.py", cwd=tools, env=env, quiet=True)
        stub()  # make disk relinked DRA, which dropped the boot stub
        run("./sotn.sh", "disk", env=env, quiet=True)
        for check in (["psp_script.py", "--check"], ["prologue_scroll.py", "--check"],
                      ["fix_sector_headers.py", "build/sotn.us.bin"], ["check_cd_lba.py", "build/sotn.us.bin"]):
            run(py, tools / check[0], *check[1:], env=env, quiet=True)
    finally:
        git("checkout", "-q", "--", "config/disk.us.lba")
    if (TREE / "include/lba_us.h").read_bytes() != lba:
        sys.exit("Mastering moved an Ultimate file (include/lba_us.h changed)")
    shutil.move(TREE / "build/sotn.us.bin", out)
    out.with_suffix(".cue").write_text(f'FILE "{out.name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    shutil.copy2(TREE / "build/coop/coop.map", out.with_suffix(".coop.map"))  # the harness reads the module's symbols


# --- the characters built for this game (launcher/ultimate.py character_patches())

def characters(out, coop):
    """Co-op Maria, Ultimate Maria and Saturn Maria, built against this tree's headers: Ultimate's
    g_Status is laid out its own way, so retail's builds read the wrong HP and hearts here. The first
    two's patches are from the player's DXC maria.bin, as retail's are; Saturn Maria's from `coop`'s
    RIC.BIN. (Co-op Richter is on the disc: coop_build. Ultimate Richter is its own RIC2.BIN, which
    the launcher reads from the disc.)"""
    pspus = TREE / "disks/pspus"  # where their Makefiles find the DXC disc's files (Ultimate's own is disks/psp)
    if not pspus.exists():
        pspus.symlink_to((DECOMP / "disks/pspus").resolve())
    for name in ("maria-dx", "maria-ultimate"):
        run("make", "-s", "-C", f"mods/co-op/characters/{name}", f"ROOT={TREE}", env=venv_env(), quiet=True)
    out.mkdir(parents=True, exist_ok=True)
    run(sys.executable, REPO / "characters/maria-dx/make_patches.py", out, cwd=REPO, env={**os.environ, "COOP_DECOMP": str(TREE)})
    # Saturn Maria: this tree's own (its src/ric, headers and art: ULTIMATE=1), her patch from the
    # co-op disc's RIC.BIN, which is Ultimate's. Needs the dev Saturn disc (LOCAL.md), as retail's does.
    if not (DECOMP / "disks/saturn").is_dir():
        log("no dev Saturn disc (disks/saturn): Saturn Maria isn't built for this game")
        return
    run("make", "-s", "-C", REPO / "characters/maria-saturn", f"ROOT={TREE}", "ULTIMATE=1", env=venv_env(), quiet=True)
    run(sys.executable, REPO / "characters/maria-saturn/make_patches.py", out, cwd=REPO,
        env={**os.environ, "COOP_DECOMP": str(TREE), "COOP_DISC": str(coop.with_suffix(".cue"))})


# The module's per-stage tables hold both builds' facts, read from both trees: Ultimate rebuilt
# most stages (their addresses), and has its own stages, finds and flag-gated entities.
TABLES = {"gen_overlay_table.py": ("module/overlay_table.c",),
          "gen_flag_gated.py": ("module/flag_gated.c", "docs/flag-gated-entities.md"),
          "gen_collectibles.py": ("module/collectibles.c", "patcher/collectibles.json")}


def tables():
    """Regenerates them from this Ultimate tree: a new Ultimate version can move what they say. If
    they changed, the retail disc is built from the old ones, so it stops: rebuild retail, commit."""
    files = [f for out in TABLES.values() for f in out]
    before = {f: (REPO / f).read_bytes() for f in files}
    for gen in TABLES:
        run(sys.executable, HERE / gen, cwd=REPO, quiet=True)
    changed = [f for f in files if (REPO / f).read_bytes() != before[f]]
    if changed:
        sys.exit("The module's tables changed for this Ultimate (" + ", ".join(changed) + "): rebuild retail "
                 "(scripts/rebuild_fixtures.sh), run this again, and commit them.")


# The module symbols the shipped launcher reads from the one coop.map it ships (retail's): on
# co-op Ultimate they must be where they are on retail
LAUNCHER_SYMBOLS = ("g_CoopLink", "g_CoopBodyOff", "g_CoopRichterState", "g_Collectibles")


def same_symbols(ours, retail):
    def read(path):
        return {m[2]: m[1] for m in re.finditer(r"^\s+(0x[0-9a-f]{8})\s+(\w+)$", Path(path).read_text(), re.M)}
    if not Path(retail).exists():
        sys.exit(f"{retail} is missing: build the retail co-op disc first (scripts/build_disc.sh)")
    a, b = read(ours), read(retail)
    off = [f"{s}: {a.get(s)} here, {b.get(s)} on retail" for s in LAUNCHER_SYMBOLS if a.get(s) != b.get(s)]
    if off:
        sys.exit("The module's symbols the launcher reads aren't where retail's are (it ships one coop.map):\n  " +
                 "\n  ".join(off) + "\nBuild both from the same module source.")


# --- 4. the Ultimate disc players have

def ultimate_disc(folder):
    disc = PIN["disc"]
    out = folder / f"sotn_ultimate_v{PIN['version']}.bin"
    if out.exists() and out.stat().st_size == disc["size"] and file_md5(out) == disc["md5"]:
        return out
    node = shutil.which("node")
    if not node:
        sys.exit("node is needed to run Ultimate's builder (Node 22)")
    disks = DECOMP / "disks"
    ps1 = disks / "Castlevania - Symphony of the Night (USA) (Track 1).bin"
    saturn = next((disks / "saturn-disc").glob("*Track 1*.bin"), None)
    psp = disks / "sotn.pspus.iso"
    for d, what in ((ps1, "the PS1 disc's track 1"), (saturn, "the Saturn disc's track 1 (disks/saturn-disc)"),
                    (psp, "the PSP disc (disks/sotn.pspus.iso)")):
        if not d or not Path(d).exists():
            sys.exit(f"{what} is missing from {disks}")
    log("the Ultimate disc, by Ultimate's own builder (about 8 minutes)")
    r = subprocess.run([node, "--max-old-space-size=4096", REPO / "launcher/ultimate_builder.mjs", builder_page(),
                        ps1, saturn, psp, out], capture_output=True, text=True)
    last = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {"error": r.stderr[-2000:]}
    if r.returncode or not last.get("ok"):
        sys.exit(f"Ultimate's builder failed: {last.get('error')}")
    if file_md5(out) != disc["md5"]:
        sys.exit("Ultimate's builder made a disc with another MD5")
    (folder / out.with_suffix(".cue").name).write_text(
        f'FILE "{out.name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--record", action="store_true", help="keep the conflict resolutions made by hand in the tree")
    ap.add_argument("--version", default="dev", help="our version, written into the patch")
    ap.add_argument("--characters", action="store_true", help="only the characters' patches, after a build")
    args = ap.parse_args()
    if args.record:
        return record()
    if args.characters:
        return characters(ENV / "ultimate/out/maria", big_folder() / f"sotn_coop_ultimate_v{PIN['version']}.bin")
    import disk_space
    disk_space.check()
    folder = big_folder()
    source()
    setup()
    log("the module's tables, from this Ultimate")
    tables()
    hooks()
    coop = folder / f"sotn_coop_ultimate_v{PIN['version']}.bin"
    coop_build(coop)
    base = ultimate_disc(folder)
    import patcher
    log("check: no Ultimate file moved")
    run(sys.executable, HERE / "check_disc_layout.py", base.with_suffix(".cue"), coop.with_suffix(".cue"), cwd=REPO)
    log("the patch")
    patch = patcher.make(base, coop, ENV / "ultimate/out", args.version, game=f"ultimate-{PIN['version']}")
    log("the characters, for this game")
    characters(ENV / "ultimate/out/maria", coop)
    log("its savestates (they hold the module's code: old ones run the last build's)")
    venv = REPO / ".env/src/sotn-decomp/.venv/bin/python"  # the harness's packages
    run(venv if venv.exists() else sys.executable, REPO / "harness/savestates.py", coop.with_suffix(".cue"),
        cwd=REPO / "harness")
    print(f"built {coop} and {patch} ({patch.stat().st_size} bytes), the Marias' patches and the savestates")


if __name__ == "__main__":
    main()
