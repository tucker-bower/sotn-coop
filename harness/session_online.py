"""M7 acceptance tests: online PC co-op (design/M7-repo-and-online.md, D74).

Covers:
- zero-infra connect codes (10-char stateless endpoint codes, room codes, direct IP:port);
- version mismatch refusal (link version and patch CRC32) between OnlineSession instances;
- MTU-safe compressed snapshots (strict 1200-byte UDP packet cap + 2% packet loss);
- online joint saves and both-dead reload across two separate OnlineSession instances."""

import tempfile
from pathlib import Path

from session import OnlineSession, session_scenario  # first: puts `link` on the path

from bots import walker
from link.mailbox import BUSY, DEAD, IN_PLAY
from link.transport import WIRE_VERSION
from link.rendezvous import ConnectError, decode_endpoint, encode_endpoint, make_room_code, parse_connect_input
from module import COOP_DISC
from session_progress import status

NZ0 = 0x0C
SAVE_ROOM = 200
COFFIN = (128, 0xA4)


def step_pair(s0, s1, n=1, p0="", p1=""):
    for _ in range(n):
        s0.step(1, p0)
        s1.step(1, p1)


@session_scenario()
def online_connect_codes(run):
    """M7 criterion 4 (M7b): 10-char endpoint codes round-trip (ip, port) and reject typos; two
    separate OnlineSession instances find each other by room code (link/connect.py)."""
    for ip, port in (("127.0.0.1", 54321), ("192.168.1.42", 12345), ("203.0.113.9", 65535), ("10.0.0.1", 1)):
        code = encode_endpoint(ip, port)
        run.expect(len(code) == 12 and decode_endpoint(code) == (ip, port),
                   f"endpoint code {code} round-trips {ip}:{port}", code=code)
        kind, parsed = parse_connect_input(code)
        run.expect(kind == "endpoint" and parsed == (ip, port), "parse_connect_input recognizes 10-char code")

    # Typos and invalid inputs must raise ConnectError with plain words.
    good = encode_endpoint("192.168.1.42", 54321)
    from link.rendezvous import ALPHABET, _DECODE
    flipped = good[:-1] + ALPHABET[_DECODE[good[-1]] ^ 1]  # corrupts the checksum bits
    for bad in ("", "SHORT", "0000-0000-00", flipped, "999.999.999.999:1234", "127.0.0.1:99999"):
        try:
            parse_connect_input(bad)
            run.expect(False, f"rejected invalid input {bad!r}")
        except ConnectError as exc:
            run.expect(len(str(exc)) > 10, f"plain error for {bad!r}", msg=str(exc))

    # The Join box takes only a code from the clipboard, never the rest of it (2026-10-28)
    from link.rendezvous import find_connect_code
    for clip, want in (("BAT-7K2Q", "BAT-7K2Q"), ("bat7k2q", "bat7k2q"), (f"my code is {good}, see you", good),
                       ("Room code BAT-7K2Q: join me", "BAT-7K2Q"), ("host at 192.168.1.10:47811 now", "192.168.1.10:47811"),
                       ("Just playtested Thor hosted and pc joining and it worked.", ""), ("Fog lamp", ""),
                       ("Please look at the CATEGORY", ""), (flipped, ""), ("", "")):
        got = find_connect_code(clip)
        run.expect(got == want, f"the clipboard {clip[:30]!r} gives {want!r}", got=got)

    # Room codes: two single-game OnlineSessions find each other through the relay (a folder
    # here: link/connect.FileRelay) and hole-punch, as they would across the internet.
    from link.connect import FileRelay
    relay = FileRelay(tempfile.mkdtemp(prefix="coop-relay-"))
    with OnlineSession(COOP_DISC, start="entrance", rank=0, bind_host="127.0.0.1") as s0, \
         OnlineSession(COOP_DISC, start="entrance", rank=1, bind_host="127.0.0.1") as s1:
        room = make_room_code()
        kind, norm_room = parse_connect_input(room.lower().replace("-", ""))
        run.expect(kind == "room" and norm_room == room, "room code parsed", room=room)
        s0.local.host("start_connect", room, "host", relay=relay, stun_servers=(), resolve=False)
        s1.local.host("start_connect", room, "join", relay=relay, stun_servers=(), resolve=False)
        for i in range(600):
            step_pair(s0, s1, 1)
            c0, c1 = s0.local.host("connect_status"), s1.local.host("connect_status")
            if c0["state"] == c1["state"] == "connected":
                break
        run.expect(c0["state"] == c1["state"] == "connected", "both found each other by room code",
                   frames=i, host=c0["state"], join=c1["state"])
        step_pair(s0, s1, 65)
        st0, st1 = s0.local.host("status"), s1.local.host("status")
        run.expect(st0["partner_hello"] is not None and st1["partner_hello"] is not None,
                   "both OnlineSessions completed HELO handshake", st0=st0["partner_hello"])
        # real sockets: under a busy machine a packet can land a frame late, so wait for it as for
        # the connection (a fixed frame failed alone in the 2026-11-07 gate, 12 games at once)
        for i in range(300):
            if s0.local.mailbox("partner_age") == 0 and s1.local.mailbox("partner_age") == 0:
                break
            step_pair(s0, s1, 1)
        run.expect(s0.local.mailbox("partner_age") == 0 and s1.local.mailbox("partner_age") == 0,
                   "both OnlineSessions exchange live presence", frames=i)


