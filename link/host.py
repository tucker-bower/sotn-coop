"""One host per game. Call after_frame() once per emulated frame, while the emulator is paused."""

import base64
import collections
import json
import zlib
import os
import struct
import time

from .mailbox import (CHAR_BLOB_ADDR, EVENT_SIZE, FAMILIAR_SIZE, N_PRIMS, PRIM_SIZE, ROLE_AUTHORITY, ROOM_EVENTS, WEAPON_SIZE,
                      Presence)
from .portraits import PORTRAIT_ADDR
from .playout import Playout
from .rollback import PadHistory, inputs_payload, read_inputs
from .transport import (TAG_ACK, TAG_BYE, TAG_HITS, TAG_INPT, TAG_SUGG, TAG_PRIM, TAG_SPRT, TAG_CACK, TAG_CTRL, TAG_EVENTS, TAG_HELLO, TAG_PRESENCE, TAG_SNAP,
                        WIRE_VERSION, ReliableChannel, ReliableMessages, inflate)

HELLO_EVERY = 60  # frames
STATUS_EVERY = 10  # frames: the most often this player's status is sent (M13)


def _presence(payload):
    """A partner's presence, and its buttons after it (M13; 0 from an older partner)."""
    p = Presence.unpack(payload)
    if len(payload) >= Presence.SIZE + 2:
        p.pad = struct.unpack_from("<H", payload, Presence.SIZE)[0]
    return p


def session_of(a, b):
    """The id of a link between two runs of a host (their sids): the same on both ends, never 0."""
    return zlib.crc32("".join(sorted((str(a), str(b)))).encode()) or 1


def refusal(mine, theirs):
    """Why a partner with this HELO can't play with ours, in words, or None."""
    if theirs.get("link") != mine["link"]:
        return (f"Your partner's co-op version is different (link {theirs.get('link')}, "
                f"yours {mine['link']}): both need the same version.")
    if theirs.get("mod") != mine.get("mod"):
        ours, other = mine.get("mod"), theirs.get("mod")
        # (a game disc in words: launcher/library.py describe. Both must be on the same one)
        return ("Your partner plays on another disc: " + other + ". Make the same one in Discs & mods, "
                "or ask them to switch to Co-op (no mods)." if other and not ours else
                "You play on " + ours + ", and your partner doesn't. Both need the same disc: switch to "
                "Co-op (no mods) in Discs & mods, or give them yours." if ours and not other else
                f"Your partner's disc is {other}, and yours is {ours}. Both need the same one (Discs & mods).")
    if theirs.get("patch") and mine["patch"] and theirs["patch"] != mine["patch"]:
        return "Your partner's co-op disc is a different version: both need the same."
    return None


