"""3+ players (M17): a game's one socket, its links to its partners, and the room they meet in (D251).

Player 0 made the room and is every guest's way in:
- **One socket.** Every link of a game shares one UDP socket (Hub), so one hole in the router, one
  UPnP mapping or one forwarded port serves everyone, however late they come. A Wire stands in for
  the socket of each link's UdpTransport; the Hub hands each one what comes from its partner.
- **The door.** Player 0's side is always open (connect.Door): anyone with the code knocks (a HELO
  from the address it will play from) and is seated at once, in any order, several together, before
  or during the game. A player who comes back gets their own seat again (their lasting id, `pid`).
- **Guests** hear from player 0 who else is in (TAG_ROOM) and link to each of them through player 0
  straight away (TAG_FWD). Meanwhile both try the other's addresses, and once a path works both
  ways their datagrams take it; if it stops working they go through player 0 again. The hosts above
  never notice.

Every player has an identity for the room: the `sid` of a guest's HELO to player 0. A new one on a
seat is a new run of that player's app, and everyone starts afresh with it."""

import collections
import json
import logging
import time

from .connect import (PUNCH_EVERY_S, Connector, Door, clean_cands, clean_predict, default_relay, predicted,
                      room_token)
from .host import refusal
from .transport import _HEADER, TAG_FWD, TAG_HELLO, TAG_PATH, TAG_ROOM, WIRE_VERSION, UdpTransport

log = logging.getLogger(__name__)
MAX_PLAYERS = 4
LOBBY_SILENT_S = 5.0   # before the game runs, a guest not heard for this long gives its seat back (#339)
SILENT_S = 30.0        # ...and while it runs
QUIET_S = 1.0          # a player heard within this is there: nobody takes their link over
TWIN_S = 3.0           # someone with a seated player's id knocks this long while that one plays: another player
ROOM_EVERY_S = 1.0     # player 0 tells each guest who's in this often (and at once when it changes)
FULL_EVERY_S = 1.0
FULL_WAIT_S = 20.0     # "the room is full" for this long before a joiner gives up (#339: a seat may be freed)
PATH_EVERY_S = 0.25    # a direct path between guests is checked this often...
PATH_GOOD_S = 1.5      # ...and is good if the other said so within this
PATH_TRY_S = 20.0      # both try each other's addresses hard for this long, then once a second
AGAIN_S = 5.0          # player 0 silent for this long: a guest looks for the room again
AGAIN_FOR_S = 900.0    # ...for this long
AGAIN_REPUBLISH_S = 60.0


def slot(me, other):
    """The partner slot (CoopLink partner 0, more[0], more[1]) game `me` keeps player `other` in."""
    return other if other < me else other - 1


class Wire:
    """What a link's transport has for a socket. It sends to the partner's address over the game's one
    socket, or, between two guests with no path of their own, through player 0 (via)."""

    def __init__(self, hub, who, addr=None, sid=None, via=None):
        self.hub, self.who, self.sid, self.via = hub, who, sid, via
        self.addr = None
        self.inbox = collections.deque(maxlen=4096)
        self.cands, self.predict = [], None
        self.since = hub.clock()          # when it was made
        self.heard_at = self.good_at = None  # the direct path: heard from them, and they said they hear us
        self.tried_at = 0.0
        if addr:
            hub.bind(self, addr)

    def direct(self):
        """Datagrams go straight to the partner."""
        if self.via is None:
            return self.addr is not None
        return self.addr is not None and self.good_at is not None and self.hub.clock() - self.good_at < PATH_GOOD_S

    def sendto(self, pkt, addr=None):
        if self.direct():
            self.hub.base.send_raw(pkt, self.addr)
        elif self.via is not None:
            self.via._send_datagram(TAG_FWD, bytes([self.who]) + pkt)

    def recvfrom(self, size):
        if not self.inbox:
            raise BlockingIOError
        return self.inbox.popleft(), ("player", self.who)

    def getsockname(self):
        return ("player", self.who)

    def bind(self, addr):
        pass

    def setblocking(self, flag):
        pass

    def close(self):
        self.hub.unbind(self)


