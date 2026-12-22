#!/usr/bin/env python3
"""The nightly maintenance run (design/maintenance-mode.md, D236): fetch the inbox and, when
players sent something new, run a headless Claude Code agent on it, with scripts/nightly_prompt.md.
The agent fixes real bugs (each with a test that fails before and passes after), ships at most
one bug-fix release, and writes local/nightly/<date>.md, which is then emailed to Tucker.

    nightly.py [--dry-run] [--force] [--hours 4]

--dry-run fetches nothing new and starts no agent: it prints what a run would do.
--force runs the agent even with nothing new (it then works the open `bug` issues).
--item reddit/<file> treats that file under local/ as new: a test of the agent's path.
A night whose agent writes no summary (it couldn't sign in, say) leaves its items in
local/nightly/pending.txt, and the next night retries them.

Before the agent, the game fixtures are rebuilt when main's code in them changed since they were
built (FIXTURE_PATHS; the commit is kept in .env/out/fixtures.commit): the decomp reset to
patches/sotn-decomp.patch, scripts/rebuild_fixtures.sh,
then scripts/build_ultimate.py, as after a module change. A merged PR changes them; the agent then
tests the game main holds.

Before the disk check, reports' savestates unpacked over STATE_DAYS ago are deleted: they're most of
the space the inbox takes, and each report's zip keeps them (prune_states).

Stops, doing nothing, when local/nightly.stop exists or an open issue is labelled pause-nightly.
The agent signs in with the long-lived token from `claude setup-token`, kept in
~/.config/sotn-coop/claude-token (a normal sign-in expires within days).
Windows Task Scheduler starts it at night (scripts/nightly_schedule.ps1). The summary email goes
from the project mailbox (~/.config/sotn-coop/gmail-imap.txt) to the address in
~/.config/sotn-coop/nightly-to.txt; neither is ever in the repo.
"""
import argparse
import datetime
import fcntl
import os
import smtplib
import subprocess
import sys
import time
import zipfile
import zlib
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / "local"
OUT = LOCAL / "nightly"
STOP = LOCAL / "nightly.stop"
PENDING = OUT / "pending.txt"  # items a failed night left unhandled; the next night retries them
PROMPT = ROOT / "scripts/nightly_prompt.md"
CONFIG = Path.home() / ".config/sotn-coop"
INBOX = ("reports", "reddit")
STATE_DAYS = 14  # how long a report's unpacked savestates stay (12 to 33 MB each; the zip holds them in a fraction)
# What the fixtures (the disc, the characters' patches, the savestates, SOTN Ultimate's build) are made from
FIXTURE_PATHS = ["module", "patches", "characters", "scripts/build_disc.sh", "scripts/rebuild_fixtures.sh",
                 "scripts/build_ultimate.py", "scripts/make_debug_starts.py", "harness/savestates.py",
                 "harness/fixtures_m12.py", "patcher/mods/ultimate.json"]
FIXTURE_STAMP = ROOT / ".env/out/fixtures.commit"
FIXTURE_STEPS = [("scripts/rebuild_fixtures.sh", ["bash", "scripts/rebuild_fixtures.sh"], 2 * 3600),
                 # the first time, Ultimate's source and its own build too (about an hour)
                 ("scripts/build_ultimate.py", [None, "scripts/build_ultimate.py"], 4 * 3600)]
# The agent's tools: auto mode decides the rest; these never run unattended.
DENY = ["Bash(git push --force*)", "Bash(git push -f*)", "Bash(git reset --hard*)", "Bash(gh release delete*)",
        "Bash(gh repo*)", "Bash(rm -rf /*)", "Bash(rm -rf ~*)", "Bash(sudo*)"]


def log(msg):
    line = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "nightly.log", "a") as f:
        f.write(line + "\n")


def run(cmd, timeout=None, **kw):
    return subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=timeout, **kw)


def paused():
    if STOP.exists():
        return f"{STOP} exists"
    r = run(["gh", "issue", "list", "--label", "pause-nightly", "--state", "open", "--json", "number", "--jq", ".[].number"])
    if r.returncode == 0 and r.stdout.strip():
        return f"issue #{r.stdout.split()[0]} is labelled pause-nightly"
    return None


def inbox():
    return {str(p.relative_to(LOCAL)) for d in INBOX if (LOCAL / d).is_dir() for p in (LOCAL / d).iterdir()}


def crc_of(path):
    crc = 0
    with open(path, "rb") as f:
        while block := f.read(1 << 22):
            crc = zlib.crc32(block, crc)
    return crc


