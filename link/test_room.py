"""A room of up to 4 players (M17, D251), from one code: the real rooms, hosts, connectors and
transports on the virtual internet of link/natsim.py, with no games (the mailboxes are plain memory:
test_malformed's Memory).

    python link/test_room.py [seed ...]

Every case ends the same way: every game sees every other one, moving, in the slot link/mesh.py's
slot() gives it, whoever came first, late, together, again, or lost their connection meanwhile. The
last case is that at random: players join, leave, crash, change address and drop out in any order
(all seeds given, or a few fixed ones)."""

import contextlib
import io
import logging
import multiprocessing
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from link.mailbox import SELF, Mailbox, Presence  # noqa: E402
from link.mesh import Room, slot  # noqa: E402
from link.natsim import (CONE, KINDS, PORT_RESTRICTED, SYMMETRIC, SYMMETRIC_RANDOM, Internet,  # noqa: E402
                         MemoryRelay, StunServer)
from link.transport import UdpTransport  # noqa: E402
from test_malformed import MAILBOX, Memory  # noqa: E402

CODE = "BAT-7K2Q"
FAR = 1 << 30


class Player:
    pass


class World:
    """Players' PCs behind their routers, one clock. Each PC has been on for its own time (its clock)."""

    def __init__(self, max_players=4, expire=None):
        self.net, self.relay, self.t = Internet(), MemoryRelay(), 0.0
        self.net.clock = lambda: self.t
        self.stuns = [StunServer(self.net, 3478), StunServer(self.net, 19302)]
        self.players, self.max, self.expire, self.n = {}, max_players, expire, 0
        self.lobby = False  # True: nobody's game starts by itself

    def join(self, name, kind=PORT_RESTRICTED, router=None, was=None, uptime=0, pid=None, code=CODE, address=None,
             bye=True, link=None):
        """was: the Player this one is again (its PC, address and lasting id)."""
        p = Player()
        p.router = was.router if was else router or self.net.router(kind)
        p.router.expire = self.expire
        p.pid = pid or (was.pid if was else name)
        p.sock = self.net.socket(p.router)
        port = 0
        if was:
            p.sock.ip, port = was.sock.addr

        def transport():
            t = UdpTransport(sock=p.sock, bind_host="0.0.0.0", port=port)
            t.clock = lambda: self.t + uptime
            return t
        memory = p.memory = Memory()
        p.mailbox = Mailbox(memory, MAILBOX)
        self.n += 1
        p.x, p.uptime = 100 + self.n, uptime  # where it stands says who it is
        p.put = lambda frame: memory.write_bytes(MAILBOX + SELF, Presence(flags=1, stage=1, x=p.x, y=frame & 0x7FF).pack())
        p.put(0)

        def host(view, t, rank):
            from link.host import Host
            h = Host(view, t, rank, playout=True)
            h.set_player_id(p.pid)
            if link:
                h.hello["link"] = link
            return h
        p.room = Room(p.mailbox, None if address else code, name == "host", transport, max_players=self.max, make_host=host,
                      relay=self.relay, stun_servers=[s.addr for s in self.stuns], resolve=False, address=address,
                      portmap=lambda port: None, app="test")
        p.running, p.online = False, True
        self.players[name] = p
        return p

    def leave(self, name, bye=True):
        p = self.players.pop(name)
        if bye:
            p.room.goodbye()
        p.sock.close()
        return p

    def run(self, seconds, until=None):
        for i in range(int(seconds * 60)):
            self.t += 1 / 60
            for p in self.players.values():
                p.put(int(self.t * 60))
                p.room.hub.base.partitioned = not p.online
                # its game runs once it's in (the host's as soon as someone is)
                p.running = p.running or not self.lobby and (len(p.room.players) > 1 and p.room.me is not None)
                p.room.tick(game_running=p.running)
            for s in self.stuns:
                s.tick()
            if until and i % 6 == 0 and until():
                return i / 60
        return None if until else seconds

    def missing(self):
        """[(who, whom)]: who doesn't see whom where they are now, in their slot."""
        out = []
        for a, p in self.players.items():
            for b, q in self.players.items():
                if a == b:
                    continue
                if p.room.me is None or q.room.me is None:
                    out.append((a, b))
                    continue
                seen = p.mailbox.partner_presence(slot(p.room.me, q.room.me))
                if seen.x != q.x or (int(self.t * 60) - seen.y) % 0x800 > 60:
                    out.append((a, b))
        return out

    def all_in(self, seconds=15):
        """The seconds until everyone sees everyone, or None."""
        return self.run(seconds, until=lambda: not self.missing())


failures = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