class Hub:
    """The game's one UDP socket (base: the UdpTransport made for it), shared by its links."""

    def __init__(self, base):
        self.base = base
        self.wires = {}  # address -> Wire
        self.pairs = {}  # another guest's sid -> its Wire
        self.my_sid = ""
        self.hello = None  # (addr, HELO's JSON, datagram) -> the Wire it's for, or None
        self.room = None   # (addr, TAG_ROOM's payload): from an address with no link

    def clock(self):
        return self.base.clock()

    def transport(self, wire):
        t = UdpTransport(sock=wire)
        t.clock = self.clock
        t.connect(("player", wire.who))
        return t

    def bind(self, wire, addr):
        self.unbind(wire, keep=True)
        wire.addr = (str(addr[0]), int(addr[1]))
        self.wires[wire.addr] = wire

    def unbind(self, wire, keep=False):
        if self.wires.get(wire.addr) is wire:
            del self.wires[wire.addr]
        wire.addr = None
        if not keep and self.pairs.get(wire.sid) is wire:
            del self.pairs[wire.sid]

    def pump(self):
        """What came in, to its link. Once a frame, before the links' own."""
        base = self.base
        for data, addr in base._datagrams():
            if base._stun_tx and len(data) >= 20 and data[:2] == b"\x01\x01":
                base._stun_reply(data)
                continue
            if base.partitioned or len(data) < _HEADER.size:
                continue
            addr, tag = (str(addr[0]), int(addr[1])), data[:4]
            if tag == TAG_PATH:
                self._path(addr, data[_HEADER.size:])
            elif tag == TAG_HELLO:
                try:
                    theirs = json.loads(data[_HEADER.size:])
                except ValueError:
                    continue
                if isinstance(theirs, dict) and isinstance(theirs.get("sid"), str):
                    wire = self.hello(addr, theirs)
                    if wire is not None:
                        wire.inbox.append(data)
            elif addr in self.wires:
                self.wires[addr].inbox.append(data)
            elif tag == TAG_ROOM and self.room:
                self.room(addr, data[_HEADER.size:])

    def _path(self, addr, body):
        """Another guest, straight from its own address."""
        wire = self.pairs.get(body[:8].decode("ascii", "replace")) if len(body) >= 9 else None
        if wire is None:
            return
        now = self.clock()
        if addr != wire.addr:
            if wire.addr and wire.heard_at is not None and now - wire.heard_at < PATH_GOOD_S:
                return  # one path at a time
            if addr in self.wires:
                return
            self.bind(wire, addr)
            wire.good_at = None
        wire.heard_at = now
        if body[8]:
            wire.good_at = now

    def try_paths(self):
        """Between guests: finds a direct path, then keeps it open."""
        now = self.clock()
        for wire in self.pairs.values():
            direct = wire.direct()
            every = PATH_EVERY_S if direct else PUNCH_EVERY_S if now - wire.since < PATH_TRY_S else 1.0
            if now - wire.tried_at < every:
                continue
            wire.tried_at = now
            hears = wire.heard_at is not None and now - wire.heard_at < PATH_GOOD_S
            body = self.my_sid.encode()[:8].ljust(8) + bytes([hears])
            to = [wire.addr] if direct else ([wire.addr] if wire.addr else []) + \
                [c for c in wire.cands + predicted(wire.predict) if c != wire.addr]
            for addr in to:
                self.base.probe(addr, TAG_PATH, body)


