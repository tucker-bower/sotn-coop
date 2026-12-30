"""Finding the partner over the internet, from a room code (design/M7b-netcode.md).

Both players are usually behind home routers that only let a packet in through a hole their
own PC opened by sending out first, to that same address. So:
1. Candidates: each side learns its own addresses: on the LAN, and as the internet sees it
   (STUN, asked from the game's own socket, because that's the hole that matters). Asking two
   STUN servers also tells whether the router gives a different port per destination
   ("symmetric"), which hole punching can't get through.
2. Rendezvous: both sides post their candidates to the room's relay topic (ntfy.sh: no
   account, no server of ours), and read the other side's.
3. Punching: both send HELO to every candidate of the other, ten times a second. The first
   HELO that comes back with the room's token is the partner (link/host.py accepts it), and
   from then on only that address is listened to. A symmetric router that hands out its ports
   in steps (seen in its two STUN answers) posts the step, and the partner also punches to the
   next ports it will give out (port prediction, issue 58).
   With IPv6 on both sides, its global address is a candidate too: no NAT, so punching only has
   to get through the firewalls.
4. On the same Wi-Fi, without the relay: both also broadcast HELO to the game's usual port
   (GAME_PORT, which every game tries first), so two games in one house find each other even
   when the relay or STUN can't be reached (a real device test, 2026-10-24).
The relay only ever sees the room's hashed topic and the two candidate lists."""

import hashlib
import json
import logging
import os
import re
import socket
import threading
import time
import urllib.request
from pathlib import Path

from . import tls
from .transport import TAG_HELLO

STUN_SERVERS = (("stun.l.google.com", 19302), ("stun.cloudflare.com", 3478))
STUN_WAIT_S = 1.5
PUNCH_EVERY_S = 0.1
REPUBLISH_S = 20.0
STUN_AGAIN_S = 20.0  # while waiting: keeps the router's hole open, and hears when our address changed (D251)
READ_RETRY_S, READ_RETRY_MAX_S = 2.0, 30.0   # reconnecting the relay's stream after an error, doubling
RETRY_S = 5.0   # republishing while the relay is failing (ntfy.sh allows one request per 5 s)
GAME_PORT = 47811  # the game's port when it's free (the launcher asks for it first), for the LAN broadcast
BROADCAST_EVERY_S = 0.5
log = logging.getLogger(__name__)
TIMEOUT_S = 300.0  # five minutes: the host reads the code out, the partner types it in (Tucker, 2026-10-22)
PREDICT_PORTS = 32   # ports punched past a symmetric router's last one (issue 58)
PREDICT_STEP_MAX = 16  # a bigger step between its two STUN answers: random ports, no prediction


# What to try when the two games can't reach each other (D123: Slippi's way, no relay).
FIXES = ("Either of you can fix it: turn on UPnP in your router's settings, or forward UDP port "
         f"{GAME_PORT} to your device, or use another network (not a phone hotspot).")


def room_topic(code):
    clean = re.sub(r"[\s\-_]", "", code.upper())
    return "sotn-coop-" + hashlib.sha256(f"sotn-coop-v2:{clean}".encode()).hexdigest()[:24]


def room_token(code):
    """Sent in HELO: proves a packet comes from someone who knows the room code."""
    clean = re.sub(r"[\s\-_]", "", code.upper())
    return hashlib.sha256(f"sotn-coop-token:{clean}".encode()).hexdigest()[:16]


def clean_cands(value, most=8):
    """[(ip, port)] from another player's message: nothing in it is trusted."""
    out = []
    for c in value if isinstance(value, list) else ():
        if (isinstance(c, (list, tuple)) and len(c) == 2 and isinstance(c[0], str) and len(c[0]) < 64
                and type(c[1]) is int and 0 < c[1] < 65536):
            out.append((c[0], c[1]))
    return out[:most]


def clean_predict(value):
    ok = (isinstance(value, (list, tuple)) and len(value) == 3 and isinstance(value[0], str)
          and all(type(v) is int for v in value[1:]) and 0 < value[1] < 65536 and 0 < value[2] <= PREDICT_STEP_MAX)
    return tuple(value) if ok else None


def predicted(predict):
    """The next ports a symmetric router will give out: (public ip, last port, step)."""
    if not predict:
        return []
    ip, last, step = predict
    return [(ip, last + step * k) for k in range(1, PREDICT_PORTS + 1) if last + step * k < 65536]