def routers():
    """Every kind of router for three guests at once, with a host anyone can reach."""
    for kind in KINDS + (SYMMETRIC_RANDOM,):
        w = World()
        w.join("host", CONE)
        w.run(3)
        for n in "abc":
            w.join(n, kind)
        took = w.all_in(20)
        w.run(5)
        relayed = {n: p.room.relayed() for n, p in w.players.items() if n != "host"}
        want = kind in (SYMMETRIC, SYMMETRIC_RANDOM)
        check(took is not None and all(bool(r) == want for r in relayed.values()),
              f"three join at once, {kind} routers: all see each other after {took} s, guests "
              f"{'through player 0' if want else 'directly'} ({relayed}) {w.missing()}")


def any_time():
    # Kags's sessions (2026-12-29): everyone had to press Join together, or someone couldn't get in or
    # wasn't seen. Routers forget an unused hole after a minute; every PC has been on for its own time.
    w = World(expire=60)
    w.join("host", uptime=5000)
    times = []
    for n, wait, up in (("a", 90, 90000), ("b", 150, 10), ("c", 100, 40000)):
        w.run(wait)
        w.join(n, uptime=up)
        times.append(w.all_in())
    check(None not in times, f"joining 1.5, 4 and 6 minutes in: everyone sees everyone ({times} s) {w.missing()}")

    was = w.leave("a")
    w.run(2)
    a = w.join("a", was=was, uptime=90000)
    check(w.all_in() is not None and a.room.me == 1, f"a guest leaves and joins again: seen by all, in its own seat ({w.missing()})")
    was = w.leave("b", bye=False)
    b = w.join("b", was=was, uptime=10)
    check(w.all_in() is not None and b.room.me == 2, f"a guest's app crashes and it's back at once: the same ({w.missing()})")
    was = w.leave("c", bye=False)
    w.run(1.5)
    c = w.join("c", pid=was.pid)
    check(w.all_in() is not None and c.room.me == 3, f"...and back from another network: the same ({w.missing()})")
    stale = sum(h.playout.late for p in w.players.values() for h in p.room.hosts.values())
    check(stale < 60, f"nobody's state arrives as an old game's ({stale} late)")

    c.online = False
    w.run(60)
    check(3 not in w.players["host"].room.players, "a minute without internet: the seat is free")
    c.online = True
    took = w.all_in()
    check(took is not None and c.room.me == 3, f"...and back online: seen again by itself ({took} s) {w.missing()}")

    was = w.leave("host", bye=False)
    w.run(20)
    check(not [m for m in w.missing() if "host" not in m], "the host's app crashed: the guests still see each other")
    w.join("host", was=was, uptime=6000)
    took = w.all_in(20)
    check(took is not None, f"...and the host hosts the castle again: everyone is back in by themselves ({took} s) {w.missing()}")


def stubborn():
    w = World()
    w.join("host", PORT_RESTRICTED, uptime=100)
    w.run(3)
    w.join("lost", SYMMETRIC_RANDOM, uptime=99999)  # can't get in: its router and the host's
    w.run(5)
    w.join("a", uptime=50)
    took = w.run(15, until=lambda: w.players["a"].room.me == 1)
    check(took is not None, f"someone who can't get in doesn't keep others out ({took} s)")

    w = World()
    home = w.net.router(PORT_RESTRICTED)
    w.join("host")
    w.run(2)
    w.join("a", router=home)
    w.join("b", router=home)
    w.join("c", pid="a")  # a copy of a's settings, on another PC
    check(w.all_in(20) is not None, f"two in one house, and one with a copy of another's settings: all in ({w.missing()})")

    # a direct path that dies: through player 0 at once, and back when it works again
    a, b = w.players["a"].room, w.players["c"].room
    w.run(5)
    direct = not a.relayed()
    real, block = w.net.deliver, {(w.players["a"].router.ip, w.players["c"].router.ip)}
    w.net.deliver = lambda src, dst, data: None if (src[0], dst[0]) in block else real(src, dst, data)
    w.run(4)
    relayed, seen = a.relayed() == [b.me] and b.relayed() != [], w.missing()
    w.net.deliver = real
    w.run(5)
    check(direct and relayed and not seen and not a.relayed() and not w.missing(),
          f"a guests' path that fails one way: through player 0 and still seen, then direct again ({direct, relayed, seen, a.relayed()})")