class Host:
    def __init__(self, mailbox, transport, rank=0, patch_crc=None, playout=False):
        """rank: 0 or 1, distinct per game; breaks shared-room authority ties (design/M4).
        patch_crc: the co-op disc's (the patch's target CRC32): partners must match.
        playout: play the partner's state back at an even pace (link/playout.py): online, where
        the network bunches it up. Two games on one PC don't need it."""
        self.mailbox, self.transport, self.rank = mailbox, transport, rank
        self._snap_sent = 0
        self._snap_seq = 0
        self.events = ReliableChannel(transport, EVENT_SIZE)
        self.ctrl = ReliableMessages(transport)
        self._ctrl_inbox = []  # decoded JSON control messages (online joint saves)
        self._inbox = []       # partner events the game's in ring had no room for yet
        self._latest_seq = 0
        self.sent = self.received = 0
        # The last minute of link traffic, for bug reports (F9): (time, way, what)
        self.log = collections.deque(maxlen=20000)
        # The handshake (docs/link-protocol.md): a partner with another link version or another
        # co-op disc is refused, and nothing is relayed (the games play on alone).
        # sid: this run of the host. A partner whose sid changes restarted: start afresh with it.
        self.hello = {"link": WIRE_VERSION, "patch": patch_crc, "sid": os.urandom(4).hex()}
        self.partner_hello = None
        self.playout = Playout() if playout else None
        self.pads = PadHistory()  # the partner's buttons by frame, for its body's rollback
        self.rollback = True      # tests turn it off to measure without it
        self.extrapolate = True   # a guest's copies moved on to now (#292); tests turn it off
        self.suggestions = True   # send this player's buttons ahead of its frames (SUGG); tests turn it off
        self._inputs = collections.deque(maxlen=8)  # this player's last frames' (buttons, HP), for INPT
        self._raw = None          # the buttons the app gave the frame now running (PlayStation bits)
        self._said = None         # the newest buttons the partner heard from us, real or suggested
        self._drives = False      # last frame, the app's buttons were the player's (not a menu's, a scene's)
        self._roll_written = None
        self.restarts = 0
        self.connector = None  # finding the partner from a room code (link/connect.py)
        self.mismatch = None  # why the partner was refused, in words
        self.partner_left = False  # the partner said goodbye (its app closed or went back to its menu)
        self._sprites_sent, self._sprites_seq = False, 0  # sprites.c (M12)
        self._prims_sent, self._prims_seq = False, 0
        self._hits_sent, self._hits_seq = False, 0
        self._weapons_sent = [None, None]  # each hand's weapon copy last sent (module/weapons.c)
        self._familiar_sent = None  # the familiar copy last sent (module/familiar.c)
        self._status_sent, self._status_at = None, -STATUS_EVERY  # M13: this player's status, for the partner's body
        self._frames = 0
        self._sent_was = 0  # the transport's bytes sent, a second ago (the log's KB/s)
        self.character, self.options = 0, 0  # this game's player (design/M8): CHAR_*, OPT_*
        self.blob = None  # a character's CharBlob for this game's 8MB RAM (launcher/characters.py)
        self.portraits = None
        self.rule_words = None  # the castle's rules, for the mailbox: None until a launcher sets them
        self.takes_address = False  # a room's door let in a partner who typed our ip:port (link/mesh.py)

    def set_player(self, character=None, options=None, blob=None):
        """This game's player: CHAR_* (the game switches at its next load) and OPT_* settings.
        Written into the game every frame, so loading a savestate can't undo them. blob: Maria's
        overlay and voice (every game where someone plays her gets it: the partner's puppet
        draws from it too); rewritten whenever the game's copy isn't there."""
        if character is not None:
            self.character = character
        if options is not None:
            self.options = options
        # Into the game now too, not only after its next frame: the launcher's Continue sends the
        # joint save's load right after this, and the game picks its player as that load starts.
        # Waiting a frame continued solo and online castles as Alucard (0.16.0).
        if self.mailbox.ready():
            self.mailbox.set_character(self.character)
            self.mailbox.set_options(self.options)
        if blob is not None:
            self.blob = blob
            self._put_blob()

    def set_portraits(self, data):
        """Richter's and Maria's pause menu pictures (link/portraits.py)."""
        self.portraits = data
        self._put_blob()

    def _put_blob(self):
        adapter = self.mailbox.adapter
        if self.blob and adapter.read_bytes(CHAR_BLOB_ADDR, 32) != self.blob[:32]:
            adapter.write_bytes(CHAR_BLOB_ADDR, self.blob)
        if self.portraits and adapter.read_bytes(PORTRAIT_ADDR, 4) != self.portraits[:4]:
            adapter.write_bytes(PORTRAIT_ADDR, self.portraits)

    def _note(self, way, what):
        self.log.append((time.monotonic(), way, what))

    def log_dump(self, seconds=60):
        """The last `seconds` of link traffic: [(seconds ago, "out"/"in", what)]."""
        now = time.monotonic()
        return [(round(now - t, 3), way, what) for t, way, what in self.log if now - t <= seconds]

    def set_hello(self, patch_crc=None, link_version=None):
        if patch_crc is not None:
            self.hello["patch"] = patch_crc
        if link_version is not None:
            self.hello["link"] = link_version
        return self.hello

    def set_castle(self, meta):
        """The castle this host plays (design/M11: {"id", "name", "created"}), told to the
        partner in every HELO: the joiner keeps a copy of it."""
        self.hello["castle"] = meta
        return True

    def set_player_id(self, pid):
        """3+ players (M17): this player's lasting id, so a castle gives them back their own slot."""
        self.hello["pid"] = pid

    def set_choice(self, character):
        """The lobby: whom this player has picked so far (CHAR_*), or None while nobody has joined
        there. Told in every HELO ("who"), with whether they're in the game yet: the other players'
        lobbies show it. Once the game runs, it's the character they play (after_frame)."""
        self.hello["who"] = {"char": character, "playing": False}

    def set_mod(self, mod):
        """The randomizer seed this game's disc was made from, in words ("seed abc · casual
        (26.07.13)"), or None for the plain co-op disc (design/M20-randomizer.md). Told in every
        HELO, so a partner on another seed hears which one, not just "a different disc"."""
        self.hello["mod"] = mod
        return True

    def set_fresh(self, fresh):
        """A new castle: the joiner starts its game too, past the title screen."""
        self.hello["fresh"] = bool(fresh)

    def set_rules(self, words, rules=None):
        """The castle's rules (D162). words: launcher/rules.py's encode(), written into the game
        every frame, so loading a savestate can't undo them. rules: the host's, told to the
        partner in every HELO, so a change reaches the joiner within a second."""
        self.rule_words = tuple(words)
        if rules is not None:
            self.hello["rules"] = rules
        return True

    def _room_partner(self, authority=False):
        """M17, a game with several partners (mailbox.Partners): this host's partner is in this
        game's room (and runs it, with authority). With one partner: always (two players as before)."""
        if not hasattr(self.mailbox, "k"):
            return True
        theirs, mine = self.mailbox.partner_presence(), self.mailbox.self_presence()
        return theirs.room == mine.room and (not authority or theirs.role == ROLE_AUTHORITY)

    def start_connect(self, room, role, relay=None, **kw):
        """Find the partner for a room code (role "host" or "join"): link/connect.py."""
        from .connect import Connector, default_relay, room_token
        self.hello["room"] = room_token(room)
        self.transport.learn_peer = True
        version = {"link": self.hello.get("link"), "app": kw.pop("app", None)}
        self.connector = Connector(self.transport, room, role, relay or default_relay(), self._hello_bytes,
                                   version=version, **kw)
        return True

    def connect_status(self):
        return self.connector.status() if self.connector else None

    def before_frame(self, pad):
        """The app's buttons for the frame about to run (PlayStation bits), before it runs: a
        suggestion to the partner if they're new (link/rollback.py)."""
        self._raw = pad & 0xFFFF
        self.suggest(pad)

    def suggest(self, pad):
        """The player's buttons changed while the app waits for the next frame: said at once, for that
        frame (Slippi's input suggestions). Only while the buttons are what moves the player."""
        pad &= 0xFFFF
        if not (self.suggestions and self._drives and self.partner_hello) or pad == self._said:
            return
        self._said = pad
        self.transport.send(TAG_SUGG, struct.pack("<IH", (self.transport.frame + 1) & 0xFFFFFFFF, pad))

    def set_suggestions(self, on=True):
        self.suggestions = on
        return True

    def set_rollback(self, on=True):
        self.rollback = on
        return True

    def set_extrapolate(self, on=True):
        self.extrapolate = on
        return True

    def set_playout(self, on=True):
        self.playout = Playout() if on else None
        return True

    def _partner_restarted(self):
        """The partner's host is a new one (it restarted): numbering starts again both ways."""
        self.restarts += 1
        self.partner_left = False  # back again
        self._sprites_seq = self._prims_seq = self._hits_seq = 0
        self._weapons_sent = [None, None]
        self._familiar_sent = None
        self._status_sent = None
        self.events = ReliableChannel(self.transport, EVENT_SIZE)
        self.ctrl = ReliableMessages(self.transport)
        self._inbox = []
        self._latest_seq = self._snap_seq = 0
        self.transport.reset_partner()
        if self.playout:
            self.playout.reset()
        self.pads.reset()

    def _write_roll(self, now):
        """Online: the partner's buttons by frame, and the frame it's at now, for its body
        (link/rollback.py). Otherwise none: the body runs on the presence's buttons."""
        roll = None
        if self.playout and self.rollback:
            srtt = self.transport.rtt.srtt
            at = self.playout.partner_now(now, (srtt or 0) / 2)
            if at is not None:
                roll = self.pads.roll(at, self.playout.played)
        if roll is not None or self._roll_written is not None:
            self.mailbox.write_roll(roll)
        self._roll_written = roll

    def _write_snap_clock(self, now):
        at = None
        if self.playout and self.extrapolate:
            srtt = self.transport.rtt.srtt
            at = self.playout.partner_now(now, (srtt or 0) / 2)
        if at is None or self.playout.snap_played < 0:
            self.mailbox.write_snap_clock(0, 0)
        else:
            self.mailbox.write_snap_clock(max(1, self.playout.snap_played), max(1, int(at)))

    def status(self):
        """Connection and handshake status for the launcher UI and tests."""
        age = None if self.transport.last_rx_time is None else round(self.transport.clock() - self.transport.last_rx_time, 2)
        return {
            **self.transport.quality(),
            "playout": self.playout.stats() if self.playout else None,
            "restarts": self.restarts,
            "rank": self.rank,
            "peer": self.transport.peer,
            "partner_hello": self.partner_hello,
            "mismatch": self.mismatch,
            "partner_left": self.partner_left,
            "rx_age": age,
            "sent": self.sent,
            "received": self.received,
            "bytes_sent": self.transport.bytes_sent,
        }

    def send_control(self, msg):
        """Sends a reliable control/save JSON dict to the partner host (online joint saves)."""
        self.ctrl.send(json.dumps(msg).encode())
        self._note("out", f"ctrl {msg.get('op')}")

    def _send_weapons(self):
        """A hand's weapon copy (overlay, tile sheet, palettes: module/weapons.c), once per new
        copy, so the partner can draw its swings. Reliable: it's sent rarely, and a lost one would
        leave the swings undrawn."""
        if not self.partner_hello:
            return
        for hand in (0, 1):
            ok, seq = self.mailbox.self_weapon_seq(hand)
            if ok and seq != self._weapons_sent[hand]:
                self._weapons_sent[hand] = seq
                blob = zlib.compress(self.mailbox.self_weapon(hand), 6)
                self.send_control({"op": "weapon", "hand": hand, "data": base64.b64encode(blob).decode("ascii")})

    def _send_familiar(self):
        """This player's familiar (overlay, tile sheet, palettes: module/familiar.c), once per new
        copy, for the partner to draw it. Reliable, as the weapons."""
        if not self.partner_hello:
            return
        ok, seq = self.mailbox.self_familiar_seq()
        if ok and seq != self._familiar_sent:
            self._familiar_sent = seq
            blob = zlib.compress(self.mailbox.self_familiar(), 6)
            self.send_control({"op": "familiar", "data": base64.b64encode(blob).decode("ascii")})

    def _take_familiar(self, msg):
        try:
            blob = inflate(base64.b64decode(msg["data"]), FAMILIAR_SIZE)
        except (KeyError, TypeError, ValueError):
            return
        if blob is not None:
            self.mailbox.write_partner_familiar(blob)

    def _send_status(self):
        """This player's status (stats, level, equipment: M13's partner body, module/partner.c)
        when it changes, at most every STATUS_EVERY frames. Reliable: the last one must arrive."""
        if not self.partner_hello or self._frames - self._status_at < STATUS_EVERY:
            return
        blob = self.mailbox.self_status()
        if blob != self._status_sent:
            self._status_sent, self._status_at = blob, self._frames
            self.send_control({"op": "status", "data": base64.b64encode(blob).decode("ascii")})

    def _take_weapon(self, msg):
        try:
            hand, blob = int(msg["hand"]) & 1, inflate(base64.b64decode(msg["data"]), WEAPON_SIZE)
        except (KeyError, TypeError, ValueError):
            return
        if blob is not None:
            self.mailbox.write_partner_weapon(hand, blob)

    def goodbye(self):
        """Tells the partner this game is leaving, so it can say so at once instead of waiting
        for silence (playtest 2026-10-25). Unacknowledged: sent a few times, as the app is closing."""
        if self.partner_hello and not self.mismatch:
            for _ in range(3):
                self.transport.send(TAG_BYE, json.dumps({"sid": self.hello["sid"]}).encode())
            self._note("out", "bye")

    def _check_bye(self, payload):
        try:
            sid = json.loads(payload).get("sid")
        except (ValueError, AttributeError):
            return
        if self.partner_hello and sid == self.partner_hello.get("sid") and not self.partner_left:
            self.partner_left = True
            self._note("in", "bye")

    def take_control(self):
        """Returns and clears received control/save JSON dicts."""
        out = list(self._ctrl_inbox)
        self._ctrl_inbox.clear()
        return out

    def _check_hello(self, payload, addr=None):
        try:
            theirs = json.loads(payload)
        except ValueError:
            return
        # Anyone on the network can send a HELO (it's how a partner is found), so nothing in it is
        # trusted: not an object, or a field of the wrong kind, and it's dropped (link/test_malformed.py)
        if not isinstance(theirs, dict) or not all(
                isinstance(theirs.get(k), kind) for k, kind in
                (("sid", (str, type(None))), ("room", (str, type(None))), ("mod", (str, type(None))),
                 ("link", (int, type(None))), ("patch", (int, str, type(None))))):
            return
        if self.hello.get("room") and theirs.get("room") != self.hello["room"]:
            # Someone in another room: not our partner. No room at all is a partner who typed our
            # ip:port (the fallback when room codes can't connect: design/M7b, M9), so only a host
            # takes one: a joiner with a room code would take any game on the network that answers
            # its LAN broadcast (an ip:port game in the same house; the harness's games, D100).
            hosting = self.takes_address or (self.connector and self.connector.role == "host")
            if theirs.get("room") is not None or not hosting:
                return
        if theirs.get("sid") == self.hello["sid"]:
            return  # our own HELO, come back to us (a candidate that was this PC, or a LAN broadcast)
        if (not self.hello.get("room") and theirs.get("room") and self.transport.peer
                and addr is not None and tuple(addr) != tuple(self.transport.peer)):
            return  # joined by ip:port: another room's LAN broadcast (link/connect.py) isn't our partner
        clock = theirs.pop("clock", None)
        if isinstance(clock, list) and len(clock) == 3 and all(type(c) is int and c >= 0 for c in clock):
            self.transport.clock_heard(*clock)
        if addr is not None and self.transport.learn_peer:
            self.transport.accept_peer(addr)
        fresh = not self.partner_hello or theirs.get("sid") != self.partner_hello.get("sid")
        if self.partner_hello and fresh:
            self._partner_restarted()
        self.partner_hello = theirs
        self.mismatch = refusal(self.hello, theirs)
        if fresh:  # a new run of its host: its own session, and it must know ours before it takes our state
            self.transport.session = session_of(self.hello["sid"], theirs.get("sid"))
            self.transport.send(TAG_HELLO, self._hello_bytes())

    def _hello_bytes(self):
        """HELO, with the clock stamps that measure the round trip before the games run."""
        return json.dumps(dict(self.hello, clock=list(self.transport.clock_stamp()))).encode()

    def handshake_tick(self):
        """Exchanges HELO before emulation starts (online connection lobby)."""
        if self._frames % 15 == 0:
            self.transport.send(TAG_HELLO, self._hello_bytes())
        self._frames += 1
        if self.connector:
            self.connector.tick()
        self._handshake_only()
        return self.status()

    def _handshake_only(self):
        """Hears HELO and BYE and drops the rest: before the game runs, and while the partner is refused."""
        for tag, _, _, payload, addr in self.transport.receive():
            if tag == TAG_HELLO:
                self._check_hello(payload, addr)
            elif tag == TAG_BYE:
                self._check_bye(payload)

    def after_frame(self):
        self.transport.frame += 1
        self._put_blob()
        self.hello["who"] = {"char": self.character, "playing": True}
        if self.connector and self.connector.state not in ("connected", "failed"):
            self.connector.tick()
        if self._frames % HELLO_EVERY == 0:
            self.transport.send(TAG_HELLO, self._hello_bytes())
        if self._frames % 60 == 0 and self.transport.peer is not None:  # F9 reports: where the lag comes from
            q = self.transport.quality()
            sent = self.transport.bytes_sent
            self._note("net", f"rtt {q['rtt_ms']} ms (var {q['rtt_var_ms']}), loss {q['loss_pct']}%, "
                              f"held back {self.playout.stats()['delay_ms'] if self.playout else 0} ms, "
                              f"late {self.playout.late if self.playout else 0}, "
                              f"sent {(sent - self._sent_was) // 1024} KB/s")
            self._sent_was = sent
        self._frames += 1
        # The game is booting: only the handshake (and the ping). The partner is refused: still
        # say hello (it may update), relay nothing.
        if not self.mailbox.ready() or self.mismatch:
            self._handshake_only()
            return
        self.mailbox.set_rank(self.rank)
        self.mailbox.set_character(self.character)
        self.mailbox.set_options(self.options)
        if self.rule_words is not None:
            self.mailbox.set_rules(*self.rule_words)
        me = self.mailbox.self_presence()
        self.transport.send(TAG_PRESENCE, me.pack() + struct.pack("<H", me.pad & 0xFFFF))
        self._inputs.append((me.pad & 0xFFFF, self.mailbox.self_hp()))
        self.transport.send(TAG_INPT, inputs_payload(list(self._inputs)))
        self._drives = self._raw is not None and (me.pad & 0xFFFF) == self._raw
        self._said = me.pad & 0xFFFF
        sprites = self.mailbox.self_sprites()
        if sprites or self._sprites_sent:  # one empty message after the last, to clear them
            self.transport.send(TAG_SPRT, sprites)
        self._sprites_sent = bool(sprites)
        prims = self.mailbox.self_prims()
        if prims or self._prims_sent:
            self.transport.send(TAG_PRIM, zlib.compress(prims, 1))
        self._prims_sent = bool(prims)
        hits = self.mailbox.self_hits()
        if hits or self._hits_sent:
            self.transport.send(TAG_HITS, hits)
        self._hits_sent = bool(hits)
        self._send_weapons()
        self._send_familiar()
        self._send_status()
        seq, snap = self.mailbox.snapshot_out()
        if seq != self._snap_sent:
            self._snap_sent = seq
            self.transport.send(TAG_SNAP, snap)
            self._note("out", f"snapshot {seq} ({len(snap)} bytes)")
        self.sent += 1
        mine = self.mailbox.take_events()
        self.events.queue(mine)
        for ev in mine:
            self._note("out", "event %d a=%#x b=%#x" % struct.unpack("<BxHI", ev[:8]))

        latest, reliable, ctrl_dgrams, snap, sprites, prims_in, hits_in = None, [], [], None, None, None, None
        now = self.transport.clock()
        for dgram in self.transport.receive():
            tag, seq, frame, payload, addr = dgram
            if tag == TAG_PRESENCE:
                if self.playout:
                    pres = _presence(payload)
                    self.playout.push_presence(now, frame, pres)
                    self.pads.spot(frame, pres.x, pres.y)  # its inputs come in INPT, with its HP
                elif seq > self._latest_seq:  # UDP may reorder: keep the newest
                    self._latest_seq, latest = seq, _presence(payload)
            elif tag == TAG_SNAP:
                if self.playout:
                    self.playout.push_snapshot(now, frame, payload)
                elif seq > self._snap_seq:
                    self._snap_seq, snap = seq, payload
            elif tag in (TAG_EVENTS, TAG_ACK):
                reliable.append(dgram)
            elif tag in (TAG_CTRL, TAG_CACK):
                ctrl_dgrams.append(dgram)
            elif tag == TAG_PRIM:
                if seq > self._prims_seq:
                    self._prims_seq, prims_in = seq, payload
            elif tag == TAG_HITS:
                if seq > self._hits_seq:
                    self._hits_seq, hits_in = seq, payload
            elif tag == TAG_SPRT:
                if seq > self._sprites_seq:  # the newest only
                    self._sprites_seq, sprites = seq, payload
                    self.pads.sprite_frame = frame
            elif tag == TAG_INPT:
                for f, pad, hp in read_inputs(frame, payload):
                    self.pads.push(f, pad, hp)
            elif tag == TAG_SUGG:
                if len(payload) >= 6:
                    f, pad = struct.unpack_from("<IH", payload)
                    self.pads.suggest(f, pad)
            elif tag == TAG_BYE:
                self._check_bye(payload)
            elif tag == TAG_HELLO:
                self._check_hello(payload, addr)
                if self.mismatch:
                    return
        if self.playout:
            loss = self.transport.quality()["loss_pct"]
            self.playout.min_delay = 1 / 60 if loss else 0.0
            latest, snap = self.playout.pop(now)
        self._write_roll(now)
        if latest is not None:
            self.mailbox.write_partner(latest)
            self.received += 1
        if sprites is not None:
            self.mailbox.write_partner_sprites(sprites)
        if hits_in is not None:
            self.mailbox.write_partner_hits(hits_in)
        if prims_in is not None:
            prims = inflate(prims_in, N_PRIMS * PRIM_SIZE)
            if prims is not None:
                self.mailbox.write_partner_prims(prims)
        if snap is not None and self._room_partner(authority=True):
            self.mailbox.put_snapshot(snap)
            self._write_snap_clock(now)
            self._note("in", f"snapshot ({len(snap)} bytes)")
        theirs = self.events.tick(reliable)
        if theirs and not self._room_partner():  # M17: another room's hits and spawns aren't this game's
            theirs = [ev for ev in theirs if ev[0] not in ROOM_EVENTS]
        for ev in theirs:
            self._note("in", "event %d a=%#x b=%#x" % struct.unpack("<BxHI", ev[:8]))
        self._inbox += theirs
        if self._inbox:
            n = self.mailbox.give_events(self._inbox)
            self._inbox = self._inbox[n:]
        if ctrl_dgrams or self.ctrl.unacked:
            for raw_msg in self.ctrl.tick(ctrl_dgrams):
                try:
                    msg = json.loads(raw_msg)
                    if not isinstance(msg, dict):
                        continue
                    self._note("in", f"ctrl {msg.get('op')}")
                    if msg.get("op") == "weapon":
                        self._take_weapon(msg)
                    elif msg.get("op") == "familiar":
                        self._take_familiar(msg)
                    elif msg.get("op") == "status":
                        try:
                            self.mailbox.write_partner_status(base64.b64decode(msg["data"]))
                        except (KeyError, TypeError, ValueError):
                            pass
                    else:
                        self._ctrl_inbox.append(msg)
                except ValueError:
                    pass
