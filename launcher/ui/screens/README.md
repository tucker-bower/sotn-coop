# launcher/ui/screens

One file per screen: each is a function that draws, takes input and returns what was chosen.

| File | What it does |
|---|---|
| `discs.py` | Your discs: the PlayStation one (needed) and the two that unlock characters, by drop or browse. |
| `pick.py` | A small choice in the middle of the screen (Host or Join). |
| `progress.py` | A long job's progress bar. |
| `text_entry.py` | A line of text: a castle's or preset's name, a room code. |
| `update.py` | A newer version is out: what's new, that saves are safe, Update now or Later. |
| `options.py` | Options: the menu bar's items and the app's settings, in one list a controller can reach. |
| `lobby.py` | Who's playing: each player's card with their character's portrait, and online the partner's with the room code, or a box for each seat in a room of 3 or 4. |
| `home.py` | The main menu, with the last castle and the GitHub and Discord links. |
| `castle_settings.py` | A castle's settings: a new castle's mode, the difficulty, and every rule as a slider or switch. |
| `castles.py` | Continue, New castle or Load castle, and the list of every castle. |