@session_scenario()
def online_version_mismatch(run):
    """M7 criterion 5: two OnlineSessions with mismatched patch CRC32 or link version refuse each
    other with a clear message, relay nothing, and recover when versions match."""
    with OnlineSession(COOP_DISC, start="entrance", rank=0, bind_host="127.0.0.1", patch_crc=0x11111111) as s0, \
         OnlineSession(COOP_DISC, start="entrance", rank=1, bind_host="127.0.0.1", patch_crc=0x22222222) as s1:
        s0.connect(("127.0.0.1", s1.port))
        s1.connect(("127.0.0.1", s0.port))
        step_pair(s0, s1, 70)
        st0, st1 = s0.local.host("status"), s1.local.host("status")
        run.expect(st0["mismatch"] and "disc" in st0["mismatch"],
                   "host refuses partner with a different disc patch CRC", why=st0["mismatch"])
        run.expect(st1["mismatch"] and "disc" in st1["mismatch"],
                   "joiner also reports the disc patch mismatch", why=st1["mismatch"])

        # While refused, gold changes and presence are NOT relayed.
        gold0 = status(s1.local)["gold"]
        s0.local.write("g_Status", status(s0.local)["gold"] + 500, "<i", 0x28C)
        step_pair(s0, s1, 45)
        run.expect(status(s1.local)["gold"] == gold0, "no events relayed while refused")
        run.expect(s1.local.mailbox("partner_age") > 30, "no presence relayed while refused",
                   age=s1.local.mailbox("partner_age"))

        # Different link protocol version:
        s1.local.host("set_hello", patch_crc=0x11111111, link_version=WIRE_VERSION - 1)
        step_pair(s0, s1, 70)
        st0 = s0.local.host("status")
        run.expect(st0["mismatch"] and "version" in st0["mismatch"],
                   "refuses partner with different link protocol version", why=st0["mismatch"])

        # Matching versions lift the refusal and sync resumes:
        s1.local.host("set_hello", patch_crc=0x11111111, link_version=WIRE_VERSION)
        step_pair(s0, s1, 70)
        st0, st1 = s0.local.host("status"), s1.local.host("status")
        run.expect(st0["mismatch"] is None and st1["mismatch"] is None, "matching HELO lifts the refusal")
        run.expect(s0.local.mailbox("partner_age") == 0 and s1.local.mailbox("partner_age") == 0,
                   "presence relays again once versions match")