class Room:
    """A game's side of a room: a Host per partner (hosts: player number -> Host).

    new_transport(): the game's socket, as a UdpTransport. make_host(view, transport, rank): a Host set
    up as the app's (its castle, rules, character). address: a guest's typed ip:port, instead of a code.
    connect_kw: connect.Connector's (relay, stun_servers, app, ...)."""

    def __init__(self, mailbox, code, hosting, new_transport, max_players=MAX_PLAYERS, make_host=None,
                 address=None, **connect_kw):
        from .host import Host
        from .mailbox import Partners
        self._Host = make_host or Host
        self.code, self.max_players = code, min(max_players, MAX_PLAYERS)
        self.partners = Partners(mailbox)
        self.hub = Hub(new_transport())
        self.hub.hello = self._knocked if hosting else self._heard
        self.me = 0 if hosting else None
        self.hosts = {}
        self.players = [0]
        self.forwarded = 0  # datagrams player 0 passed between guests
        self.gone = None    # the last player to go: {"n", "left": they said goodbye, "host": their Host}
        self.log = collections.deque(maxlen=500)  # who came and went, for bug reports: (time, what)
        self.running = False
        self.token = room_token(code) if code else None
        relay = connect_kw.pop("relay", None)
        self._relay = None if address else relay or default_relay()
        self._fresh_relay = lambda: relay or default_relay()  # (a guest's closes when it's in)
        self._version = {"link": WIRE_VERSION, "app": connect_kw.pop("app", None)}
        self._connect_kw = connect_kw
        self._address = address
        self._told_at = None
        if hosting:
            self._seat_of = {}   # pid -> the seat it had: theirs when they come back
            self._rids = {}      # seat -> the id its player had on the relay
            self._twins = {}     # sid -> when it first knocked with a seated player's id
            self._full_told = {}
            self._left = collections.deque(maxlen=64)  # sids that said goodbye: a late HELO isn't a return
            # Its HELO, as the app set it up, is what the door says; it never plays
            self._me = self._make(self.partners.view(0), UdpTransportStub(self.hub), 0)
            self.door = Door(self.hub.base, code, self._relay, lambda: self._knock(door=1),
                             seated=lambda rid: rid in self._rids.values(), version=self._version, **connect_kw)
        else:
            self.door = None
            self._refused = None      # (why, the host's HELO)
            self._full_since = self._full_at = None
            self.hub.room = self._door_says
            wire = Wire(self.hub, 0)
            self._me = self._make(self.partners.view(0), self.hub.transport(wire), 1)  # its Host to player 0
            self._me.transport.on_forward = self._forwarded
            self._me.transport.on_room = self._room_says
            self.hub.my_sid = self._me.hello["sid"]
            self._connect(**connect_kw)

    # --- links

    def _make(self, view, transport, rank):
        host = self._Host(view, transport, rank=rank)
        host.hello["room"] = self.token
        host.takes_address = True  # (this room says who's in: a partner who typed an address has no code)
        return host

    @staticmethod
    def _quiet(host):
        """Seconds since this link last heard anything."""
        t = host.transport
        return t.clock() - (t.last_rx_time if t.last_rx_time is not None else t.sock.since)

    def _drop(self, n, why):
        host = self.hosts.pop(n)
        host.transport.close()
        self.partners.drop(slot(self.me, n))
        self.gone = {"n": n, "left": host.partner_left, "host": host}
        self._note(f"player {n} is out ({why})")

    def _note(self, what):
        log.info("room: %s", what)
        self.log.append((time.monotonic(), what))

    def _knock(self, **extra):
        """A HELO from outside a link: to the door ("knock"), or from it ("door")."""
        c = getattr(self, "connector", None)
        return json.dumps(dict(self._me.hello, **extra, **({"rid": c.id} if c else {}))).encode()

    # --- player 0

    def _knocked(self, addr, theirs):
        """A HELO at player 0's socket: the link it's for (a new one for someone who just came in)."""
        if theirs.get("door") or theirs["sid"] == self._me.hello["sid"]:
            return None
        if theirs.get("room") not in (self.token, None):  # None: someone who typed our address (#326)
            return None
        now, sid = self.hub.clock(), theirs["sid"]
        for n, host in self.hosts.items():
            if host.transport.sock.sid == sid:
                wire = host.transport.sock
                if addr != wire.addr:
                    if self._quiet(host) < QUIET_S:
                        return None  # its other addresses' knocks
                    self.hub.bind(wire, addr)  # its router gave it a new one
                return wire
        if sid in self._left:
            return None
        why = refusal(self._me.hello, theirs)
        if why:  # not seated; our own HELO tells its player why
            if self.door.notice != why:
                log.warning("room: a joiner was refused: %s", why)
            self.door.notice = why
            self.hub.base.probe(addr, TAG_HELLO, self._knock(door=1))
            return None
        seat = self._seat_for(addr, theirs, now)
        if seat is None:
            return None
        return self._seat(seat, addr, theirs)

    def _seat_for(self, addr, theirs, now):
        pid, sid = theirs.get("pid") if isinstance(theirs.get("pid"), str) else None, theirs["sid"]
        old = self.hub.wires.get(addr)
        if old is not None and old.who in self.hosts:
            return old.who  # the same socket, a new run of its app
        for n, host in self.hosts.items():
            if pid and (host.partner_hello or {}).get("pid") == pid:
                # Back from another address. Or someone with a copy of that player's settings: they're
                # another player if the seated one is still heard after a while
                if self._quiet(host) >= QUIET_S:
                    self._twins.pop(sid, None)
                    return n
                if now - self._twins.setdefault(sid, now) < TWIN_S:
                    return None
        free = [n for n in range(1, self.max_players) if n not in self.hosts]
        if not free:
            away = max(self.hosts, key=lambda n: self._quiet(self.hosts[n]), default=None)
            if away is not None and self._quiet(self.hosts[away]) > LOBBY_SILENT_S:
                return away  # someone who vanished: whoever is at the door gets the seat
            if now - self._full_told.get(addr, -FULL_EVERY_S) >= FULL_EVERY_S:
                self._full_told[addr] = now
                self.hub.base.probe(addr, TAG_ROOM, json.dumps(
                    {"room": self.token, "full": [len(self.hosts) + 1, self.max_players]}).encode())
            return None
        if self._seat_of.get(pid) in free:
            return self._seat_of[pid]
        kept = set(self._seat_of.values())
        return next((n for n in free if n not in kept), free[0])

    def _seat(self, seat, addr, theirs):
        if seat in self.hosts:
            self._drop(seat, "someone new takes the seat, or their game started again")
        wire = Wire(self.hub, seat, addr, theirs["sid"])
        wire.cands = clean_cands(theirs.get("cands"))
        wire.predict = clean_predict(theirs.get("predict"))
        if addr not in wire.cands:
            wire.cands.append(addr)  # as the internet sees it from here
        host = self.hosts[seat] = self._make(self.partners.view(slot(0, seat)), self.hub.transport(wire), 0)
        host.hello["seat"] = seat
        host.transport.on_forward = lambda n, raw, src=seat: self._forward(src, n, raw)
        self._rids[seat] = theirs.get("rid")
        if isinstance(theirs.get("pid"), str):
            self._seat_of[theirs["pid"]] = seat
        self._note(f"player {seat} is in")
        self.door.notice = None  # (whoever was refused may have it right now)
        self._told_at = None
        return wire

    def _forward(self, src, n, raw):
        """From guest src, for guest n."""
        to = self.hosts.get(n)
        if to is not None and n != src:
            self.forwarded += 1
            to.transport._send_datagram(TAG_FWD, bytes([src]) + raw)

    def _keep_seats(self):
        for n, host in list(self.hosts.items()):
            quiet = self._quiet(host)
            if host.partner_left:
                self._left.append(host.transport.sock.sid)
                self._drop(n, "they left")
            elif quiet > (SILENT_S if self.running else LOBBY_SILENT_S):
                self._drop(n, f"silent for {quiet:.0f} s")
            else:
                continue
            self._rids.pop(n, None)
            self._told_at = None
        self.players = [0] + sorted(self.hosts)

    def _tell(self):
        now = self.hub.clock()
        if self._told_at is not None and now - self._told_at < ROOM_EVERY_S:
            return
        self._told_at = now
        wires = {n: h.transport.sock for n, h in self.hosts.items()}
        for n, host in self.hosts.items():
            peers = {str(m): {"sid": w.sid, "cands": w.cands, "predict": w.predict} for m, w in wires.items() if m != n}
            host.transport.send(TAG_ROOM, json.dumps(
                {"seat": n, "players": self.players, "max": self.max_players, "peers": peers}).encode())

    # --- a guest

    def _connect(self, **kw):
        if self._address is None and self._relay is None:
            self._relay = self._fresh_relay()
        self._full_since = None
        self.connector = Connector(self.hub.base, self.code, "join", self._relay, lambda: self._knock(knock=1),
                                   version=self._version, address=self._address, **kw)

    def _heard(self, addr, theirs):
        """A HELO at a guest's socket: from player 0 (its link's, or its door's), or another guest's."""
        if theirs.get("knock") or theirs["sid"] == self._me.hello["sid"]:
            return None
        known = self.hub.wires.get(addr)
        if known is not None and known.via is not None and not theirs.get("door") and "seat" not in theirs:
            return known  # another guest, on our direct path
        if self.token is not None and theirs.get("room") != self.token:
            return None
        wire = self._me.transport.sock
        if theirs.get("door"):
            why = refusal(self._me.hello, theirs)
            self._refused = (why, theirs) if why else None
            if not why and self.connector and self.connector.state in ("waiting", "punching"):
                self.hub.base.probe(addr, TAG_HELLO, self._knock(knock=1))  # it reaches us: knock back there
            return None
        if "seat" not in theirs:
            return None
        if self._address and wire.addr is None and addr != self._address:
            return None  # joined by address: another room on this network isn't it
        if addr != wire.addr:
            if wire.addr and self._quiet(self._me) < QUIET_S:
                return None
            self.hub.bind(wire, addr)
        return wire

    def _door_says(self, addr, body):
        msg = _object(body)
        if msg and self.token in (None, msg.get("room")) and isinstance(msg.get("full"), list) and len(msg["full"]) == 2:
            now = self.hub.clock()
            if self._full_since is None or now - self._full_at > 3 * FULL_EVERY_S:
                self._full_since = now
            self._full_at = now
            c = self.connector
            if c and c.state in ("waiting", "punching") and now - self._full_since >= FULL_WAIT_S:
                c.reason = (f"The room is full ({msg['full'][0]} of {msg['full'][1]} players). "
                            "The host can raise Max players in the castle's settings.")
                c._done("failed")

    def _room_says(self, body):
        """Player 0: our seat, and who else is in."""
        msg = _object(body)
        if not msg or not isinstance(msg.get("peers"), dict):
            return
        seat = msg.get("seat")
        if type(seat) is not int or not 0 < seat < MAX_PLAYERS:
            return
        if seat != self.me:
            for n in [n for n in self.hosts if n]:
                self._drop(n, "our seat changed")
            self._note(f"we're player {seat}")
            self.me = self._me.rank = seat
            self.hosts[0] = self._me
        if type(msg.get("max")) is int:
            self.max_players = min(max(msg["max"], 2), MAX_PLAYERS)
        if self.connector and self.connector.state not in ("connected", "failed"):
            self.connector._done("connected")
            self._relay = None
        peers = {}
        for k, p in msg["peers"].items():
            if k.isdigit() and 0 < int(k) < MAX_PLAYERS and int(k) != seat and isinstance(p, dict) and isinstance(p.get("sid"), str):
                peers[int(k)] = p
        self.players = sorted([0, seat, *peers])
        for n in [n for n in self.hosts if n]:
            if n not in peers:
                self._drop(n, "they left")
            elif self.hosts[n].transport.sock.sid != peers[n]["sid"]:
                self._drop(n, "their game started again")
        for n, p in peers.items():
            if n not in self.hosts:
                wire = Wire(self.hub, n, sid=p["sid"], via=self._me.transport)
                self.hub.pairs[p["sid"]] = wire
                self.hosts[n] = self._make(self.partners.view(slot(seat, n)), self.hub.transport(wire), seat)
                self._note(f"player {n} is in")
            wire = self.hosts[n].transport.sock
            wire.cands, wire.predict = clean_cands(p.get("cands")), clean_predict(p.get("predict"))

    def _forwarded(self, n, raw):
        """Player 0 passes on what guest n sent."""
        host = self.hosts.get(n)
        if n and host is not None:
            host.transport.sock.inbox.append(raw)

    def _look_again(self):
        """Player 0 went quiet (its app closed, or its internet dropped): the room's code still finds it."""
        lost = self.me is not None and (self._me.partner_left or self._quiet(self._me) > AGAIN_S)
        if not lost:
            self._lost_at = None
            return
        now = self.hub.clock()
        if self._lost_at is None:
            self._lost_at = now
            self._note("player 0 is gone: looking for the room again")
            self._connect(**{**self._connect_kw, "timeout": AGAIN_FOR_S, "republish": AGAIN_REPUBLISH_S})

    _lost_at = None

    # --- both

    def tick(self, game_running=False):
        """Once a frame: every link's handshake, or its whole frame once the game runs."""
        self.running = game_running
        self.hub.pump()
        if self.me == 0:
            self.door.tick()
        elif self.connector.state not in ("connected", "failed"):
            self.connector.tick()
            self._me.hello.update(cands=self.connector.mine, predict=self.connector.predict)
        links = list(self.hosts.values())
        if self.me != 0 and self._me not in links:
            links.insert(0, self._me)
        if self.me == 0 and not links and game_running:
            self._me.after_frame()  # nobody's in: the game still gets its player and the castle's rules
        for host in links:
            if host.transport.sock.direct() or host.transport.sock.via is not None:
                host.after_frame() if game_running else host.handshake_tick()
        if self.me == 0:
            self._keep_seats()
            self._tell()
        else:
            self._look_again()
            self.hub.try_paths()

    def all_hosts(self):
        """Every Host the app's settings go to."""
        return [self._me] + [h for h in self.hosts.values() if h is not self._me]

    def main(self):
        """The Host whose status stands for the link's: a guest's to player 0, player 0's first guest's
        (or, with nobody in, the last one's: how it went)."""
        if self.me == 0 and self.hosts:
            return self.hosts[min(self.hosts)]
        return self.gone["host"] if self.me == 0 and self.gone else self._me

    def log_dump(self, seconds=60):
        """Every link's last `seconds` (Host.log_dump), and who came and went all along, newest last."""
        now = time.monotonic()
        out = [(round(now - t, 3), "room", what) for t, what in self.log]
        for n, h in self.hosts.items():
            path = "through player 0" if n in self.relayed() else "direct"
            out.append((0, "room", f"player {n}: {path}, {h.transport.stale} datagrams of an old session dropped"))
            out += [(t, way, f"player {n}: {what}") for t, way, what in h.log_dump(seconds)]
        return sorted(out, key=lambda e: -e[0])

    def relayed(self):
        """The players this game reaches only through player 0."""
        return sorted(n for n, h in self.hosts.items() if h.transport.sock.via is not None and not h.transport.sock.direct())

    def status(self):
        """The room as the app's lobby shows it: this game's number, who's in, and each partner's link
        (its HELO, ping, how it goes)."""
        out = {"me": self.me, "players": list(self.players), "max": self.max_players, "partners": {}, "relayed": self.relayed(),
               "gone": self.gone and {"n": self.gone["n"], "left": self.gone["left"]}}
        for n, h in self.hosts.items():
            out["partners"][n] = {**h.status(), "state": "connected" if h.partner_hello else "punching"}
        if self.me == 0:
            out["waiting"] = self.door.status()
        elif self.me is None:
            why, theirs = self._refused or (None, None)
            out["waiting"] = {**self.connector.status(), "mismatch": why, "partner_hello": theirs}
        return out

    def goodbye(self):
        for h in self.hosts.values():
            h.goodbye()


def _object(body):
    try:
        msg = json.loads(body)
    except ValueError:
        return None
    return msg if isinstance(msg, dict) else None


class UdpTransportStub(UdpTransport):
    """For player 0's own Host, which only holds the app's settings: it sends and hears nothing."""

    def __init__(self, hub):
        super().__init__(sock=Wire(hub, 0))
        self.clock = hub.clock