def prune_states(reports, keep=(), dry=False):
    """Deletes reports' savestates unpacked over STATE_DAYS ago, each only if a zip in its report's
    folder holds the same file: its path, size and checksum. Reports named in `keep` are left alone.
    Returns how many went, and their bytes (`dry`: would go)."""
    cutoff = time.time() - STATE_DAYS * 86400
    count = size = 0
    for report in sorted(p for p in reports.glob("*") if p.is_dir() and p.name not in keep):
        old = [p for p in report.rglob("*.state") if p.is_file() and not p.is_symlink() and p.stat().st_mtime < cutoff]
        if not old:
            continue
        zipped = set()
        for z in report.glob("*.zip"):
            try:
                with zipfile.ZipFile(z) as f:
                    zipped |= {(i.filename, i.file_size, i.CRC) for i in f.infolist()}
            except (OSError, zipfile.BadZipFile):
                pass  # its savestates stay
        for p in old:
            n = p.stat().st_size
            if (p.relative_to(report).as_posix(), n, crc_of(p)) in zipped:
                if not dry:
                    p.unlink()
                count, size = count + 1, size + n
    return count, size


def clean_main():
    """Puts the worktree on origin/main. Returns why it can't, or None."""
    if run(["git", "status", "--porcelain", "--untracked-files=no"]).stdout.strip():
        return "the worktree has uncommitted changes (another session's work?)"
    run(["git", "fetch", "-q", "origin"])
    r = run(["git", "checkout", "-q", "--detach", "origin/main"])
    return (r.stderr.strip() or "the checkout failed") if r.returncode else None


def save_unfinished(day):
    """An agent that stopped early (a usage limit, a timeout) can leave changes in the worktree, and
    clean_main then stops every later night. Commits the tracked changes to coop-nightly-unfinished-<day>
    and pushes it. Returns the branch, or None when there was nothing to save."""
    if not run(["git", "status", "--porcelain", "--untracked-files=no"]).stdout.strip():
        return None
    branch = f"coop-nightly-unfinished-{day}"
    run(["git", "switch", "-q", "-C", branch])
    run(["git", "add", "-u"])
    run(["git", "commit", "-q", "-m", f"Unfinished: the nightly of {day} stopped before it was done"])
    run(["git", "push", "-q", "-f", "-u", "origin", branch])
    run(["git", "checkout", "-q", "--detach", "origin/main"])
    return branch


def fixtures_stale(rev="HEAD"):
    """Why the fixtures don't hold `rev`'s code, or None when they do."""
    built = FIXTURE_STAMP.read_text().strip() if FIXTURE_STAMP.exists() else ""
    if not built:
        return "no record of the commit they were built from"
    r = run(["git", "diff", "--name-only", built, rev, "--", *FIXTURE_PATHS, ":(exclude,glob)**/*.md"])
    if r.returncode:
        return f"their commit {built[:10]} isn't in this checkout"
    changed = r.stdout.split()
    return f"{len(changed)} file(s) changed since {built[:10]}: {', '.join(changed[:5])}" if changed else None


def rebuild_fixtures():
    """Rebuilds them for HEAD when stale. Returns why it couldn't (with the end of its log), or None."""
    why = fixtures_stale()
    if not why:
        return None
    log(f"fixtures: rebuilding ({why})")
    py = ROOT / ".env/src/sotn-decomp/.venv/bin/python"
    # The decomp holds patches/sotn-decomp.patch as applied when it was last reset: rebuilding alone
    # kept the old hooks, so 1.5.6's dive kick (#433) was missing from this worktree's game.
    decomp = ROOT / ".env/src/sotn-decomp"
    for cmd in (["git", "checkout", "-q", "--", ".", ":!disks"], ["git", "apply", str(ROOT / "patches/sotn-decomp.patch")]):
        r = subprocess.run(cmd, cwd=decomp, text=True, capture_output=True)
        if r.returncode:
            return f"resetting the decomp to patches/sotn-decomp.patch failed:\n\n{r.stderr[-3000:]}"
    log("fixtures: decomp reset to patches/sotn-decomp.patch")
    for name, cmd, limit in FIXTURE_STEPS:
        cmd = [str(py) if c is None else c for c in cmd]
        try:
            r = run(cmd, timeout=limit, env=with_node(dict(os.environ)))  # Ultimate's builder runs in node
        except subprocess.TimeoutExpired:
            return f"{name} took over {limit // 3600} h"
        finally:
            run(["git", "checkout", "-q", "launcher/assets/test-castles/"])  # rewritten by the rebuild: main's
        if r.returncode:
            return f"{name} failed ({r.returncode}):\n\n" + (r.stdout + r.stderr)[-3000:]
        log(f"fixtures: {name} done")
    FIXTURE_STAMP.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE_STAMP.write_text(run(["git", "rev-parse", "HEAD"]).stdout.strip() + "\n")
    return None


def with_node(env):
    """Task Scheduler's shell has no nvm: the newest nvm node on PATH. Without it the app hides the
    randomizer (ui_randomizer fails, #394) and Ultimate's builder can't run."""
    nodes = sorted((Path.home() / ".nvm" / "versions" / "node").glob("v*/bin"), key=lambda p: [int(x) for x in p.parent.name[1:].split(".")])
    if nodes:
        env["PATH"] = f"{nodes[-1]}{os.pathsep}{env.get('PATH', '')}"
    return env