@session_scenario()
def online_both_dead_reload_alucard_and_richter(run):
    """Report 20261130-154003 (1.4.11): online, both players died, the host's game reloaded the
    castle's last save and played on, and the joiner's (Richter) stayed on Now Loading. Both
    reload here and come back in play, the joiner after one load (on 1.5.0: 10 loads in 60 s)."""
    import os
    from link.connect import FileRelay
    from link.mailbox import RULE_NO_REVIVE
    os.environ["COOP_NO_PORTMAP"] = "1"
    tmp = Path(tempfile.mkdtemp(prefix="coop-both-dead-"))
    with OnlineSession(COOP_DISC, start="entrance", rank=0, session_file=tmp / "host.coop",
                       bind_host="127.0.0.1") as s0, \
         OnlineSession(COOP_DISC, start="entrance", rank=1, session_file=tmp / "join.coop",
                       bind_host="127.0.0.1", character=1) as s1:
        relay = FileRelay(tempfile.mkdtemp(prefix="coop-relay-"))
        kw = dict(relay=relay, stun_servers=(), resolve=False)
        room = make_room_code()  # a room, as the app always plays online (link/mesh.py)
        s0.start_room(room, True, pid="host", **kw)
        s1.start_room(room, False, pid="joiner", **kw)
        for s in (s0, s1):  # revive off: the first to fall stays down until the other does
            s.local.host("set_rules", (RULE_NO_REVIVE, 0, 0, 0, 0))
        for i in range(900):
            step_pair(s0, s1, 1)
            if s0.local.mailbox("partner_age") < 5 and s1.local.mailbox("partner_age") < 5 and i > 120:
                break
        run.expect(s0.local.mailbox("partner_age") < 5 and s1.local.mailbox("partner_age") < 5, "linked", frames=i)
        s0.joint.request(0)  # the host saves where it stands; the joiner saves with it
        for _ in range(900):
            step_pair(s0, s1, 1)
            if s0.joint.saves and s1.joint.saves:
                break
        run.expect(s0.joint.saves and s1.joint.saves, "a joint save in both", host=s0.joint.saves, join=s1.joint.saves)
        step_pair(s0, s1, 60)
        walks = [walker("left", attack_every=0), walker("left", attack_every=0)]
        for g in (s0.local, s1.local):
            g.write("g_Status", 1, "<i", 0x23C)  # 1 HP: the entrance's zombies finish them
        for i in range(4000):
            s0.step(1, walks[0](s0.local.snapshot(), i))
            s1.step(1, walks[1](s1.local.snapshot(), i))
            if all(s.local.mailbox("self_presence").flags & DEAD for s in (s0, s1)):
                break
        run.expect(all(s.local.mailbox("self_presence").flags & DEAD for s in (s0, s1)), "both died", frames=i)
        loads, cmd, back = 0, s1.local.mailbox("command_done"), [None, None]
        for i in range(3600):
            step_pair(s0, s1, 1)
            done = s1.local.mailbox("command_done")
            loads += done != cmd
            cmd = done
            for k, s in enumerate((s0, s1)):
                p = s.local.mailbox("self_presence")
                if back[k] is None and i > 60 and p.flags & IN_PLAY and not p.flags & (BUSY | DEAD):
                    back[k] = i
            if None not in back and i > max(back) + 600:
                break
        run.expect(back[0] is not None, "the host reloaded and is in play", frames=back[0])
        run.expect(back[1] is not None, "the joiner reloaded and is in play", frames=back[1], loads=loads)
        run.expect(loads == 1, "the joiner loaded once", loads=loads)
        p = s1.local.mailbox("self_presence")
        run.expect(p.flags & IN_PLAY and not p.flags & (BUSY | DEAD), "and stays in play", flags=p.flags)


