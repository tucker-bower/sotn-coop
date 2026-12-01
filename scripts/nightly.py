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
patches/sotn-decomp.patch, scripts/rebuild_fixtures.sh, then scripts/build_ultimate.py, as after a module change. A merged PR changes them; the agent then
tests the game main holds.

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
# What the fixtures (the disc, the characters' patches, the savestates, SOTN Ultimate's build) are made from
FIXTURE_PATHS = ["module", "patches", "characters", "scripts/build_disc.sh", "scripts/rebuild_fixtures.sh",
                 "scripts/build_ultimate.py", "scripts/make_debug_starts.py", "harness/savestates.py",
                 "harness/fixtures_m12.py", "patcher/mods/ultimate.json"]
FIXTURE_STAMP = ROOT / ".env/out/fixtures.commit"
FIXTURE_STEPS = [("scripts/rebuild_fixtures.sh", ["bash", "scripts/rebuild_fixtures.sh"], 2 * 3600),
                 # the first time, Ultimate's source and its own build too (about an hour)
                 ("scripts/build_ultimate.py", [None, "scripts/build_ultimate.py"], 4 * 3600),
                 # its savestates: neither step above makes them, and every sotn_ultimate_ test needs them
                 ("Ultimate's savestates", [None, "-c", "import subprocess, sys; sys.path.insert(0, 'harness'); "
                  "from module import ultimate_disc; subprocess.run([sys.executable, 'savestates.py', "
                  "str(ultimate_disc())], cwd='harness', check=True)"], 3600)]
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


def clean_main():
    """Puts the worktree on origin/main. Returns why it can't, or None."""
    if run(["git", "status", "--porcelain", "--untracked-files=no"]).stdout.strip():
        return "the worktree has uncommitted changes (another session's work?)"
    run(["git", "fetch", "-q", "origin"])
    r = run(["git", "checkout", "-q", "--detach", "origin/main"])
    return (r.stderr.strip() or "the checkout failed") if r.returncode else None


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


def reset_decomp():
    """The decomp with this checkout's patches/sotn-decomp.patch, as DEVELOPER_GUIDE.md "Worktrees"
    says. The rebuild doesn't apply it: 1.5.0's patch (#300) never reached the 2026-12-01 fixtures."""
    decomp = (ROOT / ".env/src/sotn-decomp").resolve()
    patch = ROOT / "patches/sotn-decomp.patch"
    applied = run(["git", "-C", str(decomp), "diff", "--", ".", ":!disks"]).stdout
    if applied.strip() == patch.read_text().strip():
        return None
    run(["git", "-C", str(decomp), "checkout", "--", ".", ":!disks"])
    r = run(["git", "-C", str(decomp), "apply", str(patch)])
    if r.returncode:
        return f"the decomp's patch didn't apply: {r.stderr.strip()[-2000:]}"
    log("fixtures: the decomp reset to patches/sotn-decomp.patch")
    return None


def rebuild_fixtures():
    """Rebuilds them for HEAD when stale. Returns why it couldn't (with the end of its log), or None."""
    why = fixtures_stale()
    if not why:
        return None
    log(f"fixtures: rebuilding ({why})")
    why = reset_decomp()
    if why:
        return why
    py = ROOT / ".env/src/sotn-decomp/.venv/bin/python"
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
    if run([sys.executable, "scripts/disk_space.py"]).returncode:
        log("stopped: not enough disk space")
        email(f"SOTN Co-op nightly {day}: stopped, disk space", "scripts/disk_space.py says there isn't room to build and test.")
        return 1

    before = inbox()
    fetch = [sys.executable, "-u", "scripts/fetch_reports.py"] + (["--dry-run"] if a.dry_run else [])
    try:
        r = run(fetch, timeout=1800)
        log("fetch: " + " / ".join(r.stdout.strip().splitlines()[:2]))
    except subprocess.TimeoutExpired:
        log("fetch timed out after 30 min; going on with what arrived")
    carried = set(PENDING.read_text().split()) if PENDING.exists() else set()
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
    first = next((ln.strip("# ").strip() for ln in body.splitlines() if ln.strip()), "summary")
    email(f"SOTN Co-op nightly {day}: {first[:80]}", body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