def limits():
    w = World(max_players=2)
    w.join("host")
    w.run(2)
    w.join("a")
    w.run(5)
    c = w.join("c")
    w.run(30)
    check(c.room.me is None and c.room.connector.state == "failed" and "room is full (2 of 2" in (c.room.connector.reason or ""),
          f"Max players 2 (D221): a third hears the room is full ({c.room.connector.reason})")
    w.leave("c")
    w.leave("a", bye=False)
    w.join("d")
    w.run(40)
    check(w.players["d"].room.me == 1, "...and gets the seat of someone who vanished")

    w = World()
    w.join("host")
    w.run(2)
    old = w.join("old", link=3)
    w.run(5)
    said = old.room.status()["waiting"]
    check(old.room.me is None and w.players["host"].room.players == [0] and
          "version" in (said["mismatch"] or said["reason"] or ""), f"another version isn't seated, and hears why ({said['mismatch'] or said['reason']})")

    w = World()
    h = w.join("host", CONE)
    w.join("a")
    w.run(5)
    b = w.join("b", address=(h.router.ip, h.router.out[h.sock.addr]))
    check(w.all_in() is not None and b.room.me == 2, f"one who typed the host's address: in, and sees the others too ({w.missing()})")

    # #423: ntfy.sh takes 250 messages a day from one address
    w = World()
    w.join("host")
    w.join("a")
    w.run(11 * 60)
    posts = [m["role"] for t in w.relay.topics.values() for m in t]
    check(len(posts) <= 6, f"#423: 11 minutes of play post {len(posts)} messages on the relay")


def lobby():
    """What the lobby's seats show: everyone's pick and whether they play, and how many the room holds."""
    w = World(max_players=3)
    h, a, b = w.join("host"), w.join("a"), w.join("b")
    for p, char in ((h, 1), (a, 4), (b, None)):
        for host in p.room.all_hosts():
            host.set_choice(char)
    make = {p: p.room._make for p in (h, a, b)}
    for p, char in ((h, 1), (a, 4), (b, None)):
        def made(view, t, rank, p=p, char=char):
            host = make[p](view, t, rank)
            host.set_choice(char)
            return host
        p.room._make = made
    w.lobby = True
    w.run(6)

    def seen(p):
        st = p.room.status()
        return st["max"], {n: (q["partner_hello"] or {}).get("who") for n, q in st["partners"].items()}
    want = {h.room.me: (1, False), a.room.me: (4, False), b.room.me: (None, False)}
    ok = all(seen(p) == (3, {n: {"char": c, "playing": g} for n, (c, g) in want.items() if n != p.room.me}) for p in (h, a, b))
    check(ok, f"the lobby: each sees the others' picks, and that the room holds 3 ({[seen(p) for p in (h, a, b)]})")
    h.running = True
    w.run(3)
    check(seen(a)[1][0]["playing"] is True and seen(b)[1][0]["playing"] is True and seen(h)[1][a.room.me]["playing"] is False,
          "...and that the host is playing already")


def at_random(seed):
    rng, w = random.Random(seed), World(expire=60)
    w.join("host", rng.choice((CONE, PORT_RESTRICTED)), uptime=rng.randrange(99999))
    gone, log = {}, []
    kinds = (CONE, PORT_RESTRICTED, PORT_RESTRICTED) + ((SYMMETRIC,) if w.players["host"].router.kind == CONE else ())
    for _ in range(25):
        w.run(rng.choice((0.1, 1, 3, 8, 40)))
        here = [n for n in w.players if n != "host"]
        out = [n for n in "abc" if n not in w.players]
        what = rng.choice(("join", "join", "join", "leave", "crash", "offline", "host"))
        if what == "join" and out:
            n = rng.choice(out)
            back = gone.pop(n, None)
            w.join(n, rng.choice(kinds), was=back if rng.random() < 0.7 else None, pid=n, uptime=rng.randrange(99999))
        elif what in ("leave", "crash") and here:
            n = rng.choice(here)
            gone[n] = w.leave(n, bye=what == "leave")
        elif what == "offline" and here:
            n = rng.choice(here)
            w.players[n].online = False
            w.run(rng.choice((2, 10, 45)))
            w.players[n].online = True
        elif what == "host":
            back = w.leave("host", bye=rng.random() < 0.5)
            w.run(rng.choice((1, 10, 30)))
            w.join("host", was=back, uptime=rng.randrange(99999))
        else:
            continue
        log.append(what)
        if rng.random() < 0.4:
            took = w.all_in(45)
            if took is None:
                check(False, f"at random, seed {seed}: after {log}: not seen: {w.missing()}, seats "
                             f"{ {n: p.room.me for n, p in w.players.items()} }")
                return
    took = w.all_in(45)
    check(took is not None, f"at random, seed {seed}: {len(log)} joins, leaves, crashes and outages; then all see each other ({took} s)")


def one(case):
    """A case in a process of its own: (what it printed, its failures)."""
    logging.disable(logging.CRITICAL)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        at_random(case) if isinstance(case, int) else globals()[case]()
    return out.getvalue(), list(failures)


def main(seeds):
    cases = ["any_time", "limits", "lobby", "stubborn", "routers"] + seeds
    with multiprocessing.get_context("spawn").Pool(min(4, len(cases)), maxtasksperchild=1) as pool:
        for text, failed in pool.imap(one, cases, chunksize=1):
            print(text, end="", flush=True)
            failures.extend(failed)
    print(f"\n{'all passed' if not failures else f'{len(failures)} FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main([int(a) for a in sys.argv[1:]] or [1, 2, 3, 4]))