@session_scenario()
def online_partner_leaves(run):
    """Playtest 2026-10-25: closing one player's app must tell the other at once (BYE), not leave
    it waiting in silence. The launcher then says "Your partner left the game"."""
    with OnlineSession(COOP_DISC, start="entrance", rank=0, bind_host="127.0.0.1") as s0:
        s1 = OnlineSession(COOP_DISC, start="entrance", rank=1, bind_host="127.0.0.1",
                           peer=("127.0.0.1", s0.port)).__enter__()
        s0.connect(("127.0.0.1", s1.port))
        step_pair(s0, s1, 120)
        run.expect(s0.local.mailbox("partner_age") == 0 and not s0.local.host("status")["partner_left"],
                   "linked, partner present")
        s1.__exit__(None, None, None)  # the partner's app closes
        for i in range(30):
            s0.step(1)
            if s0.local.host("status")["partner_left"]:
                break
        run.expect(s0.local.host("status")["partner_left"], "told within half a second", frames=i)


@session_scenario()
def online_room_three_players_drop_in(run):
    """M17 step 6 (Tucker, 2026-11-18: drop-in joining): three of the app's online sessions on one
    room code. Two play; the third joins while they do and is seated as player 2; every game then
    hears both its partners, each in its own slot (link/mesh.py slot())."""
    import os
    from link.connect import FileRelay
    from link.mesh import slot
    os.environ["COOP_NO_PORTMAP"] = "1"
    relay = FileRelay(tempfile.mkdtemp(prefix="coop-relay-"))
    kw = dict(relay=relay, stun_servers=(), resolve=False)
    room = make_room_code()
    with OnlineSession(COOP_DISC, start="entrance", rank=0, bind_host="127.0.0.1") as s0, \
         OnlineSession(COOP_DISC, start="entrance", rank=1, bind_host="127.0.0.1") as s1, \
         OnlineSession(COOP_DISC, start="entrance", rank=2, bind_host="127.0.0.1") as s2:
        s0.start_room(room, True, **kw)
        s1.start_room(room, False, **kw)
        both = lambda: s0.room_status(False)["players"] == [0, 1]
        for i in range(900):
            step_pair(s0, s1, 1)
            if both() and s1.room_status(False)["me"] == 1:
                break
        run.expect(both(), "the first joiner is seated as player 1, while both play", players=s0.room_status(False))
        step_pair(s0, s1, 120)
        s2.start_room(room, False, **kw)  # drop in, mid-game
        sessions = (s0, s1, s2)
        for i in range(1800):
            for s in sessions:
                s.step(1)
            if all(len(s.room_status(False)["players"]) == 3 for s in sessions) and s2.room_status(False)["me"] == 2:
                fresh = [[s.local.mailbox("partner_age", k=k) for k in range(2)] for s in sessions]
                if all(a < 30 for row in fresh for a in row):
                    break
        run.expect(s2.room_status(False)["me"] == 2, "the late joiner is seated as player 2",
                   status=[s.room_status(False)["players"] for s in sessions])
        ages = {n: [s.local.mailbox("partner_age", k=slot(n, m)) for m in range(3) if m != n]
                for n, s in enumerate(sessions)}
        run.expect(all(a < 30 for v in ages.values() for a in v), "every game hears both its partners",
                   ages=ages, frames=i)


def _hear_each_other(sessions, numbers):
    """Every game hears every other one, each in its own slot."""
    from link.mesh import slot
    return all(s.local.mailbox("partner_age", k=slot(n, m)) < 30
               for n, s in zip(numbers, sessions) for m in numbers if m != n)