def email(subject, body):
    try:
        user, password = (CONFIG / "gmail-imap.txt").read_text().split()[:2]
        to = (CONFIG / "nightly-to.txt").read_text().strip()
    except (OSError, ValueError):
        log("no email: ~/.config/sotn-coop/nightly-to.txt or gmail-imap.txt is missing")
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = user, to, subject
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(user, password)
        s.send_message(msg)
    log(f"emailed: {subject}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--hours", type=float, default=4)
    ap.add_argument("--item", action="append", default=[], help="treat this file under local/ as new (a test)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    lock = open(OUT / "lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("another nightly run holds the lock")
        return 0
    day = datetime.date.today().isoformat()
    why = paused()
    if why:
        log(f"paused: {why}")
        return 0
    carried = set(PENDING.read_text().split()) if PENDING.exists() else set()
    try:
        count, size = prune_states(LOCAL / "reports", {Path(c).name for c in carried | set(a.item)}, a.dry_run)
        if count:
            log(f"{'dry run: would delete' if a.dry_run else 'deleted'} {count} old unpacked savestate(s), {size / 1e9:.1f} GB (their zips keep them)")
    except OSError as e:  # tidying never stops a night
        log(f"couldn't delete old savestates: {e}")
    r = run([sys.executable, "scripts/disk_space.py"])
    if r.returncode:
        why = r.stderr.strip()
        log(f"stopped: not enough disk space: {why}")
        email(f"SOTN Co-op nightly {day}: stopped, disk space", f"There isn't room to build and test.\n\n{why}")
        return 1

    before = inbox()
    fetch = [sys.executable, "-u", "scripts/fetch_reports.py"] + (["--dry-run"] if a.dry_run else [])
    try:
        r = run(fetch, timeout=1800)
        log("fetch: " + " / ".join(r.stdout.strip().splitlines()[:2]))
    except subprocess.TimeoutExpired:
        log("fetch timed out after 30 min; going on with what arrived")
    new = sorted((inbox() - before) | set(a.item) | {c for c in carried if (LOCAL / c).exists()})
    log(f"{len(new)} new: {', '.join(new) or 'nothing'}")
    if not new and not a.force:
        return 0
    if a.dry_run:
        run(["git", "fetch", "-q", "origin"])
        stale = fixtures_stale("origin/main")
        log(f"dry run: {'the fixtures would be rebuilt (' + stale + '), then ' if stale else ''}an agent would start now")
        return 0

    prompt = PROMPT.read_text()  # before the checkout, which may change it
    why = clean_main()
    if why:
        log(f"stopped: {why}")
        email(f"SOTN Co-op nightly {day}: didn't run", f"{len(new)} new item(s) wait in local/, but {why}.\n\n" + "\n".join(new))
        return 1
    why = rebuild_fixtures()
    if why:
        log(f"stopped: the fixtures didn't rebuild: {why.splitlines()[0]}")
        PENDING.write_text("\n".join(new) + "\n")
        email(f"SOTN Co-op nightly {day}: stopped, the fixtures didn't rebuild",
              f"{len(new)} new item(s) carried to the next night. Main's game code changed, and rebuilding the "
              f"fixtures for it failed: {why}")
        return 1
    summary = OUT / f"{day}.md"
    task = prompt.replace("{DATE}", day).replace("{SUMMARY}", str(summary)) + \
        "\n## Tonight's new items\n" + ("\n".join(f"- local/{n}" for n in new) or "- none (a forced run: work the open `bug` issues)") + "\n"
    cmd = ["claude", "-p", task, "--permission-mode", "auto", "--disallowedTools", *DENY,
           "--add-dir", str(Path.home() / "sotn-coop"), "--output-format", "text"]
    log(f"agent starts ({a.hours} h at most)")
    agent_log = OUT / f"{day}.log"
    env = with_node(dict(os.environ))
    token = CONFIG / "claude-token"
    if token.exists():
        env["CLAUDE_CODE_OAUTH_TOKEN"] = token.read_text().strip()
    with open(agent_log, "w") as f:
        try:
            code = subprocess.run(cmd, cwd=ROOT, env=env, stdout=f, stderr=subprocess.STDOUT,
                                  timeout=a.hours * 3600).returncode
        except subprocess.TimeoutExpired:
            code = "timed out"
    log(f"agent ended: {code}")
    text = agent_log.read_text() if agent_log.exists() else ""
    if summary.exists():
        PENDING.unlink(missing_ok=True)
        body = summary.read_text()
    elif "Failed to authenticate" in text:
        body = ("Couldn't sign in. In WSL, run `claude setup-token` and save the token it prints in "
                "~/.config/sotn-coop/claude-token.\n\n" + "\n".join(f"- local/{n}" for n in new))
    else:
        body = f"The agent ended ({code}) without writing a summary. The end of its log ({agent_log}):\n\n{text[-3000:]}"
    if not summary.exists():
        PENDING.write_text("\n".join(new) + "\n")
        log(f"{len(new)} item(s) carried to the next night")
    saved = save_unfinished(day)
    if saved:
        log(f"left changes saved to {saved}")
        body += f"\n\nIts uncommitted changes were saved to the branch {saved}."
    first = next((ln.strip("# ").strip() for ln in body.splitlines() if ln.strip()), "summary")
    email(f"SOTN Co-op nightly {day}: {first[:80]}", body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