class NtfyRelay:
    """The rendezvous relay: ntfy.sh topics, public and account-free. Publishing and reading
    happen on background threads; poll() returns what has come in so far."""

    URL = "https://ntfy.sh"

    def __init__(self):
        self._tls = tls.context()  # the system's roots and certifi's (issue 351)
        self._msgs = {}
        self._subs = set()
        self._lock = threading.Lock()
        self._closed = False
        self.post_error = self.read_error = None  # the last failure, until a request works again
        self.why = None  # the last failure in plain words, for the player (tls.why)

    @property
    def error(self):
        """Why the relay can't be reached right now, or None."""
        return self.post_error or self.read_error

    def close(self):
        """Stops reading (the connector found the partner, or gave up)."""
        self._closed = True

    def publish(self, topic, msg):
        def post():
            try:
                req = urllib.request.Request(f"{self.URL}/{topic}", data=json.dumps(msg).encode(), method="POST")
                urllib.request.urlopen(req, timeout=5, context=self._tls).read()
                self.post_error = None
            except Exception as e:  # noqa: BLE001 - offline or blocked: the lobby says so, the connector retries
                self.post_error = repr(e)
                self.why = tls.why(e) or self.why
                log.warning("relay: posting failed: %r", e)
        threading.Thread(target=post, daemon=True).start()

    def poll(self, topic):
        if topic not in self._subs:
            self._subs.add(topic)
            self._msgs[topic] = []
            threading.Thread(target=self._stream, args=(topic,), daemon=True).start()
        with self._lock:
            return list(self._msgs[topic])

    def _stream(self, topic):
        """One long-lived streaming request (one, not one a second: ntfy.sh limits requests)."""
        since = "10m"
        wait = READ_RETRY_S
        while not self._closed:
            try:
                with urllib.request.urlopen(f"{self.URL}/{topic}/json?since={since}", timeout=60, context=self._tls) as resp:
                    self.read_error = None
                    wait = READ_RETRY_S
                    for line in resp:
                        if self._closed:
                            return
                        outer = json.loads(line)
                        if outer.get("event") == "message":
                            since = outer.get("id", since)
                            try:
                                msg = json.loads(outer.get("message", ""))
                            except ValueError:
                                continue
                            with self._lock:
                                self._msgs[topic].append(msg)
            except Exception as e:  # noqa: BLE001 - dropped or timed out: reconnect
                if not isinstance(e, TimeoutError):
                    self.read_error = repr(e)
                    self.why = tls.why(e) or self.why
                    log.warning("relay: reading failed: %r", e)
                    # backs off: retrying every 2 s spends ntfy.sh's per-IP budget, and its 429s
                    # would then keep the relay failing after the first hiccup (issue 351)
                    time.sleep(wait)
                    wait = min(wait * 2, READ_RETRY_MAX_S)
                else:
                    time.sleep(READ_RETRY_S)


class FileRelay:
    """The relay as a folder of topic files: for tests and for two games on one PC."""

    def __init__(self, folder):
        self.folder = str(folder)

    def _path(self, topic):
        p = Path(self.folder)
        p.mkdir(parents=True, exist_ok=True)
        return p / f"{topic}.jsonl"

    def publish(self, topic, msg):
        with open(self._path(topic), "a") as f:
            f.write(json.dumps(msg) + "\n")

    def poll(self, topic):
        try:
            return [json.loads(line) for line in self._path(topic).read_text().splitlines() if line]
        except (OSError, ValueError):
            return []


def default_relay():
    """ntfy.sh; or a folder, when COOP_RELAY_DIR says so (tests: two launchers on one PC)."""
    folder = os.environ.get("COOP_RELAY_DIR")
    return FileRelay(folder) if folder else NtfyRelay()