@session_scenario()
def online_room_four_players_come_and_go(run):
    """#523 (kags's four-player evening): players join one after another while the others play, one
    of them drops out and joins again, and everyone sees everyone each time. Then the host leaves,
    the rest play on, and when they all die the castle's last save loads for them (they stayed on a
    black screen: only the host started the reload, report 20261229-210624)."""
    import os
    import time
    from link.connect import FileRelay
    os.environ["COOP_NO_PORTMAP"] = "1"
    tmp = Path(tempfile.mkdtemp(prefix="coop-four-"))
    kw = dict(relay=FileRelay(tempfile.mkdtemp(prefix="coop-relay-")), stun_servers=(), resolve=False)
    room = make_room_code()
    opened = []

    def player(n):
        s = OnlineSession(COOP_DISC, start="entrance", rank=min(n, 1), session_file=tmp / f"p{n}.coop",
                          bind_host="127.0.0.1", character=(0, 1, 0, 1)[n]).__enter__()
        opened.append(s)
        s.start_room(room, n == 0, pid=f"player-{n}", **kw)
        return s

    def step(k=1, pads=None):
        for i in range(k):
            for j, s in enumerate(here):
                s.step(1, pads[j](s.local.snapshot(), i) if pads else "")

    def until(cond, most):
        for i in range(most):
            step()
            if i % 5 == 4 and cond():
                return i + 1
        return None

    try:
        here = [player(0)]
        for n in (1, 2, 3):  # each a while after the last, mid-game
            step(90)
            here.append(player(n))
            took = until(lambda: _hear_each_other(here, range(len(here))), 1200)
            run.expect(took, f"player {n + 1} joins mid-game: everyone sees everyone", frames=took,
                       rooms=[s.room_status(False)["players"] for s in here])
        gone = here.pop(2)  # their app closes, and they join again from a new run of it
        gone.__exit__(None, None, None)
        opened.remove(gone)
        step(120)
        run.expect(_hear_each_other(here, (0, 1, 3)), "one drops out: the other three still see each other")
        here.insert(2, player(2))
        took = until(lambda: _hear_each_other(here, range(4)), 1200)
        run.expect(took, "they join again: everyone sees everyone", frames=took,
                   rooms=[s.room_status(False)["players"] for s in here])
        step(300)  # their load into the castle
        out = lambda: [sum(p["bytes_sent"] for p in s.room_status(False)["partners"].values()) for s in here]
        sent, t = out(), time.time()
        step(240)
        rate = [round((b - a) / 4 / 1000) for a, b in zip(sent, out())]
        run.expect(_hear_each_other(here, range(4)) and max(rate) < 200, "and still do, with no backlog resent (KB/s)",
                   rate=rate, fps=round(240 / (time.time() - t)))

        here[0].joint.request(0)
        took = until(lambda: all(s.joint.saves for s in here), 1500)
        run.expect(took, "the host saves: a joint save in all four", saves=[s.joint.saves for s in here])
        host = here.pop(0)
        host.__exit__(None, None, None)
        opened.remove(host)
        step(420)
        run.expect(_hear_each_other(here, (1, 2, 3)), "the host leaves: the other three still see each other")
        from link.mailbox import RULE_NO_REVIVE
        for s in here:
            s.local.host("set_rules", (RULE_NO_REVIVE, 0, 0, 0, 0))
            s.local.write("g_Status", 1, "<i", 0x23C)  # 1 HP: the entrance's zombies finish them
        walks = [walker("left", attack_every=0) for _ in here]
        dead = lambda: all(s.local.mailbox("self_presence").flags & DEAD for s in here)
        for i in range(4000):
            for j, s in enumerate(here):
                s.step(1, walks[j](s.local.snapshot(), i))
            if dead():
                break
        run.expect(dead(), "all three died", frames=i)
        step(60)
        playing = lambda: all(s.local.mailbox("self_presence").flags & IN_PLAY and
                              not s.local.mailbox("self_presence").flags & (BUSY | DEAD) for s in here)
        took = until(playing, 3600)
        run.expect(took, "the castle's last save loads for all three", frames=took,
                   flags=[s.local.mailbox("self_presence").flags for s in here])
        step(120)
        run.expect(playing() and _hear_each_other(here, (1, 2, 3)), "and they play on together")
    finally:
        for s in opened:
            s.__exit__(None, None, None)


