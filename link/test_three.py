"""What three games tell each other (M17): the real rooms, hosts and transports (test_room.World), with
no games (the mailboxes are plain memory).

    python link/test_three.py

- An event a game queues reaches both others, once each; not one from before a player came in.
- Sprites and a weapon copy land in the right partner's fields and copies, and nowhere else.
- A player who comes back gets what they're sent from then on, and is heard, on a link of its own:
  what was still on its way to or from the old one is dropped (D251).
All of it twice: with every guest pair linked directly, and through player 0."""

import logging
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from link.mailbox import (IN_RING, OUT_RING, RING_SIZE, SELF_SPRITES, SPRITE_SIZE, WEAPON_HAND_SIZE,  # noqa: E402
                          WEAPON_MAGIC, WEAPON_SELF, WEAPON_SIZE, weapon_partner)
from link.mesh import slot  # noqa: E402
from link.natsim import CONE, SYMMETRIC  # noqa: E402
from test_malformed import MAILBOX  # noqa: E402
from test_room import World  # noqa: E402


def three(kind, failures):
    def check(ok, what):
        print(("ok   " if ok else "FAIL ") + what)
        if not ok:
            failures.append(what)

    w = World()
    for name in ("host", "a", "b"):
        w.join(name, CONE if name == "host" else kind)
        w.run(2)
    w.run(3)
    games = [w.players[n] for n in ("host", "a", "b")]
    check([g.room.me for g in games] == [0, 1, 2] and not w.missing(), "three games in a room see each other")
    check(bool(games[1].room.relayed()) == (kind == SYMMETRIC), f"the guests' link: {games[1].room.relayed() or 'direct'}")

    def head(g, ring):
        return struct.unpack("<I", g.memory.read_bytes(MAILBOX + ring, 4))[0]

    def queue(g, value):  # its game found something (kind 5)
        n = head(g, OUT_RING)
        g.memory.write_bytes(MAILBOX + OUT_RING + 8 + (n % RING_SIZE) * 8, struct.pack("<BxHI", 5, 0, value))
        g.memory.write_bytes(MAILBOX + OUT_RING, struct.pack("<I", n + 1))

    def got(g, since):
        return [struct.unpack("<BxHI", g.memory.read_bytes(MAILBOX + IN_RING + 8 + (i % RING_SIZE) * 8, 8))[2]
                for i in range(since, head(g, IN_RING))]

    heads = [head(g, IN_RING) for g in games]
    queue(games[1], 77)
    w.run(0.5)
    check([got(g, h) for g, h in zip(games, heads)] == [[77], [], [77]], "an event reaches both others, once each, and not its own game")

    games[2].memory.write_bytes(MAILBOX + SELF_SPRITES, struct.pack("<I", 3))
    games[2].memory.write_bytes(MAILBOX + SELF_SPRITES + 4, bytes([0xAB]) * 3 * SPRITE_SIZE)
    w.run(0.2)
    counts = {(g.room.me, k): g.mailbox.partner_sprite_count(k) for g in games[:2] for k in range(2)}
    want = {(0, slot(0, 2)): 3, (0, slot(0, 1)): 0, (1, slot(1, 2)): 3, (1, slot(1, 0)): 0}
    check(counts == want, f"game 2's sprites are in its slot in each game, and only there: {counts}")

    blob = struct.pack("<III", WEAPON_MAGIC, 1, 0x10) + bytes(0x14) + bytes([0xCD]) * (WEAPON_SIZE - 0x20)
    games[1].memory.write_bytes(WEAPON_SELF + WEAPON_HAND_SIZE, blob)
    w.run(0.5)
    for g in (games[0], games[2]):
        k = slot(g.room.me, 1)
        here = g.memory.read_bytes(weapon_partner(k, 1), WEAPON_SIZE)
        other = g.memory.read_bytes(weapon_partner(1 - k, 1), 0x20)
        check(here == blob and other == bytes(0x20), f"game {g.room.me} has game 1's sword at partner {k}'s copy, not partner {1 - k}'s")

    # Game 1 crashes and comes back on the same address, with finds made meanwhile and after (in 1.5.16
    # its events never got through, and each partner sent it an ever longer backlog: 300 KB/s)
    was = w.leave("a", bye=False)
    queue(games[0], 5)
    w.run(1)
    a = w.join("a", was=was)
    w.run(3)
    heads = [head(games[0], IN_RING), head(a, IN_RING), head(games[2], IN_RING)]
    queue(games[0], 8)
    queue(a, 9)
    sent = {n: h.transport.bytes_sent for n, h in games[0].room.hosts.items()}
    w.run(2)
    check([got(g, h) for g, h in zip((games[0], a, games[2]), heads)] == [[9], [8], [8, 9]] or
          [sorted(got(g, h)) for g, h in zip((games[0], a, games[2]), heads)] == [[9], [8], [8, 9]],
          "back after a crash: its events reach both, and theirs reach it, once each")
    links = [h for g in (games[0], a, games[2]) for h in g.room.hosts.values()]
    check(not any(h.events.unacked for h in links), "nothing is left unacknowledged on any link")
    rate = max((h.transport.bytes_sent - sent[n]) / 2 for n, h in games[0].room.hosts.items())
    check(rate < (20000 if kind == CONE else 45000), f"and the links are quiet: {rate / 1000:.0f} KB/s")


def main():
    logging.disable(logging.CRITICAL)
    failures = []
    for kind in (CONE, SYMMETRIC):
        print("every pair linked" if kind == CONE else "the guests through player 0")
        three(kind, failures)
    print(f"\n{'all passed' if not failures else f'{len(failures)} FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