class Connector:
    """Run by the host every frame (tick) until the partner is found."""

    def __init__(self, transport, room, role, relay, hello, stun_servers=STUN_SERVERS,
                 lan_ip=None, timeout=TIMEOUT_S, resolve=True, version=None, portmap=None, address=None,
                 republish=REPUBLISH_S):
        """role: "host" or "join". hello: () -> the HELO payload to punch with. version: {"link":
        wire version, "app": the launcher's}, posted with the candidates, so that two different
        versions are told so at once, instead of waiting for packets that can't be understood.
        address: the host's (ip, port), typed instead of a code: no relay then, only punching there."""
        self.t, self.room, self.role, self.relay, self.hello = transport, room, role, relay, hello
        self.address = tuple(address) if address else None
        self.topic = room_topic(room or "")
        self.republish = republish
        self.lan_ip = lan_ip
        self.timeout = timeout
        self.version = version or {}
        self.state = "starting"
        self.reason = None
        self.nonce = transport.clock()  # (read by versions before 1.5.17; now the relay's order says which is newest)
        self.id = os.urandom(4).hex()  # this side's id on the relay
        self.mine, self.theirs = [], []
        self.their_nat = None
        self.nat = None
        self.predict = self.their_predict = None  # (public ip, last port, step): a symmetric router's next ports
        self._t0 = None
        self._stun_sent = self._stun_first = None
        self._known = []
        self._published = None
        self._punched = 0.0
        self._broadcast_at = None
        self._broadcasts = []
        self._servers = list(stun_servers)
        # M14 step 3: ask the router to open the game's port (UPnP, NAT-PMP), in the background;
        # portmap(port) -> (public ip, port) or None (tests: link/natsim's routers)
        self.mapped = None
        self._mapping = None
        if portmap is None and not os.environ.get("COOP_NO_PORTMAP"):
            from .portmap import map_port
            portmap = lambda port: map_port(port, lan_ip=lan_ip)  # noqa: E731
        self._portmap, self._mapped_at = portmap, None
        self._map_port()
        self._resolved = None
        if resolve:
            threading.Thread(target=self._resolve_servers, daemon=True).start()
        else:
            self._resolved = self._servers

    def _map_port(self):
        if self._portmap is None:
            return
        self._mapped_at = self.t.clock()
        self._mapping = threading.Thread(
            target=lambda: setattr(self, "mapped", self._portmap(self.t.port) or self.mapped), daemon=True)
        self._mapping.start()

    def _resolve_servers(self):
        out = []
        for host, port in self._servers:
            try:
                out.append((socket.gethostbyname(host), port))
            except OSError:
                pass
        self._resolved = out

    def status(self):
        left = None if self._t0 is None or self.timeout == float("inf") else max(0, int(self.timeout - (self.t.clock() - self._t0)))
        return {"state": self.state, "reason": self.reason, "nat": self.nat, "their_nat": self.their_nat,
                "mapped": self.mapped,
                "mine": self.mine, "theirs": self.theirs, "left_s": left,
                "relay_error": getattr(self.relay, "error", None)}

    def _done(self, state):
        self.state = state
        close = getattr(self.relay, "close", None)
        if close:
            close()
        return state

    def tick(self):
        if self.state in ("connected", "failed"):
            return self.state
        now = self.t.clock()
        if self._t0 is None:
            self._t0 = now
        if self.t.peer is not None and self.t.peer_confirmed:
            log.info("connect %s: connected to %s after %.1f s", self.role, self.t.peer, now - self._t0)
            return self._done("connected")
        self._gather(now)
        self._publish(now)  # first: a partner on another version learns it from this, whatever we read
        self._read_relay(now)
        if self.state == "failed":
            return self.state
        self._punch(now)
        self._broadcast(now)
        if now - self._t0 > self.timeout:
            self.reason = self._why()
            self._done("failed")
            log.warning("connect %s: gave up (%s): %s", self.role, self.state, self.reason)
        return self.state

    def _public(self):
        return sorted(set(self.t.stun_results.values()))

    def _gather(self, now):
        """This side's addresses (candidates): the LAN's, the internet's (STUN), the router's (UPnP)."""
        if self._resolved is not None and (self._stun_sent is None or now - self._stun_sent > STUN_AGAIN_S):
            for server in self._resolved:
                self.t.stun_request(server)
            if self._stun_sent is None:
                self._stun_first = now
            self._stun_sent = now
        if self.state == "starting":
            got = self.t.stun_results
            done = self._stun_sent is not None and (len(got) >= len(self._resolved or ()) or now - self._stun_first > STUN_WAIT_S)
            if done or now - self._t0 > STUN_WAIT_S * 2:
                self._candidates()
                self.state = "waiting"
                log.info("connect %s: my addresses %s (router: %s); waiting for the partner on the relay",
                         self.role, self.mine, self.nat)
        elif self._public() != self._known:  # STUN answered late, or our address changed: posted again
            self._candidates()
            self._published = None
            log.info("connect %s: my addresses are now %s (router: %s)", self.role, self.mine, self.nat)
        # the router opened our port: that address first, and posted again
        if self.mapped and self.state != "starting" and list(self.mapped) not in self.mine:
            self.mine.insert(0, list(self.mapped))
            self._published = None
            log.info("connect %s: the router opened %s for us", self.role, self.mapped)

    def _candidates(self):
        public = self._known = self._public()
        self.nat = "none" if not public else ("symmetric" if len({p for _, p in public}) > 1 else "cone")
        ports = sorted(p for _, p in public)
        self.predict = None
        if self.nat == "symmetric" and len({ip for ip, _ in public}) == 1 and 0 < ports[-1] - ports[0] <= PREDICT_STEP_MAX:
            self.predict = (public[0][0], ports[-1], ports[-1] - ports[0])
        ip = self.lan_ip or self.t.sock.getsockname()[0]
        if ip in ("0.0.0.0", ""):  # listening everywhere: the address the LAN knows us by
            from .rendezvous import local_ip
            ip = local_ip()
        lan = (ip, self.t.port)
        self.mine = [list(lan)] + [list(p) for p in public if p != lan]
        if getattr(self.t, "sock6", None) is not None:  # IPv6: no router to get through, only a firewall (issue 58)
            from .rendezvous import global_ip6
            ip6 = global_ip6()
            if ip6:
                self.mine.append([ip6, self.t.port])
        # the LAN broadcast: everywhere on this network, and this /24's own broadcast address
        # (some routers don't pass 255.255.255.255 between Wi-Fi and wired)
        self._broadcasts = [] if self.address else [("255.255.255.255", GAME_PORT), (ip.rsplit(".", 1)[0] + ".255", GAME_PORT)]
        try:
            self.t.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            self._broadcasts = []

    def _publish(self, now):
        if self.state not in ("waiting", "punching") or self.address:
            return
        every = RETRY_S if getattr(self.relay, "post_error", None) else self.republish
        if self._published is None or now - self._published > every:
            msg = {"role": self.role, "nonce": self.nonce, "cands": self.mine,
                   "nat": self.nat, "token": room_token(self.room), "ver": self.version, "id": self.id}
            if self.predict:
                msg["predict"] = list(self.predict)
            self.relay.publish(self.topic, msg)
            self._published = now

    def _posted(self, role):
        """The other side's messages for this room, oldest first (the relay's order)."""
        token = room_token(self.room)
        return [m for m in self.relay.poll(self.topic)
                if isinstance(m, dict) and m.get("role") == role and m.get("token") == token]

    def _read_relay(self, now):
        if self.state not in ("waiting", "punching"):
            return
        if self.address:
            self.theirs, self.state = [self.address], "punching"
            return
        msgs = self._posted("join" if self.role == "host" else "host")
        if not msgs:
            return
        # The last one posted. (Until 1.5.17 it was the highest "nonce", which is how long that PC has
        # been on: someone who had given up, on a PC on for longer, kept everyone after them out.)
        newest = msgs[-1]
        theirs = newest.get("ver") or {}  # none: a version from before 0.9.0
        if self.version.get("link") is not None and theirs.get("link") != self.version["link"]:
            self._done("failed")
            log.warning("connect %s: partner's version %s, mine %s", self.role, theirs, self.version)
            self.reason = (f"Your partner has {'SOTN Co-op ' + str(theirs['app']) if theirs.get('app') else 'an older SOTN Co-op'}, "
                           f"and you have {self.version.get('app') or 'another version'}. Both of you need the "
                           "same version: whoever has the older one, install the newer one, then try again.")
            return
        cands, pred = clean_cands(newest.get("cands")), clean_predict(newest.get("predict"))
        self.their_predict = pred
        if cands != self.theirs:
            self.theirs, self.their_nat = cands, newest.get("nat")
            log.info("connect %s: partner's addresses %s (router: %s, version %s); punching",
                     self.role, cands, self.their_nat, theirs.get("app"))
        self.state = "punching"

    def _punch(self, now):
        if self.state == "punching" and now - self._punched >= PUNCH_EVERY_S:
            self._punched = now
            for c in self.theirs + self._predicted():
                self.t.probe(c, TAG_HELLO, self.hello())

    def _broadcast(self, now):
        """The LAN broadcast (needs no relay)."""
        if self._broadcasts and (self._broadcast_at is None or now - self._broadcast_at >= BROADCAST_EVERY_S):
            self._broadcast_at = now
            for c in self._broadcasts:
                self.t.probe(c, TAG_HELLO, self.hello())

    def _predicted(self):
        """Where a symmetric partner's router will put its next ports: punching there opens our
        own router to them, so its first packet from a new port gets in."""
        return [] if self.nat == "symmetric" else predicted(self.their_predict)

    def _why(self):
        if self.address:
            return (f"No answer from {self.address[0]}:{self.address[1]}. Check the address, that your partner is "
                    f"hosting, and that UDP port {self.address[1]} is forwarded to their device.")
        if not self.theirs and getattr(self.relay, "error", None):
            cause = getattr(self.relay, "why", None)
            return ("Couldn't reach the room-code server (ntfy.sh)"
                    + (f": {cause}" if cause else "") + ". So your partner's game couldn't be "
                    "found. Check this device's internet connection. On the same Wi-Fi, ask your "
                    "partner to host: Join takes the address its pause menu and Help › About show (ip:port).")
        if not self.theirs:
            return ("Your partner's game never showed up for this room code. Check the code, and that "
                    "both of you are online.")
        if "symmetric" in (self.nat, self.their_nat):
            who = "Your" if self.nat == "symmetric" else "Your partner's"
            return (f"{who} internet connection gives every connection a different port (a phone "
                    "hotspot or some ISPs do this), so the two games can't reach each other directly. "
                    f"{FIXES} (Help ▸ Online troubleshooting.)")
        return ("Both games found each other but no packets got through: a firewall or router may be "
                "blocking the game. Allow SOTN Co-op through Windows Firewall when asked. "
                f"{FIXES} (Help ▸ Online troubleshooting.)")