@session_scenario(full=True)
def online_four_players_on_a_bad_connection(run):
    """M17 criteria 5 and 6: four games fight in one room for 20 s over the 0.13 playtest's internet
    (60-120 ms, 0.5% loss in bursts, hitches). Every body stays fresh on every screen, nobody's
    upload runs away (1.5.16's reached 340 KB/s after a rejoin), and the gold they find agrees."""
    import os
    import time
    from link.connect import FileRelay
    from link.mesh import slot
    os.environ["COOP_NO_PORTMAP"] = "1"
    kw = dict(relay=FileRelay(tempfile.mkdtemp(prefix="coop-relay-")), stun_servers=(), resolve=False)
    room, games = make_room_code(), []
    try:
        for n in range(4):
            s = OnlineSession(COOP_DISC, start="entrance", rank=min(n, 1), bind_host="127.0.0.1",
                              character=(0, 1, 0, 1)[n]).__enter__()
            games.append(s)
            s.local.transport("set_netsim", "playtest", 7 + n)
            s.start_room(room, n == 0, pid=f"player-{n}", **kw)
        for i in range(1800):
            for s in games:
                s.step(1)
            if i % 5 == 4 and _hear_each_other(games, range(4)):
                break
        run.expect(_hear_each_other(games, range(4)), "all four see each other", frames=i)
        walks = [walker("left", attack_every=40) for _ in games]
        out = lambda: [sum(p["bytes_sent"] for p in s.room_status(False)["partners"].values()) for s in games]
        ages, sent, t = [], out(), time.time()
        for i in range(1200):
            for j, s in enumerate(games):
                s.step(1, walks[j](s.local.snapshot(), i))
                s.local.write("g_Status", 80, "<i", 0x23C)  # nobody dies
            if i >= 300:
                ages += [s.local.mailbox("partner_age", k=slot(n, m)) for n, s in enumerate(games)
                         for m in range(4) if m != n]
        fps = 1200 / (time.time() - t)
        links = [p for s in games for p in s.room_status(False)["partners"].values()]
        ages.sort()
        # two players on this internet: 99% within 8 frames, 11 at worst (measured 2026-12-30)
        run.expect(ages[len(ages) * 99 // 100] <= 10 and ages[-1] < 20, "every body stays fresh on every screen",
                   p99=ages[len(ages) * 99 // 100], worst=ages[-1], fps=round(fps))
        rate = [round((b - a) / 20 / 1000) for a, b in zip(sent, out())]
        # whoever runs the room's enemies streams them to all three: 217 (72 each), the others 80
        run.expect(max(rate) < 280, "each game's upload stays small (KB/s, all partners)", rate=rate,
                   rtt=sorted({round(p["rtt_ms"]) for p in links if p.get("rtt_ms")}))
        games[2].local.write("g_Status", status(games[2].local)["gold"] + 500, "<i", 0x28C)
        for i in range(120):
            for s in games:
                s.step(1)
        gold = [status(s.local)["gold"] for s in games]
        run.expect(len(set(gold)) == 1, "gold agrees in all four", gold=gold)
    finally:
        for s in games:
            s.__exit__(None, None, None)


@session_scenario()
def online_join_room_by_address(run):
    """#326: a host that hosts a room code (link/mesh.py Room, as the app always does) takes a
    partner who types its address instead (Join's ip:port), with no relay or STUN for either:
    they link, and the partner's presence arrives."""
    from link.connect import FileRelay
    dead_relay = FileRelay(tempfile.mkdtemp(prefix="coop-relay-"))  # (nobody else posts there)
    with OnlineSession(COOP_DISC, start="entrance", rank=0, bind_host="127.0.0.1") as s0, \
         OnlineSession(COOP_DISC, start="entrance", rank=1, bind_host="127.0.0.1") as s1:
        s0.start_room(make_room_code(), True, relay=dead_relay, stun_servers=(), resolve=False)
        s1.connect(("127.0.0.1", s0.port))
        seated = False
        for i in range(900):
            if not seated:  # the lobby's handshakes, as the app runs them until the partner is in
                seated = len(s0.room_status(True)["players"]) > 1
            step_pair(s0, s1, 1)
            if s1.local.mailbox("partner_age") < 5 and s0.local.mailbox("partner_age") < 5:
                break
        run.expect(s1.local.mailbox("partner_age") < 5 and s0.local.mailbox("partner_age") < 5,
                   "linked by address: each hears the other", frames=i,
                   ages=(s0.local.mailbox("partner_age"), s1.local.mailbox("partner_age")))
