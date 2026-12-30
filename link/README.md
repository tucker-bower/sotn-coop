# link

Everything between a running game and its partner: the mailbox, netcode and connecting.

| File | What it does |
|---|---|
| `__init__.py` | Package overview. |
| `adapter.py` | The one interface to the emulator. |
| `connect.py` | Finds the partner over the internet from a room code. |
| `host.py` | Runs once per frame for each game: moves data between its mailbox and the partner. |
| `jointsave.py` | Joint saves, on the couch and online. |
| `mailbox.py` | The game-to-host mailbox in RAM; mirrors `module/link.h`. |
| `mesh.py` | A room of up to four (M17, D251): one socket for the game, a door that stays open for joiners, a seat per player that waits for them, and the way through player 0 until two guests reach each other. |
| `natsim.py` | A virtual internet with home routers, for connection tests. |
| `netsim.py` | A simulated bad connection, for tests and for trying one at home. |
| `partner_voices.py` | The partner's own character sounds this game's sound memory doesn't hold, played from that character's bank. |
| `playout.py` | A jitter buffer that plays the partner's state back evenly. |
| `rollback.py` | The partner's buttons by frame, and the frame it's at now, for its body's rollback in the game. |
| `portmap.py` | Asks the home router to open the game's port. |
| `portraits.py` | Reads Richter's and Maria's cutscene portraits from the player's disc for their pause menu. |
| `tls.py` | The certificates the app's HTTPS trusts (the system's, certifi's and Android's), and a failure's cause in plain words. |
| `rendezvous.py` | Connect codes, STUN and direct-IP parsing. |
| `test_connect.py` | Connects every pair of router types on the virtual internet. |
| `test_layout.py` | Checks `mailbox.py`'s offsets, constants and sizes against `module/link.h`. |
| `test_backlog.py` | Events to a partner who isn't there: the host's sending stays flat after the partner leaves, a solo castle keeps none, and an outage loses none (issue 223). |
| `test_malformed.py` | Sends two linked hosts what a partner's game never would: no packet stops a host's frame or fills its memory. |
| `test_room.py` | Whole rooms on the virtual internet: joining at any time and in any order, dropping out and back, a full room, a host who restarts, every router type, and random evenings of all of it. |
| `test_three.py` | Three games in a room: each sees both others in its own partner slot, events, sprites and weapon copies reach the right one, and a pair that goes through player 0 stays within its bandwidth. |
| `test_portmap.py` | Checks `portmap.py` against fake routers. |
| `test_tls.py` | HTTPS trust without the system's roots, the relay's failure causes, and its backoff (issue 351). |
| `transport.py` | Messages between hosts over UDP. |