HOST_REPUBLISH_S = 300.0  # a joiner reads the topic's last 10 minutes (NtfyRelay); ntfy.sh allows 250 a day (#423)
KNOCK_S = 60.0            # a joiner posts again every 20 s while it tries: this long after its last, it's gone
REMAP_S = 3600.0          # the router's port lease (link/portmap.py LEASE_S) is renewed at half its time


class Door(Connector):
    """The host's side for a whole session (D251): it's never "connected" and never gives up. It keeps
    this game's addresses fresh on the relay and punches towards everyone who posts there, all at once,
    until they're seated (seated(id) -> bool). Who comes in is link/mesh.py's Room's to say."""

    def __init__(self, transport, room, relay, hello, seated=lambda rid: False, **kw):
        kw.setdefault("republish", HOST_REPUBLISH_S)
        super().__init__(transport, room, "host", relay, hello, **kw)
        self.timeout = float("inf")
        self.seated = seated
        self.knocks = {}   # joiner's id -> {"cands", "predict", "until"}
        self.notice = None  # someone who can't come in, in words
        self._read = 0

    def status(self):
        return {**super().status(), "left_s": None, "notice": self.notice}

    def _read_relay(self, now):
        if self.state != "waiting":
            return
        msgs = self._posted("join")
        for m in msgs[self._read:]:
            rid, ver = m.get("id"), m.get("ver") if isinstance(m.get("ver"), dict) else {}
            if not isinstance(rid, str):
                continue
            if self.version.get("link") is not None and ver.get("link") != self.version["link"]:
                # it reads our version in our own message, and says so to its player
                self.notice = f"Someone with SOTN Co-op {ver.get('app') or '(an older version)'} tried to join."
                log.warning("door: a joiner has version %s, ours is %s", ver, self.version)
            elif rid not in self.knocks:
                log.info("door: a joiner at %s (router: %s)", m.get("cands"), m.get("nat"))
                if self._published is not None and now - self._published > RETRY_S:
                    self._published = None  # our addresses again: ours may have been missed
            self.knocks[rid] = {"cands": clean_cands(m.get("cands")), "predict": clean_predict(m.get("predict")),
                                "until": now + KNOCK_S}
        self._read = len(msgs)
        for rid in [r for r, k in self.knocks.items() if now > k["until"]]:
            del self.knocks[rid]

    def _punch(self, now):
        if now - self._punched < PUNCH_EVERY_S:
            return
        self._punched = now
        if self._mapped_at is not None and now - self._mapped_at > REMAP_S:
            self._map_port()
        for rid, k in self.knocks.items():
            if self.seated(rid):
                continue
            for c in k["cands"] + ([] if self.nat == "symmetric" else predicted(k["predict"])):
                self.t.probe(c, TAG_HELLO, self.hello())
