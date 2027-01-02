# Decision log

Why we chose what we chose. Search for a Dnn rather than reading it through: later decisions can supersede earlier ones.

Format: **ID: decision** (owner | agent-default) then the context, the options considered, and why.

**D2: Target the PS1 US build (SLUS-00067)** (owner, 2026-10-18)
It's the reference build the decomp is most complete for, and PS1 netplay is mature and lockstep-deterministic. PSP has more content but weaker netplay. _(2026-10-18: the target stands. The netplay reason no longer applies, because of D20.)_

**D3 (superseded by D7): P2 is a second Alucard; Richter/Maria as P2 are stretch goals** (owner, 2026-10-18)

**D4 (superseded by D20): No networking code in the mod** (owner, 2026-10-18)
Local P2 on port 2. Online play comes from RetroArch netplay or streaming tools (Parsec, Steam Remote Play Together).

**D5 (revised by D7, then by D20/D28): Must run on popular PS1 emulators** (owner, 2026-10-18)
DuckStation, RetroArch cores, PCSX-Redux. Real PS1 hardware is no longer a target.

**D7 (revised by D27): Richter and Maria as P2 are core goals; use 8MB dev-RAM mode from the start** (owner, 2026-10-18)
Playing as Alucard + Richter or Alucard + Maria is a much better experience than two Alucards. Because we build from source, `RIC.BIN` (and the Maria mod's overlay) can be relinked into the 8MB expansion area instead of their normal slot, so they coexist with Alucard. The community already treats 8MB as standard ("most modern emulators have the 8MB available"). Cost: players must enable the emulator's 8MB option, and each target emulator's support must be verified in M0. Maria additionally requires the user to own *Dracula X Chronicles (EU, PSP)*.

**D8: Ship as a patched PS1 disc image now; don't wait for the PC port** (owner, 2026-10-18)
The decompilation effort is not finished and the recomp projects are unhelpful. Our co-op code is shared C source, so it can be ported over to a true PC decomp port when available. 

**D9: Distribution builds from the user's own disc** (owner, 2026-10-18)
Follow the Maria mod precedent: a Docker image or script that takes the user's own disc image(s) and outputs the patched image. We publish no game data and no pre-patched images. An xdelta/PPF patch is a possible convenience option, subject to an owner decision.

**D6: Dev loop and budget** (owner, 2026-10-18)
The spec-driven loop is in `AGENTS.md`.

**D10: Install DuckStation + PCSX-Redux for cross-checks, using OpenBIOS** (owner, 2026-10-18)
Install both in one emulators folder, pointed at OpenBIOS so the checks are fully automated. Tucker runs a real-BIOS smoke test at milestones.

**D11: Environment layout: one manifest plus a doctor; masters live outside the repo** (owner, 2026-10-18)
`env.example.toml` (committed) and `env.toml` (local) list every path. `scripts/doctor.py` checks them, and `scripts/bootstrap.sh` creates them. Masters go in the `win_masters` folder. Working copies stay in WSL `disks/`, and churny data (savestates, builds) stays in `mods/co-op/.env/`.

**D12: MIPS cross toolchain from Ubuntu 24.04 via an apt pin** (agent-default, 2026-10-18)
Ubuntu 26.04 dropped `gcc-mipsel-linux-gnu`. Options considered: pinned noble packages; building gcc from source; clang as the preprocessor. Chose noble because it's the exact compiler upstream's Docker image uses, so matching-build risk is lowest. Pin priority is 50, so nothing else is pulled from noble.

**D13: Branch names are `coop-mx-<name>`** (agent-default, 2026-10-18)
Git can't create `coop/...` while a branch named `coop` exists.

**D14: Docker disc builder deferred to M5** (owner, 2026-10-18)
M0 builds the heartbeat disc with a plain script. M0 acceptance criterion 6 is changed to match.

**D15: Dracula X Chronicles (USA) is kept, but the Maria mod can't use it as-is** (agent finding, 2026-10-18)
Tucker owns ULUS-10277. Upstream's Maria assets are extracted from the EU release (ULES-00841) at fixed offsets. All 65 USA PSP overlays differ from the EU hashes, and `maria.bin` is 46KB smaller (the EU build has 5-language HUDs), so the offsets don't carry over. This is decided at M6 (Maria is post-month): obtain the EU copy (no maintenance), or write and maintain a `pspus` asset map (~0.5 day, and lets USA owners play Maria). The 14 "HD" PSX files on the USA disc do match upstream.

**D16: Savestate library keyed by disc image** (agent-default, 2026-10-18)
SwanStation rejects states from a different image. `.env/savestates/<disc-stem>/`, rebuilt in about 20 s per disc build.

**D17: The co-op module flushes the instruction cache after patching code** (agent-default, 2026-10-18)
Required for PCSX-Redux and real hardware, found by the cross-emulator check. Applies to any future code patch.

**D18: Cross-emulator checks are automated where the emulator allows it** (agent-default, 2026-10-18)
PCSX-Redux runs headless (`-cli` + Lua) from WSL, with no window. DuckStation has no scripting, so it stays a manual check. Options considered: computer use, DuckStation's GDB stub. Both cost more than a 2-minute manual check per milestone.

---
## 2026-10-18 pivot: independent exploration

**D19: The final goal is independent exploration with shared progression** (owner, 2026-10-18)
Each player explores the castle on their own screen. Progression is shared, and players meet up to fight together. Two players stuck in one camera view would be fun for about an hour. Independent exploration keeps what makes SOTN fun (exploring, secrets, power-ups, new abilities) for tens of hours and repeat playthroughs, and it makes co-op speedruns possible. This replaces the same-screen "P2 Lite" goal.

**D20: One game instance per player, plus a co-op link** (owner, 2026-10-18)
Each player runs their own emulator instance of the patched game. An in-game module plus a host program per player exchange progression, presence, teleports and shared-room state. Emulator-only from now on: real hardware limits don't apply.
- **Considered:** running both players in one instance. SOTN keeps one stage in memory at a time: stage code loads at a fixed address, about 1MB of VRAM holds one stage's tiles, and sound banks and CD streaming are per stage. Two players in different areas would mean swapping the whole world in and out every frame. Rejected as open-ended research.
- **Consequences:**
  - Pausing separately and having separate screens come for free.
  - Online play becomes natural, so D4 is superseded.
  - Whole-game lockstep determinism is no longer what netplay needs. It still matters for harness reproducibility, and possibly for shared rooms (D23).

**D21: What's shared and what's separate** (owner, 2026-10-18)
- **Shared:** relics, castle flags (walls, doors, switches, bosses, cutscenes, item pickups), explored map, and equipment. Finding equipment gives each player a copy, so both can use it at once. Max HP/MP/Hearts upgrades go to both.
- **Separate:** level, XP, gold, consumables, the equipped loadout, current HP/MP.
- **Agent-default:** a consumable pickup goes only to whoever picked it up, but it disappears in both worlds, because its pickup flag is shared.

**D22: Live updates for everything** (owner, 2026-10-18)
Shared changes apply within frames, including in the room the partner is standing in (walls break and doors open in front of them). Presence (position, pose) is live too. Players should be able to see each other, explore, solve puzzles and fight together.

**D23: Same room means the same enemies** (owner, 2026-10-18)
When both players are in one room, they fight the same enemy instances, not copies. Damage from either player counts, and enemies target and damage either player. The method is decided in the M4 design: room authority vs lockstep merge (see `research.md`).

**D24: Death means respawning at the partner, except during a boss fight** (owner, 2026-10-18)
No Game Over while the partner is alive. The player who died reappears at the partner's location with full HP.
- **During a boss fight:** a player who dies stays dead, and the remaining player has to clutch it. If the remaining player kills the boss, the dead player respawns next to them.
- If both players are dead at the same time, both reload the last joint save.

**D25: Bosses are fought together, with 2× HP** (owner, 2026-10-18)
When either player enters a boss room, the partner is teleported in automatically. Bosses get double HP. Regular enemies keep normal HP.

**D26: Cutscenes are seen together, and both get credit** (owner, 2026-10-18)
When either player triggers a cutscene, both see it, and its flags count for both.

**D27: Each player chooses Alucard, Richter or Maria** (owner, 2026-10-18)
Each character runs natively in its own instance, so there's no need to relocate Richter's code (that was the old M2). The 8MB area still holds the co-op module, plus the partner's sprite data for drawing the puppet.
- **Still open (before M7):** what shared progression means for a character who doesn't use it, such as Richter with relics, equipment or levels. Also, Richter mode changes world behavior.
- Maria still depends on D15.
- The month target is Alucard + Alucard.

**D28: Which emulator to ship for is decided separately (R1)** (owner, 2026-10-18)
Tucker wants it researched and discussed on its own. Requirements are collected in `research.md`. Until R1, development uses the harness (two SwanStation processes) plus PCSX-Redux. All emulator-specific code goes behind a thin adapter.

**D29: The ghost-P2 M1 design is withdrawn; its loader (option B) carries over** (owner, 2026-10-18)
The context swap was for P2 sharing P1's instance, which is now unnecessary. It may come back as one option for shared rooms (D23). Loading the module as an extra DRA section is still the plan for getting co-op code resident at boot.

**D30: Teleport to the partner on demand; pausing is independent unless both are in the same room** (owner, 2026-10-18)
- Teleport is a pause-menu entry (owner: "a menu entry or whatever is easiest"). The M3 design proposes ✕ on the map screen as the easiest equivalent (the pause menu is DRA code, which can't grow, D33).
- When both players are in one room, a pause by either one pauses both.

**D31: The joint save covers both games** (owner, 2026-10-18)
Saving in either game saves both, plus a session file with the shared state. Resuming restores both.

---
## M1 build

**D32: The module loads from its own disc file, `COOP.BIN`** (agent, 2026-10-18; changes the approved loader from option B to the design's fallback C)
Option B (the whole module appended to `DRA.BIN`) failed for two reasons found while building:
- DRA can't grow (D33).
- A `DRA.BIN` longer than its last CD sector shifts every later file on the disc, and boot hangs in the intro FMV, which is read from a fixed sector.

So `DRA.BIN` gains only `CoopBoot`, 184 bytes inside its last sector, which runs in place as the first call in `MainGame`. It reads `COOP.BIN` (added after every retail file) into 8MB RAM, the way `main.exe` reads `DRA.BIN`.
- The module's size is now unlimited in practice.
- Cost: one CD read at boot, a few frames.

**D33: Every DRA hook is size-neutral: it retargets an existing call** (agent, 2026-10-18)
DRA's code and BSS end exactly at `0x8013B6A0`, where its fixed-address data block starts. Adding even one call (0x90 bytes) pushed BSS into that block. Under `COOP`, each hook replaces a call with a same-signature module function that does its work and calls the original:
- `InitializePads` → `CoopBoot`
- `DebugUpdate` → `CoopUpdate`
- `RenderEntities` → `CoopRenderEntities`
- `DrawMapCursor` → `CoopDrawMapCursor`

`build_disc.sh` fails if DRA's image no longer ends at `0x801B9870`.

**D34: No retail file may move on the co-op disc** (agent, 2026-10-18)
`scripts/check_disc_layout.py` compares every file's sector with retail after mastering. CD-DA entries are skipped, because upstream's own mastering already places them differently.

**D35: Puppet defaults** (agent-default, 2026-10-18)
- Blue-grey tint (RGB 0x60/0x70/0xA0 over 0x80).
- The partner is hidden after 30 frames without an update.
- Body only (no weapon or effects).
- Drawn one depth step behind the partner's own priority.
- The map cursor is the same as the player's, tinted blue and half a blink cycle out of phase.

---
## 2026-10-18 evening

**D36: R1 decided: our own co-op launcher, PC first** (owner, 2026-10-18; supersedes D28's open question)
Order of work:
1. PC couch co-op that works.
2. Online co-op for PC.
3. Port everything to Android.

**Why a dedicated launcher:**
- The link reads and writes RAM exactly between frames, which our own libretro frontend does natively.
- No stock emulator runs two games on two pads in one window.
- The harness is already most of a frontend.

The launcher may also own anything that's easier outside the game, such as save files (owner). SwanStation stays the core. Android means a launcher port later, not RetroArch.

**D37: Every find is shared, consumables included** (owner, 2026-10-18; revises D21)
Tucker: duplicating consumables or giving them only to the finder are both fine, "whatever is easy". Sharing every `AddToInventory` from the world is the simplest (no category check), so both players get a copy of any item found.

**D38: Gold is pooled** (owner, 2026-10-18; revises D21)
Both players spend from one purse, so the late-game expensive item stays reachable. Each game's gold changes travel as deltas and are added on the other side, never below 0.

---
## M2 and M3 build (2026-10-19)

**D39: The main-loop hook always runs the game update** (agent, 2026-10-19)
In US, `DebugUpdate` is `jr ra` and sets no return value. DRA runs `UpdateGame` on the stale `v0` (in retail, `ClearOTag`'s non-zero result). `CoopUpdate` returned "DebugUpdate's result", which is really whatever our code left in `v0`, and froze the game for some code layouts. It now calls `DebugUpdate` and returns true, or false only for its own reasons (the pause freeze, waiting while both players are dead).

**D40: Per-frame work in the module stays small** (agent, 2026-10-19)
A byte-by-byte scan of the flags and map (about 30k cycles) dropped a frame in a busy scene. That changes how the game plays, and `no_effect_on_play` caught it. Scans compare words. Any new per-frame work should be checked against that test.

**D41: `COOPPAD.` restores retail's 150 blank sectors after the XA stream** (agent, 2026-10-19)
Upstream's mastering drops them, which puts `COOP.BIN` right behind the music stream. Now the disc ends like retail's data track, and `check_disc_layout.py` checks that the filler is blank.

**D42: No on-screen co-op text yet; sounds instead** (agent-default, 2026-10-19)
The designs had debug-font text for "Go to partner", "Partner busy", "PARTNER PAUSED" and "Partner found: …". The debug font needs VRAM and a flush that could fight the game's own drawing. The launcher (M6) can draw text outside the emulated screen instead.
- ✕ on the map plays the confirm sound, or the error sound if the partner is busy.
- The pause freeze and the partner's finds are silent for now.

**D43: Joint saves in tests go through `JointSave.request`, not the save-room menu** (agent, 2026-10-19)
The save room's memory-card dialog isn't driven in the harness. Its `StoreSaveData` call is hooked (5th size-neutral hook, verified in place), and `request` makes the same module call. Tucker's playtest (M6) covers the real dialog.

**D44: Arrive borrows door-teleport entry 7** (agent, 2026-10-19)
Arrive uses the game's door transition with a borrowed entry of `D_800A245C`, restored afterwards. Entry 7 is one of the few that make `Play_LoadStageChr` load the target stage's tiles, which a normal door would get from the CD room. With any other entry, cross-stage teleports drew the new room with the old stage's tiles.

**D45: Pause freeze, respawn and teleport details** (agent-default, 2026-10-19)
- The freeze applies only while I'm in normal play in the partner's room and the partner is in their menu, on the map or in a status pause.
- A respawn gives full HP and MP.
- Teleport and respawn land on the partner's last grounded spot.

**D46: Saving uses the game's own save rooms, and resuming uses the game's own Load menu** (owner, 2026-10-19)
Tucker: the built-in save rooms are "very cool"; launcher saves are OK only as a backup. The partner's game writes a normal memory-card save for the same save room (M3b). `session.coop` stays as the backup, and for the both-dead reload. D42 and D45 defaults approved.

**D47: Bosses switch aggro between players** (owner, 2026-10-19)
After each boss attack, there's a 50% chance the boss targets the other player next. Expect to tune it. Bosses have 2× HP (D25, restated).

**D48: Final milestone: 3–4 player support** (owner, 2026-10-19)
Added at the very end of the roadmap.

**D49: Saving may freeze the partner; a coffin heals only its user** (owner, 2026-10-19)
While one player saves at a save room, the partner's game may freeze; it writes its own card save during that time (M3b). The coffin's HP restore affects only the player who used it. HP isn't shared, so that's the natural result.

---
## M4 build (2026-10-19)

**D50: Shared rooms work by room authority with mirroring, as designed** (agent, 2026-10-19)
- **Authority:** the player who entered the room first; ties go to rank 0.
- **When the room is shared:** same room, both in normal play, cameras within a screen of each other. A role change has to hold for 4 frames, and a clash (both picked the same role) is settled by rank.
- **The guest:** stubs `g_api.o.Update` and `UpdateRoomPosition`. Each frame it copies the authority's snapshot in: stage entities, their primitives with stable index remapping, and stage BSS.
- **Hits:** the guest's hits go to the authority as `EV_HIT`/`EV_HIT2` events. The authority applies them right after its own hit detection (the `g_api.o.HitDetection` wrapper).
- **Targeting:** the helpers of every stage and boss overlay are patched in RAM to aim at the nearer player. The module checks each helper's first instruction before patching.

**D51: A guest's pickup goes to the authority** (agent-default, 2026-10-19)
The guest's touch on a mirrored drop reaches the authority as a hit, and the authority's player collects it. Items, relics and gold are shared anyway (M2), so this only affects hearts. A later fix could move the reward to the guest.

**D52: Known shared-room gaps, left for later** (agent, 2026-10-19)
- Moving platforms don't carry the guest.
- About 135 direct player reads still target the authority's player.
- Big rooms only share while the players' cameras overlap.

All are listed in `design/M4-shared-rooms.md`.

**D53: Per-frame copying uses word copies and reuses primitive chains** (agent, 2026-10-19)
A first version dropped the guest to about 50 fps (D40). `COOP.BIN` is now 160 KB because the snapshot buffers are part of the image. Boot reads it in about half a second; moving the buffers out of the image is a possible trim later.


---
## M4b: playtest 1 fixes (2026-10-19)

**D54: The rainbow flash on hit enemies is the game's own** (agent, 2026-10-19)
The unmodified disc shows the same rainbow palette flash when a Warg is hit (checked side by side in the harness). The real bug was the opposite: an enemy the guest hit didn't flash at all. The authority now starts the flash for relayed hits, as the game's own hit detection does.

**D55: Couch audio mixes both games; one game plays music** (agent-default, 2026-10-19)
- **Mixing:** the launcher mixes both games' sound into one stream.
- **Music:** muting is done in the game itself (the module holds the CD/XA volume at 0, `CONTROL_MUTE_MUSIC`), so sound effects stay audible.
- **Which game:** music comes from the left game while it's in play, otherwise from the right one. F1 switches between auto, left and right.
- **Online play** (later) won't mute anything: each player hears all of their own game.

**D56: Scenery is run by the guest, not copied** (agent, 2026-10-19)
- **Problem:** decorations that draw from the camera with a 3D projection or parallax can't be shifted into place for another camera. That was the playtest-1 bug with the bouncing trees and the missing bushes.
- **Fix:** each overlay's scenery update functions are listed in `overlay_table.c`, generated from names. The guest copies these entities once, then runs them itself.
- **Scope:** only pure decoration is listed. Spawners stay copied, while their children are run locally.

**D57: Kills, drops and effects from guest hits happen in the authority's world** (agent, 2026-10-19)
- **The kill bit:** the authority sets `PreventEntityFromRespawning`'s bit for a relayed kill, and the guest ORs in the snapshot's bits.
- **Created entities:** whatever the guest's hit detection creates (a drop, blood, a Soul Steal orb, a damage number) is sent as `EV_SPAWN`×3. The authority creates it, and it reaches the guest in the next snapshot. Before this, drops from guest kills were lost.
- **XP:** stays with whoever landed the kill.
- **Candles:** `hitParams` goes along with a relayed hit, so a guest's hit breaks candles.

**D58: The spawner's cursors are re-seated at hand-over** (agent, 2026-10-19)
The layout spawner's cursors are in the copied stage BSS, so at hand-over they point where the authority's camera was. The new owner re-seats them for its own camera, as `InitRoomEntities` would, without spawning anything. Without this, killed enemies came back.

**D59: Co-op messages use the item-pickup text box** (agent-default, 2026-10-19)
- **The text box:** the stage's `BottomCornerText`, on the right and in green, so a message isn't mistaken for a pickup.
- **The messages:** "Partner is saving" / "Game saved", "Joined partner", "Partner out of reach", "Revived by partner", "Partner is fighting a boss!", "Can't leave a boss fight", "Partner fights on alone".
- **Effects:** death fades to black slowly (`FADE_TO_BLACK_SLOW`) before the respawn. Arrival from a teleport or respawn uses the screen flash of Richter's Cross Crash (`FADE_NONE`).
- This also answers D42 (on-screen co-op text).

**D60: A death only counts in normal Alucard play; a stale joint save is never loaded** (agent, 2026-10-19)
- **What went wrong:** in playtest 1, the end of the prologue counted as "both dead", and the launcher loaded `session.coop` left over from the save-room test.
- **Deaths:** now count only outside ST0 and in `Play_Default`.
- **Reloads:** the launcher reloads only a joint save written or resumed in the same run. The New Game preset deletes `session.coop`.
- **Busy partner:** a dying player waits up to 30 s for a busy partner instead of forever.

---
## M5: bosses and cutscenes (2026-10-19)

**D61: A boss is identified by its enemy definition** (agent-default, 2026-10-19)
- **The list:** 31 bosses by `enemyId`. Slogra and Gaibon are fought in an ordinary stage, so the stage can't be the test.
- **2× HP:** the module doubles those entries in the in-RAM enemy table while a partner is linked, never mid-fight.
- **Presence:** `PRESENCE_BOSS` means a living boss is in the room.

**D62: Aggro re-rolls every 3 s, with the partner swapped in** (agent-default, 2026-10-19)
- **When it switches:** "After each attack" is approximated by time: a 50% re-roll every 3 s. A first try re-rolled on a change of the boss's `step`, but the Doppleganger's step rarely changes, so it switched only 2–3 times a minute. The switch chance can be changed from the launcher through the control word (bits 8–15), and `CONTROL_NO_AGGRO` turns aggro off for the control test.
- **How:** while the target is the partner, the boss's update runs with `PLAYER`'s position and facing (and `g_PlayerX/Y`) set to the partner's. Afterwards they're restored, and a grab carries over. This works for every boss, also those that read `PLAYER` directly.
- **Tuning:** per-boss attack hooks can come later if playtests say it feels wrong.

**D63: The room's foreground tiles are mirrored** (agent, 2026-10-19)
- **The gap:** doors, breakable walls and the clock room's stone doors change `g_Tilemap.fg`, and with it what's solid. A guest never ran those changes, so it walked out of a closed boss room.
- **The fix:** the authority checksums the layer every frame. It sends the whole layer, up to 8K tiles, when it changes, and again every second. This closes part of D52 (walls); moving platforms are still open.

**D64: A mirrored `PRIM_ENV` gets its own `DR_ENV`** (agent, 2026-10-19)
- **The problem:** render-to-texture effects, such as the Warg burning away, use `PRIM_ENV` primitives that point into DRA's 16-entry `DR_ENV` pool. The guest copied the authority's pointer, which in the guest's RAM is one of its own entries, maybe in use, for example by Alucard's afterimages. Its screen showed leftover VRAM, a piece of the HUD; this was the playtest-1 "glitch when a monster we both hit died".
- **The fix:** snapshots now carry each env's contents, and the guest allocates and keeps its own pool entry per mirrored env.
- **Safety:** mirror chains are never allocated as `PRIM_ENV`, because freeing one without an env writes through a null pointer.

**D65: Stage VRAM uploads are mirrored** (agent, 2026-10-19)
- **The gap:** some entities write into VRAM as they run, for example the text of a relic's "Obtained ..." box and palette fades. The guest showed an empty box.
- **The fix:** the module patches `LoadImage`, `LoadTPage` and `LoadClut` in `main.exe`, each with a first-instruction jump to a module copy.
- **What's sent:** uploads whose caller is stage code are recorded on the authority and sent with the snapshot, at most 8 KB a frame. DRA's own uploads, such as each player's sprite frames, are never sent.
- **UI placement:** the guest also stops shifting UI primitives (priority 0x1E0 and up, or `DRAW_ABSPOS`) by the camera difference, so the box stays where it belongs.

**D66: A prize drop the guest touches is the guest's (replaces D51)** (agent, 2026-10-19)
- **What changed:** hearts, gold and subweapons are prize drops, the same entity in every stage. When the guest's hit detection marks a mirrored drop as touched, the guest runs that drop's update once. It collects into the guest's own status, with the sound and the text.
- **The authority:** `EV_TAKEN` tells it to remove its drop without a reward.
- **Edge cases:** the guest doesn't copy that slot's drop again for half a second, until the authority has removed it. The old subweapon, dropped when you take a new one, is the taken drop itself, turned: `EV_TAKEN` says what the guest's copy became, and the authority's drop becomes it too (#448).

---
## M6 planning (2026-10-19)

**D67: Agents document, commit and push before they can run out of tokens** (owner, 2026-10-19)
This is a rule in `AGENTS.md`: at every natural checkpoint, and always before a likely cut-off, update the docs, then commit and push, marking unfinished work as such.

**D68: Ship OpenBIOS by default** (owner approved, 2026-10-19)
- **Tested:** SOTN co-op runs on OpenBIOS (PCSX-Redux's open-source BIOS, MIT) in our SwanStation core. That covers boot, new game, the save rooms, memory cards, the Load menu, and all 55 harness scenarios (`COOP_BIOS=…`).
- **What it means:** no BIOS for players to find.
- **The fallback:** a real-BIOS option in Settings, with a plain prompt naming the files that work.

**D69: The launcher never deletes or overwrites a savestate** (owner, 2026-10-19)
- **The rule:** playthroughs keep every savestate the launcher makes, compressed and uniquely named. The launcher makes them only on events (a new stage, a boss, quitting), never on a timer: about 2 MB a moment, some 200 MB per playthrough. The space used is shown on the home screen and in Settings, with the folder and a confirmed "delete this playthrough's savestates". Players may delete them; the launcher never does on its own.
- **Debugging:** predefined debug starts, made on the player's PC because they hold game RAM, and F9 as a full environment snapshot.

**D70: Plan for online and Android now** (owner, 2026-10-19)
- **Structure:** a headless session engine under the launcher UI, and the link protocol written down (`docs/link-protocol.md`).
- **The patcher:** separate from the launcher, so the disc can be patched on a PC for an Android player.
- **The model:** ease of use after Slippi and BBLauncher.

**D71: The disc patcher ships as a patch file (resolves D9's open question)** (owner, 2026-10-19)
We publish an xdelta of `DRA.BIN`, `COOP.BIN` and a manifest; never game data. The patcher checks the user's disc and writes the co-op disc next to it.

**D72: Move the mod to its own repository** (owner, 2026-10-19)
The co-op mod moves out of the sotn-decomp fork into its own repository, to make it easier to share. Planned for M7. The mod still builds against sotn-decomp, as a dependency rather than a fork.

---
## M7–M10 planning (2026-10-19)

**D73: Standalone repository target (`tucker-bower/sotn-coop`) and self-hosted CI** (owner, 2026-10-19)
- **Repository:** `mods/co-op/` moves to `tucker-bower/sotn-coop`, keeping its git commit history.
- **Dependency model:** `sotn-decomp` is fetched at a pinned commit into `.env/src/sotn-decomp` (or `decomp/`), and our 5-file upstream hook diff (`src/dra/{42398,5087C,62DEC}.c`, `tools/builds/gen.py`, `tools/sotn-assets/build.go`) is applied from a tracked patch file during bootstrap/build.
- **CI:** runs on a self-hosted runner where the retail disc and BIOS are already available on disk, verifying a clean checkout build and the full harness suite on every push/PR.

**D74: Zero-infrastructure online PC co-op with compressed, MTU-chunked snapshots** (owner / agent-default, 2026-10-19)
- **Connect codes:** zero-infrastructure P2P connection using public STUN servers (`stun.l.google.com:19302`, `stun.cloudflare.com:3478`) + UPnP port mapping where available, encoding the discovered `ip:port` into a short connect code (plus optional public WebSocket relay signaling for 1-code room matching), with a direct `ip:port` fallback.
- **Smooth UDP transport:** over the internet, raw 8 KB `SNAP` datagrams exceed path MTU (~1200–1400 bytes) and would suffer IP fragmentation drops. `SNAP` payloads are compressed (`zlib`/`zstd`) and split at the application layer into ≤ 1200-byte chunks (`TAG_SNAP` / `TAG_SNPC`), reassembled per `snap_seq`.
- **Joint saves online:** when either player saves at a save room (or when the host initiates a Continue / both-dead reload), `JointSave` relays the partner's save command and `SaveData` blob over the reliable event/control channel so both players' local memory cards and `session.coop` files stay in sync across machines.

**D75: Roadmap M8–M10: Richter & Maria from the start + DXC audio/dialogue (M8), Android port (M9), and AYN Thor dual-screen + widescreen (M10)** (owner, 2026-10-19)
- **M8 (Playable Richter & Maria + DXC dialogue/voices):** Either player can choose Alucard, Richter, or Maria from the start of a fresh playthrough. Character and audio/dialogue assets are extracted from Tucker's local *Dracula X Chronicles* USA ISO (`disks/sotn.pspus.iso`, solving D15 with a `pspus` asset map). Includes a launcher/mod option to use the alternate DXC dialogue and voice acting.
- **M9 (Android port):** Port the launcher, session engine, and SwanStation Android core integration to Android.
- **M10 (AYN Thor dual-screen & widescreen):** Curated dual-screen mode for the AYN Thor handheld: the top 6.0" 16:9 screen displays your game and the bottom 3.92" screen displays your partner's screen. Plus an expanded-FOV widescreen mode (not stretched) on the top screen.

## M7b planning (2026-10-20)
**D76: M7b polish before M8** (owner, 2026-10-20)
- M8 is tabled while Tucker decides the mixed-character rules.
- M7b scope:
  - a real release
  - mode-first launcher with lobbies
  - native menu bar, resizable window, layouts
  - widescreen spike
  - networking review under simulated real-world networks
  - stranger playtest
- **No stretch scaling mode, ever:** the picture is only shown at its true shape.
- **Ship unsigned:** the README explains the browser and SmartScreen warnings.
- **Tucker publishes each release** after testing it. The agent only makes drafts.

## M7b build (2026-10-20)
**D77: Wire protocol 9: playout online, delta snapshots, measured round trips** (agent-default, 2026-10-20; design/M7b-netcode.md)
- Online, the partner's presences and snapshots are played back through an adaptive jitter buffer: the 95th percentile of jitter, at least a frame while packets are lost, at most 250 ms.
- **Why:** shared enemies must move smoothly, because the guest's hit detection runs against the copies it sees.
- **Cost:** latency on jittery links (Wi-Fi 33 → 133 ms on the partner). The guest's own actions stay instant.
- **Not online:** couch play (one PC) doesn't use it.
- Reversible: `link/playout.py` constants.

**D78: Room codes meet on ntfy.sh, both ways, with a token** (agent-default, 2026-10-20)
- Codes look like `BAT-7K2Q` (12.6 M of them).
- Both sides post their candidates (LAN, and STUN from the game socket) to the room's hashed topic, over one streaming request each, then hole-punch.
- HELO carries a token from the room code. Only a matching HELO becomes the partner, and nothing else from other addresses is heard.
- Options considered: our own rendezvous server (infrastructure, against D74), and a manual code exchange (worse UX).

**D79: Window: Automatic layout and sharp-bilinear pixels by default** (agent-default, 2026-10-20)
- **Automatic** picks side by side or stacked, whichever gives the bigger picture.
- **Sharp** enlarges by whole pixels, then smooths the last fraction, at the true 4:3 shape (no stretch: D76). **Smooth** is plain filtering.
- **2026-10-28 (Tucker):** "Smooth" removed. Sharp is the only scaling; there's no pixel setting.

**D80: The Game menu has no Reset and no "Joint save now"** (agent-default, 2026-10-20)
- Coffins are the save points by design.
- Resetting one game of a co-op pair has no clear meaning.

**D81: The pause menu carries the View settings** (agent-default, 2026-10-20)
- Layout, Pixels and How to play, so couch players on a TV with only controllers can reach what the menu bar has.

**D82: Widescreen / expanded FOV is tabled** (Tucker, 2026-10-20)
- True expanded FOV needs a VRAM relayout of every stage (`docs/design/M10-widescreen-spike.md`: 3–6 weeks, high risk); the emulator hack does nothing for SOTN, and stretching is ruled out (D76).
- Revisit only with the side-bar co-op info idea, or not at all.

**D83: Boss debug starts carry a typical first-playthrough's progress** (agent-default, 2026-10-20)
- One start outside each of the 12 first-castle bosses (Developer › Debug starts › Bosses), made on the player's PC with the other debug starts (never shipped: D9, D69).
- **Route:** the critical path in `docs/research.md` (Slogra & Gaibon → … → Richter). **Levels** rise from 8 to 38; level-up gains are applied at the game's own averages (`CheckAndDoLevelUp`), and vessels follow the route. **Gear** is items found on the way by then (the per-area item lists in `castle_flags.h`), plus a few earlier pieces in the bag and potions. Familiar cards are found but not summoned.
- **Earlier bosses** are recorded as beaten (time attack records, `SLO_GAI_DEFEATED`), with the story flags met so far. **The map** shows every area visited so far, fully explored (from each area's own room table, read at build time).
- **The state is a real save:** it's written, then saved and loaded through the joint-save commands, so the game recomputes attack, defense and stat totals as after a memory card load.
- **Placement exceptions:** Scylla starts in her arena, right of her, with the Scylla Wyrm beaten (2026-10-27: it started in the Crystal Cloak room behind her, whose way in is barred until she's beaten). Lesser Demon starts at the bars you pass in mist form. Richter starts at his arena's door, with his intro dialogue; Holy Glasses are in the bag, not worn (equip them for Shaft's orb instead).
- **Why:** quick to tune, since each boss is one row in `launcher/bossstarts.py`. Every start is proved by a bot that walks in until the boss is there; `launcher/smoke.py` requires all 12.

**D84: M8 direction** (Tucker, 2026-10-20; one agent-default noted)
- **Characters are chosen every session** in the lobby, in any combination. The same playthrough continues with any characters, and the disc is never rebuilt for a choice: the launcher loads Maria and our Richter into expansion RAM (M8 option 1A).
- **Mixed-team puppets:** option 2A, provided it costs no performance. That's an acceptance criterion with numbers.
- **Every character gets the full Alucard castle (3A).** Richter's and Maria's progression is tied to Alucard's relics, aiming at equal power at every point; abilities that don't map are borrowed from Alucard (Mist Step). Details and the mapping: `docs/design/M8b-character-balance.md`, for Tucker's review.
- **Maria comes from the optional USA DXC disc (4A).** A clear game-files screen covers the SOTN disc, the DXC disc and the BIOS.
- **The DXC 2007 dialogue and voice option is dropped from M8 and goes on the backlog** (agent-default: Tucker said "whatever is easiest"; it's weeks of audio and script work for few players).

**D85: M8 approved options, and the backlog** (Tucker, 2026-10-21)
- **M8:** every recommended option (1A–4A) is approved. Added to M8:
  - both players' HUDs fully visible in every layout (P1's may be cut off in the 2026-10-20 footage)
  - F9 sends a bug report: a form plus the full game state, to Tucker's private storage, never anything outside the launcher window
- **M8b:** the mapping and the balance plan are accepted, including crashes gated by Echo of Bat and Alucard's equip menu. Added:
  - one-button moves: L2 high jump, R2 blade dash, on buttons Richter and Maria don't use in vanilla
  - off-hand weapons on ○, with the whip and guardians always in the other hand
- **Safety net:** a spot only Alucard can pass is still passable by a team with an Alucard player (the partner teleports). The audit still aims for full parity.
- **Backlog:** a new section at the end of `docs/ROADMAP.md`, for the most ambitious long-term ideas. Tucker moves items into milestones. It starts with the DXC dialogue/voice swap and 3–4 players.
- **Still open, for final approval:**
  - where reports go (M8 §6: a Cloudflare relay into a private repo, recommended)
  - off-hand option A
  - Alucard's spell shortcuts in M8 or on the backlog

**D86: M8 final approval** (Tucker, 2026-10-21)
- **Sending F9 reports goes on the backlog** (no hosted relay for now). The design moved to `docs/design/backlog-report-sending.md`; F9 keeps saving the local zip.
- **Off-hand weapons:** option A, using only existing art. No new animations, poses or drawn art; the swing is made from Richter's and Maria's own frames plus the weapon's own sprite, as natural as possible.
- **Alucard's spell shortcuts on the right stick are in M8.**
- **Every button shortcut is optional, per player,** set in the launcher. Off means vanilla controls.
- **Go ahead with M8.**

**D87: Button shortcuts start on, per seat; the right stick's default spells** (agent-default, 2026-10-21)
- Each seat's shortcuts (Richter/Maria: L2 high jump, R2 blade dash, ○ off-hand; Alucard: spells on the right stick) start **on**. They only use buttons the character doesn't use in vanilla, so on changes nothing a vanilla player does. Off is one press of Triangle / Y on the lobby card, or Settings › Controls.
- Right stick: ↑ Hellfire, → Soul Steal, ↓ Tetra Spirit, ← Dark Metamorphosis (the four most-used). Each direction cycles through the six castable spells or nothing in Settings › Controls. Wolf Charge and Wing Smash need a form, so they aren't on the stick.
- **How a spell is cast:** a flick plays the spell's own input sequence into the pad (module/spells.c), so the game's checks decide (known, MP, pose, Sword Brothers' familiar). It costs the sequence's frames (up to ~1.3 s for Tetra Spirit and Sword Brothers, which need up held), the same as the player typing it.
- Keyboard: player 1 gets D/W for L2/R2 and the keypad 8/6/2/4 for the stick; player 2 gets R/Y for L2/R2.
- Options considered: off by default (less discoverable, and the buttons are unused anyway); casting directly through DRA's spell functions (skips the game's own pose and MP rules).

**D88: Off-hand weapons, version 1** (agent-default, 2026-10-21; design/M8b §4.1 option A)
- ○ uses what's in a hand (the first hand holding something usable).
  - **A weapon** swings its own furthest-reaching frame (from its overlay, which the game loads), with the hilt at the player's hand, turning from raised to lowered. Fists push forward.
  - It hits with the game's numbers for that hand (`GetEquipProperties`: ATK + STR, element, hit effect, critical rate).
- **Potions** (Potion, High potion, Elixir, Manna prism) and **food** take effect at once, with DRA's amounts. Alucard's item entities are DRA's, which Richter's entity loop doesn't run, and food is dropped and picked up by its weapon overlay, which would take Richter's sprite bank.
- **Not yet:**
  - thrown items (TNT, Karma Coin...)
  - the stat and resist potions
  - weapon specials
  - the partner's puppet showing the swing: the partner's game doesn't have the weapon's sprites loaded. Their hits count either way.
- No pose change for Richter or Maria during the swing: Tucker's rule is existing art only, and their own attack poses bring their whip or guardian.

**D89: Our Richter's and Maria's code runs from the expansion RAM** (agent-default, 2026-10-21)
- Only their data (the tables DRA reads at fixed addresses, and their sprites) stays in Richter's overlay slot. Their code and BSS go to 0x805C0000, placed by the module after each load (`characters/richter-ps1/ric.ld` and `characters/maria-dx/maria.ld` add a trailer with the sizes).
- **Why:** built with a modern gcc they're 220–237 KB, past 0x80170000, where familiars and the weapon overlays load. With the code moved, the slot ends at 0x801567D4 (Richter) and 0x8015CF50 (Maria), so familiars work for them too. Their entity loops run familiar entities as DRA's does (a COOP change in `pl_blueprints.c`).
- Options considered: `-Os` plus dropping unused functions (still 1.8 KB over for Richter); familiars kept off for them (a gap in the design's mapping).

**D90: The patch never carries sector checksums or retail art** (agent-default, 2026-10-21; refines D71)
- Our Richter (`COOPRIC.BIN`, M8) put Richter's retail art into the patch as literal bytes, and every changed sector's EDC/ECC with it.
- **Now:** the patch copies our Richter's art from the player's own `RIC.BIN` (BPS source copies), and stores changed sectors with their EDC/ECC zeroed. The patcher computes them on the player's PC (`patcher/sectors.py`), then checks the whole disc's CRC.
- `test_patcher.py` checks that the patch stores no checksums and nothing of the retail disc (every 64 stored bytes against every retail sector). `test_characters.py` does the same for Maria's patches against the DXC files.

**D91: Both HUDs: nothing was cut in the launcher** (agent-default, 2026-10-21; design/M8 §5)
- The 2026-10-20 footage is a 16:9 recording of the launcher maximized on a 21:9 monitor (3440×1440). That view cuts P1's HUD on the left and P2's picture on the right; on the monitor itself both were whole.
- `uxdriver.py hud` checks every layout, pixel mode and three window sizes on Windows: 144/144.
- Hardening: a remembered window size is clamped to the biggest screen there is.
- Options considered: re-laying out ultrawide windows (nothing is wrong on screen).

**D92: Performance is measured against two Alucards** (agent-default, 2026-10-21; design/M8 criterion 3)
- In the 10-minute shared fight, the game's main loop misses about 1% of frames with **two Alucards** too (686 of 72,000), in that busy room. "No dropped frames" can't be absolute.
- The criterion became "a mixed team misses no more frames than two Alucards with the same inputs (within 0.5% of play), and costs no more scanlines per frame (p99 within 5%)". Richter + Maria: 821 missed, p99 200 scanlines (two Alucards: 686, 202). Host p99 0.20 ms.

**D93: Android runs the same Python** (agent-default, 2026-10-21; Tucker delegated M9's design)
- python-for-android packages CPython, pygame (SDL2) and our `harness`/`link` code. The game runs in the app's own process (no worker processes on Android), loading the SwanStation Android core through ctypes, as the PC does.
- **Why:** one implementation of the link protocol, so Android ↔ Android and Android ↔ PC play by construction, already tested by the harness.
- Options considered: a native Kotlin app (a protocol port to keep in sync forever); RetroArch plus a companion app (two apps, no per-frame RAM mailbox).
- Online only; touch controls go on the backlog (controller-first, as the roadmap says).

**D94: On Android the player picks their disc's folder** (agent-default, 2026-10-22; design/M9 criterion 4)
- The first-start button opens Android's folder picker (one tap on "Use this folder"). The app copies the SOTN `.cue` and the `.bin` files it names (or a lone `.bin`, or a `.zip` of them, unpacked), saved under the names the `.cue` uses, with a progress bar. `platform_android.disc_files` picks the files; `launcher/test_android_disc.py` tests it.
- **Why:** Android won't let an app see the files next to a picked `.cue`, so a file picker made players long-press to multi-select every file. Picking the `.cue` alone, the natural move, couldn't work.
- Options considered: multi-select (as before); a single `.bin` (loses the audio track); `.zip` only (most rips aren't zipped).
- Android refuses the `Download` folder itself as a tree, so the README says to use a folder of its own (`Download/SOTN`).

**D95: The Android app ships debug-signed for now** (agent-default, 2026-10-22)
- `release.py` attaches `android/build.sh`'s APK as `SOTN-Coop.apk`, signed with this PC's debug key (`~/.android/debug.keystore`).
- **Why:** no key to manage while M9 is in preview. But an update only installs over an app with the same key: a build from another PC would need an uninstall, which deletes the app's saves. Before the first public Android release, decide on a release keystore and where it's backed up (Decisions needed, STATUS).

**D96: Same-network games find each other without the relay** (agent-default, 2026-10-24)
- The game's socket asks for UDP port 47811 first (any port if it's taken), and while looking for the partner it broadcasts the room's `HELO` on the LAN to that port, twice a second, beside the relay's hole punching (`link/connect.py`, `docs/link-protocol.md`).
- **Why:** in the Thor tests (rounds 3–4) the relay was unreachable from Android, and nothing could connect at all, though both devices were on one Wi-Fi. Same-network play is common (a phone and a PC at home), and it now needs neither ntfy.sh nor STUN. A fixed port also makes a hand-made port forward or an ip:port join predictable.
- The lobby says at once when the relay can't be reached ("Can't reach the room-code server · Looking on this Wi-Fi") and the five-minute failure names it, instead of "Waiting for your partner's game". A failed relay post is retried after 5 s (was 20 s), and the relay's reader stops when a connect attempt ends (each retry had left one streaming forever).
- Options considered: LAN only by typing ip:port (as before: no help to a player who doesn't know their address); multicast/mDNS (needs Android's MulticastLock and more code, for the same result); a second relay service (keeps the internet dependency).
- Windows Firewall lets the partner's unicast answer back in after our broadcast (its default "unicast response to broadcast" rule), so no firewall rule is needed. The per-user installer couldn't add one anyway.

**D97: Castles: any partner continues any save; solo; one shared level** (Tucker, 2026-10-25; `docs/design/M11-castles.md`)
- A castle is the only save concept: the shared world and two slots. Slot 1 is always the player on this machine, slot 2 whoever plays with them. There are no player names or seats.
- The host picks the castle. The joiner keeps a copy at every joint save, and can play it solo or host it later. No merging. Old playthroughs aren't converted.
- Level is shared: a kill's XP is halved while a partner is linked, and the gain goes to both games. Solo turns off the duo balancing (2× boss HP, aggro switching, the XP cut).
- Names: `<typed name>_<created>`, e.g. `Tucker_2026-10-25-21:40`.

**D98: M11's implementation defaults** (agent-default, 2026-10-25)
- **The joiner's copy:** it's updated in place while it has only ever received. Once played here (solo, couch, hosting), the next copy from a host is a new entry, `… (2)`. Nothing played is overwritten.
- **The host names its castle in its HELO** (`Host.set_castle`), so the joiner knows it in the lobby, before any save. That's no wire change: old hosts simply don't send it.
- **A save with no linked partner** (solo, or a partner gone for 10 s), or one whose partner never answers within 5 s, writes slot 1 alone and keeps slot 2.
- **On load,** a missing slot 2 is a copy of slot 1, and both slots get the higher XP. The game then levels the behind one up the normal way.
- **The castle list** is skipped when there are no castles: New castle, at once. The list shows the newest 7.
- **The folder** takes the castle's name after the session that gave it one (e.g. `Tucker_2026-10-25-21-40`), because Windows can't rename it while files are open.
- **Single-game sessions** (solo, online) use card `A`: slot 1 is this player on every machine.
- **Home order:** Solo, Couch co-op, Online co-op. Solo is the big button.

**D99: M11 finish: Solo's status bar, its tests, version 0.11.0-dev** (agent-default, 2026-10-25)
- **Solo's status bar says "Solo"** (no partner, ping or Together/Apart). It had said "Partner connected · ping ? ms" for a solo game: the online status line read a partner age that starts at 0.
- **The playtest build is 0.11.0-dev**, after the milestone (as 0.9.0-dev was M9's). Its patch differs from 0.9.0's (`EV_EXP`), so a 0.9.0 partner is refused by name.
- **Criterion 4 and 5's tests:** `castle_joint_save_copies` covers both halves of criterion 4 (B hosts its copy, C joins). Criterion 5's rule (a played copy is never overwritten; `(2)`) is tested on the castle files in `launcher/test_castles.py`, without games: the games only decide when a save happens, which `castle_joint_save_copies` covers.
- **Criterion 8 on Android:** the online join script (used by the Android pair tests) checks the joiner keeps a copy of the host's castle at connect; the save into it is `castle_joint_save_copies`'s (the same `OnlineSession` code, in-process on Android).

**D100: A joiner with a room code only takes a HELO with that room's token** (agent, 2026-10-25)
- Found by `android_room` while the harness ran on the same PC: the PC joiner's LAN broadcast (D96) was answered by one of the harness's games (no room code), and the joiner took it as its partner. The Android host was left waiting. A real house could do the same with any game joined by ip:port.
- `Host._check_hello`: with a room code, a HELO with no room token is accepted only by a host (its partner typed our ip:port, the fallback). A joiner requires the room's token. `link/test_connect.py` covers both.

**D101: Leaving says goodbye** (agent-default, 2026-10-26; playtest 2026-10-25 note 5)
- A closing app (or one going back to its menu) sends `BYE` three times, unacknowledged: it's closing. The partner's launcher pauses once with "Your partner left the game. You can keep playing alone." Silence for 10 s without a goodbye: "Lost contact with your partner…", once. Both clear when the partner comes back (a new host sid).
- Considered: a reliable control message (needs acks from an app that's already closing); only the status bar (what failed on the Thor: nobody reads it mid-game).

**D102: The prologue is co-op, and scenes are held for each other** (agent-default, 2026-10-26; playtest 2026-10-25 note 1)
- The prologue is a shared room (one Dracula): both fall into its ending together. No teleports in or out of it.
- A scene pulls the partner in from the same room too (not only from another room), and waits up to 60 s (not 10) for a partner still on its way: loading, in the opening video, or still in the prologue.
- End barrier: whoever's scene ends first waits up to 10 s, so both get control back on the same frame (60 s froze a player whose partner stood still in a scene that only moves on while a direction is held).
- Considered: leaving the prologue solo (what playtest 3 hit); holding only the start (scenes driven by where each player stands drift apart).

**D103: Where a partner arrives, and no shared room while the game steers the player** (agent, 2026-10-26)
- The presence's ground spot resets on entering a room (by the tilemap's cell: the room id lags) and stays put during a scene. A pulled-in partner arrives where the scene started. Before, the partner was sent to the previous room's coordinates, or to where the scene had walked the leader, and Death's scene walked it out of the room, again and again.
- A shared room doesn't form while the game steers the player (`demo_timer`), though one already shared stays shared. As a guest, the partner's Death was the leader's copy and never took the partner's gear.

**D104: Maria's guardians are re-uploaded after a hand weapon loads** (agent-default, 2026-10-26; playtest 2026-10-25 note 4)
- DRA loads a hand weapon's graphics where Maria's PS1 layout puts four guardians (owl, cardinal, dragon, doll). After every weapon load in her game, the module calls her `MARIA_Load` (exported at 0x8013C1F4; her palettes move to 0x8013C1F8).
- Cost: her off-hand weapon is then drawn from her guardians' tiles. That's part of the off-hand decision (note 3), which the fix for drawing it waits on.
- Considered: moving her guardians, or the weapons, to free VRAM. A survey (`harness/vram_survey.py`, VRAM read out of savestates) found no 64×32 block that's unused in every stage, so there's no known-safe spot yet.

**D105: Off-hand weapons work exactly like Alucard's** (Tucker, 2026-10-26; playtest 2026-10-25 note 3)
- Richter's and Maria's off-hand runs the weapon's own overlay code (option B of design/M8b §4.1), fed a virtual Alucard swing: the same sprite, timing (wind-up), hitboxes and specials as Alucard's. Replaces D88's version 1 (the weapon's frame swept in an arc).
- Plan: `docs/design/M12b-offhand-like-alucard.md`. Spike first (6 weapon classes); every hand item is then covered by the M12 hand-item test.

**D106: Graphics live in the 8MB RAM and pass through a small VRAM window** (agent-default, 2026-10-26; Tucker's question)
- The 8MB expansion is RAM: the GPU draws only from its own 1MB VRAM. But any graphics can be kept in the 8MB and uploaded, a frame's worth at a time, into one small VRAM window just before they're drawn, as the partner puppet already does (its page at 0x1C0,0x100).
- This replaces "find a free 64×128 area per weapon" (D104's blocker): weapon tile sheets (own off-hand, partner's hand weapons) are copied to the 8MB when loaded and drawn through the window; Maria's guardians keep their VRAM.
- **The window: x 0x1E0-0x1FF, y 0x100-0x1DF** (32×224 words, in the puppet's page beside its frame slot). Proved unused by corruption: `vram_survey.window_free` fills it with garbage in a savestate and compares 2-3 s of play and of the pause menu, over 29 states (the library, the debug and boss starts): no difference anywhere. The method catches smaller used areas (controls at 0x200 and 0x280: every frame differs).

**D107: A shared-room guest runs its own red and sealed doors** (agent-default, 2026-10-27)
- Found by `boss_olrox_alucard_and_richter`: when the partner was the room's authority, a guest Alucard was walled in at the sealed door outside Olrox's room. Doors open only for their own game's player, and the guest got the authority's closed door, tiles included (the room's tiles come with the snapshot since M5). A guest couldn't open any red door either: in real play, whoever entered a room second couldn't leave it through a door until the first player did.
- Now `EntityRedDoor` and `EntitySealedDoor` are on each overlay's list of entities a guest runs itself (`scripts/gen_overlay_table.py`). The local door writes its own tiles after the authority's are copied in. What locks a boss room's door (NZ1's `g_bossDoorsLocked`) lives in the BSS, which the guest still gets from the authority. `guest_blocked_by_closed_door` (M5) checks that a locked boss room stays locked for the guest.
- Cost: each game shows its own door, so a partner can be seen walking through a door that's closed on your screen.
- Considered: the guest asking the authority to open its door. Rejected because a sealed door also steers the player who opens it (it walks them through), so the authority's player would be moved.

**D108: The everyday suite runs in parallel, the long tests before playtest builds** (agent-default, 2026-10-27; Tucker: the suite was slowing development to a halt)
- `harness/run.py` runs each test in its own process, the cores less 4 at once (12 on this PC: a few left for its own use), longest first by the last run's time. The tests that time the host in real time (`run.SOLO`: the mixed soaks' p99) run alone at the end: at 14 at once `mixed_soak_short` measured 1.10 ms against its 1 ms budget. Session tests step a simulated clock, so they're deterministic under load; the tests with real sockets, relays or LAN broadcasts (`run.NETWORK_MODULES`) share one lane. Maria's blob is built once before the workers start.
- **Everyday suite:** everything but the names ending `min` or `_long` (superseded by D138: `full=True`). `run.py --full` adds them and is the check before a playtest build (AGENTS.md).
- **Trimmed, no coverage lost:** `teleport_fuzz` is 60 teleports (200: `teleport_fuzz_long`). The three 72-weapon sweeps are six halves, and Alucard's reference results are committed (`harness/data/hand_items_alucard.json`: item ids and pass/fail flags, no game data), so Richter's and Maria's halves no longer wait for his.
- **Removed:** the M12b spike's `m12b_offhand_like_alucard_{richter,maria}` and `m12b_alucard_baseline`: 6 weapons, passing at 5 of 6, fully covered by the hand-item sweeps (all 72, item by item).
- **Measured (2026-10-27):** 155 tests: about 1.2 h one after another (3300 s of tests plus start-up); in parallel 600 s at 7 at once, 505 s at 10, 486 s at 12 (the default), 454 s at 14. All pass.
- Kept, though large: every boss in every pairing (36 tests, about 30% of the time). Each pairing has found its own bugs (D107), and in parallel they cost minutes.

---
## 2026-10-27: expanded scope (after the comparison with sotn-online-coop)

**D109: Expanded scope and priority order: M12 (v1.0) → M13 → M14 → M15 → M16 → M17 → M18 → M19** (Tucker, 2026-10-27)
- Goal: the best, most open, most durable, most complete and easiest-to-use version of this idea. A similar project appeared (`jweyden/sotn-online-coop`, on SymphonyRecomp: `research.md` → "sotn-online-coop").
- Order: finish M12 into a public v1.0; the partner as a real second player (M13); every pair connects with no server of ours (M14); PvP (M15); Saturn characters (M16); 3+ players (M17, replaces D48); Mac and Linux (M18); widescreen (M19).
- The timeline is extended to fit Pro's limits; Pro stays the budget.

**D110: Boss fights pause when either player opens the menu** (Tucker, 2026-10-27)
- Today's behaviour stays. The other project keeps a boss fight running through the menu; we don't. Guarded by a regression test in M12.

**D111: To the backlog: power tuning, more characters' testing, the Thor's dual screen, community characters** (Tucker, 2026-10-27)
- Tuning and testing more characters is easier with community feedback on a playable build: easy and fun first.
- The Thor's dual screen helps only Thor owners. M10's widescreen part is M19.
- A guide and format for community characters (for example, Soma) is a backlog item.

**D112: Android release keystore, backed up in Tucker's password manager** (Tucker, 2026-10-27; replaces D95)
- Option (a) of STATUS's signing decision. The keystore and its password never go in the repository; the build reads the keystore's path from `env.toml`.
- The last debug-signed build moves the app's saves to shared storage first, so the switch doesn't lose them (`design/M12-v1-release.md`).

**D113: The mod never requires a hosted server; a relay is the last step, and anyone's** (Tucker, 2026-10-27; keeps D74)
- Every pair should connect with no choices by the player. IPv6, router port mapping and port prediction come first; a relay that any player's launcher or anyone's server can run is the last step (`design/M14-relay.md`). Replaces STATUS's "Symmetric NAT" decision.

**D114: v1.0 ships after the first-castle playthrough; the inverted castle is v1.1** (Tucker, 2026-10-27)
- `design/M12-v1-release.md` decision 1. The launch black screen is the 19 s black start (Tucker agreed with the assumption).

**D115: The Mac build ships unsigned, with the steps in the README** (Tucker, 2026-10-27)
- `design/M18-mac-linux.md`: no Apple Developer ID for now.

**D116: The key switch is a USB backup and restore, not an in-app move to shared storage** (agent-default, 2026-10-27; revises D112's migration)
- No APK has ever been published (v0.7.1 has none; v0.11.0 is a draft), so the only debug-signed installs are Tucker's Thor and the test emulators. `android/device.py switch-key` backs up the app's folder over USB, uninstalls, installs the release-signed APK, and puts the folder back.
- Files adb writes into the app's folder are unreadable to the app, and `run-as` can't reach shared storage, so the backup goes into the app's private folder and the app copies it into place at its next start (`android/main.py` `restore`), as its own files. Nothing already there is overwritten.
- **Release-signed builds stay debuggable** (as today's): the tests and this restore use `run-as`. Only someone with USB debugging access to the device can use it.
- Evidence: `android/test_key_switch.py` (emulator, Android 14): every file back with the same contents, owned by the new app, release-signed. `release.py --android` refuses an APK not signed with the release key (checked with the 0.12.0-dev debug APK).

**D117: The launcher ships OpenBIOS built with FASTBOOT; the old build stays for old savestates** (agent-default, 2026-10-27; M12 v1.0 criterion 6)
- Measured in the real launcher (`uxdriver.py startup`): the title came 23.1 s after pressing Solo. Two causes:
  - **The 2× disc read switched itself off at frame 113.** During the BIOS, `g_GameState`'s address holds a 2 for one frame. Now the title has to last 10 frames.
  - **PCSX-Redux's standard OpenBIOS waits about 300 frames (5 s) before starting the disc.** The harness has always used OpenBIOS built with `FASTBOOT=true` (`scripts/bootstrap.sh`, the same source and licence), and all its tests run on it. After the disc's program starts, the two are identical (frame for frame).
- Now: **a picture 0.4 s after pressing Solo, the title at 18.2 s** (was 23.1 s; target 20 s).
- The release and the APK ship it as `bios/openbios-fast.bin`, the default. PCSX-Redux's `openbios.bin` stays beside it: a savestate holds the BIOS's RAM, so it only loads on the BIOS that made it. Each new savestate pair gets a `.bios` note; "Go back to a moment" boots the BIOS it names, and pairs from before 0.12 (no note) boot the old one (or the player's own BIOS, if they chose one). Debug starts are kept per BIOS (`<disc>@<bios>`), so they're remade once.
- Our disc still reaches the title 84 frames (1.4 s) after retail (the co-op module and Richter loading). Left as is.

**D118: Maria keeps her guardian when she picks up a Bible** (agent-default, 2026-10-27; found by `subweapons_maria`)
- The Maria port's glue (`mods/mariapsp-forpsx/maria.c`, upstream) turns Alucard's subweapons into her guardians: dagger → cat, axe → cardinal, holy water → turtle, vibhuti → dragon. The cross, stopwatch, rebound stone and agunea keep the guardian she has and give a heart back. The **bible** was mapped to none: picking one up left her nothing to throw.
- Now the bible is like the other four (`patches/sotn-decomp.patch`, one hunk). Considered: mapping the five to the doll (her fifth guardian), which isn't selectable in the port and would need its graphics loaded.

**D119: "Every room, every character" is proved by movement envelopes, not a tile planner** (agent-default, 2026-10-27; changes the method of `design/M12-v1-release.md` option B)
- If, with the same relics, Richter and Maria jump at least as high and as far as Alucard, every room Alucard can cross with those relics they can cross too. The room's other gates have per-character tests already (mist grates, low gaps, poison water; blue doors and the ferryman read only the relic). `movement_envelope_{richter,maria}` measures each relic step against Alucard's from the same spot.
- **Why:** a collision-tile planner with each character's physics is several usage windows and its own source of false results; the envelope is one test, measured in the real game.
- It found two gaps (a decision for Tucker, STATUS): with Gravity Boots, Maria's high jump reaches 191 px and Richter's 261 px against Alucard's 331 px; with the Leap Stone only, Richter's backflip adds little height (63 px against 101 px). Climbing with the Soul of Bat is unlimited for both.

**D120: The first-castle playthrough is chained by boss, with teleports between** (agent-default, 2026-10-27; `design/M12-v1-release.md` work item 4)
- `boss_chain_first_castle_long`: both games play the 12 bosses in route order, carrying what they earn; between bosses, the teleport, and that stretch's relics and story flags. Walking the routes is left to the gate and movement tests (D119): scripted routes for every stretch would be several usage windows and brittle.
- Time-attack records are reported, not asserted: a scripted kill can skip the death sequence that writes one.

**D121: Everything planned for 1.0 ships now as 0.12.0, the public beta; 1.0 after playtesters' feedback** (Tucker, 2026-10-27)
- A normal GitHub release, not a "pre-release": the README's download links use `releases/latest`, which skips pre-releases. The notes say it's the beta and ask for feedback (GitHub issues, F9 reports).

**D123: Online play connects the way Slippi does: direct, plus what to try when it fails; no relays** (Tucker, 2026-10-28; cuts down `design/M14-relay.md`)
- The game tries a direct connection (hole punching, the LAN broadcast) and asks the router to open its port (UPnP IGD, NAT-PMP). When nothing works, the lobby says what either player can do: turn on UPnP, forward UDP 47811, or use another network (not a phone hotspot).
- Options considered: launchers relaying for each other, opt-in or on by default (each helper's public IP is posted on a public ntfy topic); community relays listed in the repo (may be none at launch). Rejected as complexity for a few percent of pairs. Slippi and Dolphin netplay run no relays; games with relays get them from a platform (Steam, Epic) or a paid server (RetroArch), against D74.
- `link/relay.py` and the transport's relay mode stay, marked unused and still tested: a starting point for an invested player to run their own (`COOP_RELAYS`). IPv6 and port prediction are deferred until playtest reports say how often pairs get stuck.
**D122: Richter and Maria get extra jumps, not higher jumps** (Tucker, 2026-10-27; closes the gaps D119 found)
- Each of the Leap Stone and the Gravity Boots gives Richter and Maria one jump in the air, refilled on landing (`g_CoopAirJumps`, `COOP_AIR_JUMPS` in `characters/richter-ps1/coop_ric.h`). The jump heights stay as they are.
- Richter's backflip keeps its vanilla moment (jump again just after leaving the ground) and costs one; any other press in the air, or falling off a ledge, is a plain jump. Maria's double jump is her Leap Stone jump, and her Gravity Boots jump is her own high jump, done in the air (her double jump alone left her 105 px short); a press uses the double jump first, Up asks for the high jump. The Soul of Bat's climbing re-arm is unchanged.
- Measured (`movement_envelope_*`): with the Leap Stone, Richter 121 px, Maria 104, Alucard 106; with the Gravity Boots too, Richter 375, Maria 425, Alucard 375.

**D124: The partner's body draws its own attacks; a hand weapon that isn't ours comes from the link** (agent-default, 2026-10-28; `design/M13-partner-player.md` step 1)
- The body gets the partner's status (stats, level, equipment) from its host, so DRA's own code (subweapons, spells, poses) runs right in it. The partner's attack sprites and primitives from the link (M12) aren't placed while the body is shown: they doubled its own.
- A hand weapon different from this player's runs from the partner's weapon overlay, which isn't in this game. The body strikes the poses (DRA's), its weapon entity is dropped by our overlay, and the partner's real swing is drawn from the link (weapons.c, D106) at the body's spot.
- Options considered: swapping the partner's overlay into 0x8017A000 around the body's frame and drawing (12 KB a hand, both ways, twice a frame during attacks, and a FlushCache each time: costly on Android's recompiler, and the sheet would still need the VRAM bank). Reversible: the swap can come later with the VRAM bank (step 2).

**D125: VRAM's second bank is addressed by spare bits; every platform ships our own core build** (agent-default, 2026-10-28; `design/M13-partner-player.md` step 2)
- Uploads and fills: bit 9 of y (the PS1 masks it away, so retail code never sets it). Texture reads: bit 14 of the texpage (unused by the GPU in polygon attributes and E1). Palettes: bit 15 of the clut (rows 512 and up). Separate texture and palette flags, so a partner of the same character can keep using player 1's palettes. Software renderer only (the hardware renderers ignore the bank).
- Savestates: version 58, 12 MB with both banks; version 57 states load with an empty second bank.
- The Windows DLL and the Android cores were downloaded builds of a newer SwanStation than our pinned Linux one, so a Windows savestate didn't load in the harness (Tucker's 0.12.0 report). Now all three are built from the pinned source plus our patch (MinGW for Windows, the NDK for Android). `harness/core_check.py` checks a build: Linux and Windows give identical RAM and VRAM hashes.
- Options considered: a second VRAM array selected by a GPU register (state outside the primitives, wrong for the ordering table); keeping the page-to-the-left workaround (no room for other characters, weapons or familiars).

**D126: A new castle is named when it's made; the Join box takes only a code from the clipboard** (Tucker asked for both, 2026-10-28; the details agent-default)
- **Naming:** "New castle" (Solo, Couch, Host) opens a name box (24 characters). Left empty, or A on a controller, the castle takes SOTN's name entry name at its first save (M11). Couch asks after both players are ready. The list marks copies kept from a partner "your partner's".
- **Why Tucker didn't know where names came from:** his PC's "test" castle (Oct 25) was named at SOTN's name entry. The Thor kept a copy when it joined. Hosting that copy today gave the PC `test_… (2)`, because the PC had played its own copy since (M11's copy rule). This is working as designed, but it wasn't visible.
- **Join box:** it was pre-filled with the first 24 characters of the clipboard, whatever that was, and Ctrl+V / Square pasted all of it. Now `link/rendezvous.find_connect_code` takes only a room code, connect code or ip:port found in the clipboard (or the whole clipboard if it is one, in any case), and otherwise nothing.
- Options considered for naming: a name only from SOTN's entry (the M11 design; Tucker wants to name it up front); a required name (blocks controller-only couch play).

**D127: Test castles: one outside each boss and before each story scene, played as fresh copies** (Tucker asked, 2026-10-28; the details agent-default)
- **Contents:** 18 for the first castle (12 bosses, 6 scenes, in story order), made with the debug starts from the player's own disc: the same progress (level, gear, relics, flags, bosses beaten), plus a joint save of it. They're listed under "Test castles" in every castle list (Solo, Couch, Host). Picking one plays a fresh copy, a normal castle named after it, so the set stays as made.
- **Where they start:** a joint save alone loads in the room's middle, which can skip a scene's trigger. So the castle keeps its exact start (stage, room, x, y), and both games arrive there once the save has loaded. Online, the host's `load_save` carries the start to the joiner. The start lasts until the first joint save, so until then, Continue and a both-dead reload also put players back at the door.
- **They're joint saves, not savestates:** they work with any BIOS and any build. The joiner of a hosted one gets a copy, as with any castle (Android can't make them itself).
- **Not yet:** the inverted castle (its bosses and scenes need their own progress tables and checks).
- Options considered: savestates in the Savestates menu (couch only, tied to the BIOS and build, can't be hosted); a joint save alone (the wrong spot in the room).


**D128: The partner's body is always on and tinted; what its frame changes in our game is put back** (agent-default, 2026-10-29; `design/M13-partner-player.md` steps 4–5)
- **Always on:** the body (the partner run by their own character's code in our game) is how the partner is drawn; M12's puppet is removed. `OPT_PARTNER_SIM` is only the spike's switch now.
- **Tint:** raw-texture polygons of the body are drawn blue-grey (0x58, 0x68, 0xA8), so two of the same character can be told apart. Easy to change or put behind a setting.
- **Isolation:** the body's frame must leave our game as it was. Around each frame: weapon and familiar overlay headers stubbed, sprite banks 0x10–0x17 and a list of DRA statics swapped, the BIOS `rand()` seed exchanged, the screen-flash countdown kept, entities it made in our weapon slots (≥0xD0) destroyed, its sound commands (music, XA voices) taken back. No body during loads (until the load's `Engine_Init` has run), card saves, or outside `Play_Default`.
- **Why the load rule matters:** a body made in the frame before `Engine_Init` lost its primitives to the init and wrote through NULL into the BIOS's low RAM; player 1's controller died (`char_select_session`).
- Options considered: a body only while the partner is in view (needs the puppet kept); running the body in a separate save-and-restore of all of DRA's RAM (too slow: hundreds of KB a frame).

**D129: The partner's body costs about 45–60 scanlines a frame: one swap, and its primitives drawn in the game's own pass** (agent-default, 2026-10-29; `design/M13-partner-player.md` step 5)
- **Found by `mixed_soak_10min`:** with the body, the busy entrance hall missed 5% of frames with two Alucards and 16% with Richter and Maria (1% before M13). The body cost 73 scanlines (of 263) a frame, and up to 110 for a partner of another character.
- **One swap:** the body's update and drawing run together, after player 1's `RenderEntities`, in one swap in and out (each swap is some 12 scanlines).
- **No pass of its own:** a partner of another character drew its primitives (Richter's whip, effects) in a second `RenderPrimitives` with every other primitive hidden and shown again: 40 scanlines. Now its textured primitives carry the bank's texture bit into the game's own pass, and a new DRA hook after the frame's `RenderPrimitives` (`CoopRenderPrimitives`, a retargeted call: size-neutral, D33) gives those polygons the bank's palettes and takes the bit off again.
- **Result (1,200 frames of random fighting in the hall):** missed frames 199/212 → 10/23 (two Alucards), 299/352 → 3/8 (Richter and Maria); the body costs about 45 scanlines (p50), at most about 85.
- **Side effect:** the body's update now runs after player 1's drawing instead of before. It only touches its own swapped slots, so nothing on screen changes.
- **Two writes through NULL into the BIOS's RAM** (player 1's controller died for good) showed up with the new timing and are fixed: (1) a body of another character than player 1 now has its own afterimage slots (1-3: no entity id, so they weren't swapped): shared, Alucard's afterimage code (8 primitives) walked Richter's or Maria's chain (6) off its end. A body of the same character still shares them, as before: separating those broke the Doppleganger and the prologue. (2) `WeaponsOn` puts back only the weapon-header words still stubbed: a weapon program the disc finished loading during the body's frame had its new header overwritten with the old one.
- **Also:** the link's pad is taken after Alucard's spell shortcut has played its input, so a spell cast from the stick shows on the partner's screen; each player's one-button-moves setting goes in presence (`FLIP_SHORTCUTS`), and the body runs with the partner's.
- Options considered: a cheaper swap only (most slots are already skipped when empty); drawing the body every other frame (visible); `RenderPrimitives`' menu-only mode for our pass (it also drops the screen-shake offset and redraws the game's own menu primitives).

**D130: Killing Richter ends the game for both players** (Tucker decided, 2026-10-30: "he dies for both, sync up on cutscenes"; the mechanism agent-default)
- **Why it needed work:** killing him sets no castle flag (the game just ends), so the partner's game brought him back at full HP and replayed his intro.
- **How:** the game whose Richter dies tells the partner's (`EV_KILLED`, b 0). Until it leaves play, Richter is gone in that game too: one in its own world is killed the way hit detection kills him, so its own death scene plays a few frames after the partner's. The first game to enter the ending says so (b 1) and the other follows into the same ending (`D_800978B4` by castle flag 0xD8, as BO6's actor sets it). That covers a partner that can't play the scene itself: dead, elsewhere, or a guest whose room split.
- **What's turned off meanwhile:** pulls (boss and cutscene), the scene holds, and respawning at the partner. An arrival reloads his room, which brought a fresh Richter and his intro, and killing him during the intro doesn't take. A dead player waits for the ending instead of going to Game Over (up to 30 s, then as before).
- **Also fixed (any build where you play as Richter or Maria):** his death freezes the game (`Engine_5`, `unk28` 0xFF) until his death scene lifts it. DRA's US build runs stage entities in that freeze only for Alucard, so as Richter or Maria the scene never started and the game stayed frozen. The module runs them (`character.c`).
- Not covered: freeing him (the Holy Glasses, Shaft's orb), which leads to the inverted castle (out of v1.0, D114).
- Options considered: a partner pulled into the killer's scene (it reloads the room: a fresh Richter); a shared "Richter killed" castle flag only (his room empty for the partner, no ending).

**D131: A shared boss fight stays shared, however far apart the cameras are** (agent-default, 2026-10-30)
- **The bug:** a room is shared only while the cameras are within a screen of each other (D50). The Doppleganger's arena is two screens wide, so players at opposite ends split it. The far-apart pull (the Succubus fix) then moved one player to the other, which reloads the room, and the boss fight was gone in both games: no boss, no kill. `boss_aggro_switches` had failed since the M13 fixtures because of this, not because of aggro.
- **Choice:** while a boss is alive in a shared room (either game's presence), the share holds at any camera distance. Forming a share still needs the cameras near.
- **Options considered:** a wider camera limit (arenas vary, it only moves the edge); keeping the boss through the reload (each game would still fight its own copy after a split).
- **Risk:** entities that cull themselves outside the authority's camera (some projectiles) may vanish before they reach a guest at the far end. The test's boss hits both players at opposite ends; per-boss checks belong to playtests.
- **Found through it (2026-10-30 evening):** Olrox's second form (enemy 56, 800 HP) wasn't in the boss list, so it had normal HP, no aggro and no boss rules; added. Before D131 the chain test (`boss_chain_first_castle_long`) passed only because the split-and-reload tore his fight down. The test now also keeps both players healed while it waits for a boss's record: its scripted kill (the bot can't finish Olrox) skips his death, and his unkillable parts (enemy 55) stay and hurt.
- **Aggro itself (D47, D62) is unchanged:** a 50% re-roll every 3 s. Tucker, 2026-10-30: switching is needed for balance; timed or per-attack, either works.

**D132: PvP hits come from the attacker's real hitboxes, sent over the link** (agent-default, 2026-10-30; M15)
- **Choice:** each game sends its player's attack hitboxes every frame (`HITS`, `CoopHit`: slots 1–63 with an attack that would hit an enemy). The victim's game tests them against its own player before its update, as the stage's hit detection does for an enemy (`PLAYER.hitPoints`, `hitParams`, `hitFlags`, `unkB8`), and its player code does the rest. The hitboxes are moved by the body's offset, so they line up with what's drawn. Still the design's "victim decides" (option A).
- **Instead of** the design's copies of the simulated body's attacks in spare effect slots: the body never runs its hand weapon (its overlay isn't loaded here; `weapons.c` draws the real swing), so hand weapons had no hitbox, and the real data is right for every character, stat and weapon. No effect slots are taken.
- **Details:** a player's attack has no damage kind (an enemy's low 5 bits of `attackElement`), so a PvP hit is `DAMAGEKIND_1` (a plain knocked-back hit) with the attack's elements: the victim's resistances apply. Each received list is used for one frame and cleared: a lost "empty" message would otherwise leave an attack in place, and it hit again after every invincibility window (found by `online_pvp_lossy`).
- **Off** (not checked): in a boss room (either player's presence), a scene (either), paused, dead or arriving, and in either player's first 3 s in the room.
- **Settings > PvP** (off by default). Couch: both games. Online: the host's setting covers the session (`HELO` `pvp`); the joiner's own is ignored, and its game shows a line saying PvP is on.
- **Not covered by tests:** Maria's guardians, Richter's and Maria's item crashes, and rotated/scaled hitboxes (there are none in SOTN: hitboxes are axis-aligned).

**D133: Arrivals across the two castles; the inverted castle's boss starts outside each door** (agent-default, 2026-10-30; the hardening pass before M16)
- **Bugs fixed (`arrive.c`):** the game reads a teleport's target stage twice (Play_PrepareNextStage, then Engine_Init), each time flipped into the castle the player is in. A teleport or revive from the first castle to a partner in the inverted castle landed in the first castle (RNO1 became NO1); `tele->stageId` is now written relative to the current castle, before and during the load. And an arrival in an inverted room from another stage landed mirrored (x 16 at 497), past the fine placement's reach; the position is now pre-mirrored once the target stage's room table is in. `inverted_teleport_into`, `_out`.
- **Starts (`bossstarts.INVERTED`):** each in the room next to its boss's door (the door cell's room loads the boss's stage, `g_RoomBossTeleports`), so the boss spawns once the partner is linked, with 2x HP. Started inside, it spawned at 1x (HP doubling rightly never changes a live boss) and the first two-Alucard runs fought 1x bosses. Dracula's start is in his stage (the way is Shaft's room); his tests step out and back in.
- **The tests walk into the arena** until the fight's time-attack "visited" bit is set: Akmodan II's and the trio's managers start (and later record the win) only with the player well inside. Inverted bosses must leave their record in both games.
- **Not covered:** Shaft (his room's scene and elevator; a bot doesn't get through), the inverted castle's scenes, its regular stages' walks.

**D134: Dracula falls for both, like Richter** (agent-default, 2026-10-30; extends D130)
- Found by `boss_dracula`: his death scene pulled the partner in, the arrival reloaded his stage, and he came back at full HP with his intro; neither game ended. Now the same rule as Richter's (boss.c): the game whose Dracula dies says so, the other's dies too, no pulls or scene holds, and the first game into the ending tells the other which one (`EV_KILLED` b = 1 | ending << 8; 0 in the high bits from an older build: Richter's rule). A dead player waits up to 80 s for it (his last words take some 4,400 frames). `final_boss_elsewhere_dracula` / `_richter`: the partner, elsewhere in its menu, follows into the same ending.

**D135: Ordinary enemies aren't bosses** (agent-default, 2026-10-30)
- 386 and 389 (the inverted Colosseum's Minotaur and Werewolf: 320 and 280 HP, item drops) were in the boss list: meeting one pulled the partner in from anywhere, blocked teleports and doubled their HP. Dropped.
- The Lesser Demon, Slogra, Gaibon and Karasuman come back in the inverted castle as ordinary enemies (RNZ0, RCHI, RNO2) with their first-castle enemy ids: no boss rules for them there (`OrdinaryHere`), their HP doubling set per castle.

**D136: The test castles ship in the repo and the releases** (Tucker, 2026-10-31: "commit the test castles into the repo somewhere so playtesters have it... make sure it builds into the releases for now"; later, with a stable channel, only the alpha keeps them)
- `launcher/assets/test-castles/`: one joint save per boss and scene start (28: the first castle's and the inverted castle's), with `index.json` (start, order, about). `scripts/export_test_castles.py` makes them from the debug starts (`rebuild_fixtures.sh` runs it); the installer and the APK ship `launcher/assets`, and the launcher installs them under Test castles when the bundle changes (`Castle.install_bundled`).
- **Not game data:** a save is the player's progress (status, settings, castle flags, map), like a shared memory card save, except its memory card header (the game's icon and palette): blanked in the bundle, and the load doesn't read it. `release.py` refuses a build without the 28 or with a header left in; `launcher/test_castles.py` checks the bundle; `test_castles_bundled` loads every one and reaches its boss or scene.
- PvP stays optional: `"pvp": False` in the settings defaults (`launcher/test_settings.py`).

**D137: Boss rush** (Tucker, 2026-10-31: "Boss rush mode... I bet you could add this feature in right now"; the choices agent-default, `docs/design/boss-rush.md`)
- Solo, Couch and Host list **Boss rush** after the test castles: the 22 bosses in story order (first castle, then inverted), each from its test castle's start with that start's progress (not carried over: the fights stay balanced). A beaten boss (its time-attack record; Richter: the module's final-boss flag, before his ending, which a load can't leave) loads both players into the next after 3 s. Both dead: the current boss again. Dracula's ending ends it.
- Launcher-only (`launcher/bossrush.py`) on the joint save's load, so couch and online work as any castle. The run (boss, time in play, splits, best) is kept in the castle: Continue resumes at its boss.
- Tests: `boss_rush_advances`, `_through_richter`, `_finishes`, `uxdriver boss_rush`.

**D138: Three test tiers, one parallel runner, clear names** (its everyday tier superseded by D179) (Tucker, 2026-10-31: "only run a handful of relevant tests when small changes are made. The everyday test should be the quick fully parallelized one... The full suite... reserved for only running before releasing"; the choices agent-default)
- `run.py NAME... / -k WORD` for small changes; `run.py` (everyday, ~10 min) before major commits and PRs; `run.py --full` before releases only. In AGENTS.md (Testing).
- **Tiers are explicit:** `full=True` in `@scenario` / `@session_scenario` (`scenario.FULL_ONLY`), not name endings. Full-only: the soaks, `teleport_fuzz_long`, the two boss chains, the 40 boss pairings (`boss_*_richter_and_maria`, `_alucard_and_richter`; each boss stays everyday with two Alucards, and `mixed_party_boss` keeps a mixed team in a boss fight), 6 of the 9 picture pairings (`partner_pixels_*`; everyday keeps one with each character as A and as B), Richter's and Maria's `hand_items_*` (everyday keeps Alucard's, the reference), 24 of the 31 PvP pairings (everyday keeps each character attacking and attacked and each attack kind once: `session_m15.EVERYDAY`), 4 of the 6 partner-body pairings, 4 of the 6 mixed-party room and progression pairings, and the fuzz (`teleport_fuzz`, `chaos_short`). The everyday suite is CPU-bound (a two-game test is 2-3 processes; 12 at once fill 16 cores), so only less work makes it faster: it went from 274 tests and 12+ minutes to 212 tests (15 of them new: launcher, UI, patcher). What's left is mostly unique: every boss once (22), the boss rush, the scenes.
- **Everything in one runner:** the launcher checks (`launcher_*`), the UI flows (`ui_*`, `uxdriver.py`, in a fresh data folder each) and the patcher's round trip (`patcher_round_trip`: it had been broken since M13 without anyone running it) are tests in `harness/commands.py`, everyday tier, run in parallel with the rest. `ui_startup` (it times the first picture) and `ui_online*` (two launchers in real time) run in the real-time phase.
- **Real-time tests side by side with each other** after the rest, not one by one: a few processes on 16 cores leave their timing alone. Small gain (the 10-minute soak and its baseline still run one after the other, about 7 minutes at the end of `--full`). `mixed_soak_10min` compares itself with `mixed_soak_baseline_10min`'s report, so they're a chain (baseline first); before, it ran first and compared with the previous run's baseline.
- **Names:** no milestone prefixes (193 renamed: `m12_boss_rm_olrox` is `boss_olrox_richter_and_maria`, `m15_pvp_hand_ar` is `pvp_hand_alucard_vs_richter`, `m11_slot2_clone` is `castle_takes_a_second_player`); the docs follow. Names in the docs from before this that never became tests (`m8b_reachability`, ...) are left as written.

**D139: Character builds live in `characters/<name>-<source>/`** (Tucker, 2026-10-31)
`richter/` is now `characters/richter-ps1/` and `maria/` is `characters/maria-dx/`, so another version of a character, such as Saturn Maria (M16), can sit beside them. The name part after the character is the game the version comes from. The folder names are ours alone: the build outputs, patches and the player's files keep their names. All six character outputs are byte-identical after the move.

**D140: One home for each fact; STATUS.md removed** (Tucker, 2026-10-31)
`AGENTS.md` says how we work, `TECHNICAL_SUMMARY.md` what we've built, and `ROADMAP.md` where we are and where we're going, with open decisions and known issues. Decisions go here, and lessons in `research.md`. Git and PRs hold the history, so `STATUS.md`, a 49 KB session log, is gone; what was still true moved to those files. Agents start with less to read.

**D141: No usage budget in the docs** (agent-default, 2026-10-31)
The month target and Claude Pro budget came out of `AGENTS.md`, the roadmap and the PR template, after Tucker removed them from the roadmap and this log. Options: keep them, or keep only the "50% over budget" stop. Reporting problems early covers what mattered.

**D142: Personal setup stays out of the repo** (Tucker, 2026-10-31)
Local paths, the device workflow and playtest sheets moved to the git-ignored `LOCAL.md` and `local/`. Machine paths go in `env.toml`, so `env.example.toml` holds neutral defaults. Older decisions and designs still name the Thor where it shaped a product choice.

**D143: A README in every folder** (Tucker, 2026-11-01)
Each holds one sentence and a table of the folder's files, with vestigial and manual files marked. `.github/` has none, because GitHub would show it instead of the root README (agent-default). Vestigial files stay in place for Tucker to decide on.

**D144: F9 reports are sent by email** (Tucker, 2026-11-01; the provider is an agent-default, pending Tucker)
A Send step after F9 emails the zip to sotncoop@gmail.com, through Resend with a send-only key put in release builds from `env.toml`. Resend's sandbox sender reaches only the account's own address, so a key lifted from the app can only fill that inbox. Options: a Gmail app password in the app (rejected: it opens the whole account to anyone who unpacks the app), and a Cloudflare Worker holding the key (safer, but its free tier's 10 ms of CPU may not cover encoding a report). Home folders and IP addresses are removed from reports. Replaces the private-repo relay in `design/backlog-report-sending.md`.

**D145: The Librarian's scene isn't shared** (agent-default, 2026-11-01)
His scene keeps control for a player's whole visit to the shop, so it no longer counts as a cutscene for the partner: no pull, no hold, no busy flag, even at the first meeting. Options: end the follower's copy when the leader leaves (rejected: the follower is still walked into a shop it didn't choose). `MET_LIBRARIAN` is still shared, so the partner just doesn't watch the meeting.

**D146: A blocked scripted walk hops the obstacle** (agent-default, 2026-11-01)
A walk steered by `padSim` that hasn't moved in 3 seconds hops 64 px up and 16 px on, in any stage. It gets Richter and Maria over the Castle Keep's ledge after Richter's fight, and it's a way out of walks we haven't found yet. Options: give them the jump in that one scene (rejected: it fixes one script), or a rescue menu (still in the backlog).

**D147: What F9 reports keep** (agent-default, 2026-11-01)
Folders and typed names are overwritten at the same length in every file, savestates included. The disc's file name stays, because a savestate won't load without it. `about.json` keeps versions, the OS family, gameplay settings and the number of controllers. Typed names under 3 letters stay in binary files, since their bytes turn up by chance and identify no one. Screenshots can still show what's on screen, which the Send prompt doesn't promise to remove. `session.log` drops the core's messages: libretro.py can't format them.

**D148: One attack at a time for Richter** (Tucker, 2026-11-01)
○ waits for his own attack to end, and Square is ignored until an off-hand swing ends (issue 29). Maria's guardians aren't changed: her attacks run on another system, and no one has reported this for her.

**D149: A muted game with a sequence playing is silent** (agent-default, 2026-11-01)
The Librarian's music is a sequence, not CD audio, and `SsSeqSetVol` left a third of it audible, so the music-muted game sets the voices' master volume to 0 while a sequence plays. Its sound effects go quiet too, for that game, in his shop only.

**D150: GitHub issues track the project** (Tucker, 2026-11-01)
The game is mostly built, and what's left is feature requests and bug fixes, so tracking moves from `ROADMAP.md` to GitHub issues and the tracker board. Agents still write design docs for bigger work, because they're useful to future agents. `ROADMAP.md` keeps the goal and the milestones built so far.

**D151: Richter's and Maria's pause menu shows their own name and portrait** (Tucker, 2026-11-01; how: agent-default)
Their 48×72 cutscene portraits, scaled to the menu's 64×96, are put over Alucard's picture and palette in VRAM while the menu is open, and restored after. The host reads them from the player's disc (`link/portraits.py`), since reading them at boot added 1.2 s and shifted every test start. Without them the menu keeps Alucard's picture.

**D152: Off-hand weapons' palettes live in VRAM's second bank** (agent-default, 2026-11-01)
Richter and Maria use every palette in 0x110-0x13F, so the empty slots the old code looked for never existed, and weapons drew in the character's colours. All 48 weapon palettes now sit in the second bank, reached by palette numbers 0x2D0-0x2FF, which point there only while RenderEntities runs. A stage entity using those numbers would be off-colour for that moment. Options: follow each frame's palette in one borrowed slot (rejected: nothing is free to borrow).

**D153: The castle's front door stays passable for a player still outside** (agent-default, 2026-11-01)
The door shuts for good behind the first player in, and its castle flag and tiles reach the partner, who was shut out for good (playtest: "stuck at the castle courtyard gate"; it hits whoever is second, either character). A player left of the door gets its open tiles each frame (`CastleDoorUpdate`, `module/coop.c`). They walk through a door drawn shut. Options considered: holding the door open until both are through (the scene is the first player's, and the partner may never come); teleporting the partner in (takes control away). Test: `netplay_gate_*`.

**D154: The emulated CPU runs at 200%** (agent-default, 2026-11-01; game feel, so Tucker can overrule it)
The partner's body costs 45–85 of a frame's 263 scanlines. On the playtest's route, the gate room lost up to 11% of its game frames with the body, and 2% without. Doubling the CPU brings the worst room to 1.7%, better than no body at all, and it needs no change to the body or the disc. Compared at 130%, 150% and 200% (`netplay_gate_*`, `realtime.py`): frames kept 99.2%, 99.4%, 99.5%. At 200% the worst half-second on the lab route was 83–90% against 73% at 150%, and the rooms on the gate route became shared sooner (10 s unshared against 33 s). Set in `harness/emu.py`, which the launcher uses too. The cost: rooms where retail slowed down no longer do, and the Android emulator works harder: on the Thor, solo play holds 61 to 62 fps (0.16.1); a two-player session there is unmeasured. Options considered: making the body cheaper again (D129 already took the easy savings); drawing it every other frame (visible).

**D155: What acts for one game's player runs in that game** (agent-default, 2026-11-02)
The 0.14 playtest's stuck players came from the same mistake. Camera limits (`EntityLockCamera`) belong to one game's camera, but a guest only had a copy that never ran, and our targeting patch sent `GetSideToPlayer` to the nearer player, on the authority too. They now run in each game, as doors do, and scenery's `GetSideToPlayer` answers for that game's player. A new entity that reacts to "the player" for that player's own sake belongs on the list in `scripts/gen_overlay_table.py`. Buttons and lifts that a guest must drive for both are still open: #98.

**D156: A guest's hit holds its copy of the enemy until the authority's catches up** (agent-default, 2026-11-02)
Snapshots from before the authority heard of a hit bring the copy back to hittable, so a whip hit it every frame of the round trip: online, Richter did many times his damage ("so OP"). The guest keeps its own invincibility on that slot.

**D157: A boss room is never reloaded for a player already in it** (agent-default, 2026-11-02)
Pulling a far-away player in the same room reloaded that game's fight, and the two games could pull each other for ever (#111). A boss makes the room shared at any camera distance instead.

**D158: A pause doesn't stop the partner** (Tucker, #108, boss fights included; how: agent-default)
The paused game stops sharing the room, and the partner's game runs it. Back from the menu, that game counts as just arrived, so it's the guest and takes the room as it now is.

**D159: Skipping a scene runs it fast** (Tucker, #107; how: agent-default)
The game only allows a skip after it's been seen in a finished game, and only in some stages. With both players asking, each launcher runs the scene at 8x with no picture or sound, which works for every scene and stays in step.

**D160: Every enemy has more health with a partner, 200% by default** (Tucker, #104)
A setting, in tens of %, that the host's value decides online. It replaces 2x for bosses only.

**D161: A new castle skips the title** (Tucker, #109; how: agent-default)
The launcher plays the title's menus through as a player would, on screen. A new castle starts on its rules screen (D162).

**D162: Everything that changes the game is a castle's rule** (Tucker, 2026-11-01: "Each feature that in some way deviates from vanilla game logic needs to be a toggleable option... scoped to the castles"; the list and the details agent-default, `docs/design/M-castle-rules.md`)
- **The rule:** every feature that deviates from vanilla game logic has a setting in the launcher, stored per castle, shared with the partner, and defaulting to how the game plays now. A new feature adds its rule.
- Rules live in `castle.json`, go to the joiner in HELO, and reach the game through mailbox words the host writes every frame. PvP, boss aggro and enemy health (D160) moved here from the app's settings; castles from before keep those values. Options › Open settings, the pause menu and Settings › Castle rules edit them, and online only the host can during a session.
- **Not toggles (agent-default):** castle flags, the map, items and relics, shared rooms, the partner's body, joint saves, and Richter's and Dracula's shared death. Turning one off leaves two games that disagree about the castle.
- **Controls stay per player (agent-default):** shortcuts and spells are about a player's hands. The button remap is a castle rule, as Tucker asked, and applies to both players.
- **Revive off (agent-default):** a fallen player stays down until the partner falls too; then the host reloads as for any double death. A Game Over would have dropped them to the title alone.
- **Merged with 0.15 (agent-default, 2026-11-02):** one rule for all enemies' HP, with a partner and alone: D160's setting and the branch's boss HP sliders are the same thing. Everything from 0.15 that changes the game is either a rule or argued onto the design's list: pausing, scene votes and the fixes are how co-op works; the partner's health bar, tint and spells on triggers are per player. A new castle starts on its rules screen, with no "don't ask again" (test castles and resumed castles skip it).

**D163: A guest's weight and buttons work the authority's solids** (Tucker, #98; how: agent-default)
Buttons and lifts run only in the authority's game and ask about that game's player. The guest's presence names the solid it stands on (`standSlot`). The authority's collision answers "on top", with the guest's buttons in `g_pads[0]`, and puts its own player and buttons back at the next call or the end of the update. Rejected: running these entities in both games, which breaks one authority per room. It reaches only entities that use the collision call.

**D164: Richter's and Maria's fists are Alucard's arm** (Tucker, #123: "NO NEW ART, just re-use alucards arm, potentially with a recolor"; how: agent-default)
A crop of his punch frames from `ARC_F.BIN`, in the puncher's own palette, drawn in both games. No new art, in this or anything else.

**D165: Richter's and Maria's status effects, poison first** (Tucker, #102: all of them, stone and curse can wait; how: agent-default)
Module state, not their player code: timer 0, which Alucard's poison uses, is Richter's flame whip. The rules are Alucard's. The growth rule (`OPT_NO_GROWTH`) turns it off, since it's part of what isn't in their own games.

**D166: Richter's and Maria's damage a second is Alucard's** (Tucker, #114; how: agent-default)
Measured with the same stats on a held target (`damage_rate_*`): Alucard's Short Sword 30 a second, Maria 39, Richter 87. Their attacks' own values go to 20% (the whip, 32 to 6) and 50% (hers, 12 to 6). STR and the +25% relics stay, so by the design's own numbers (`M8b`) they follow Alucard: about 20 a hit at Slogra and 56 at Succubus. Only the plain attack is tuned and tested: subweapons, crashes and off-hand weapons aren't, and only the early game is measured. The growth rule turns this off with the rest.

**D167: A partner hangs onto the bat by following it** (Tucker, #43: option 1 of `design/bat-carry.md`; the details agent-default)
Off by default, as the rule "Hang onto the bat". Each game keeps its own player: the carried one's position follows the bat's in presence, written to `g_PlayerX/Y` as well as the entity, or the camera's copy puts the player back. The bat flies at 60%, cut after the update because its code sets its own speed. Up within 32 by 48 px grabs. Cross, a hit, the bat turning back or standing still on the ground for half a second, and a gap with no room for a body each let go. A door follows by `Arrive` after a second apart, about 3 s in the test. Presence's flipX gained two bits, so the link's layout didn't change.

**D168: Android's sound goes straight to SDL, and frames are paced to the deadline** (agent-default, 2026-11-02, #66)
Measured on the Thor with F9 reports: SDL_mixer's channel queue went silent 31 to 55 times in 90 s, each time with 50 to 180 ms of sound waiting, while frames came every 13 to 19 ms. A queued sound starts only when pygame's end-of-sound callback gets Python's lock, and it sometimes got it late. `launcher/sdlqueue.py` calls SDL_QueueAudio through ctypes instead, from the main thread, with no callback: 0 underruns in the same run. SDL_mixer is shut first, since Android has one audio device, and stays the fallback. pygame's `Clock.tick(60)` waits whole milliseconds, so Android ran 62.5 frames a second, 4% fast; `gameview.Pacer` waits to each 1/60 s deadline on every platform. Options considered: pygame-ce on Android (a new recipe, and its callback is what deadlocked before); longer queued sounds (fewer gaps, not none, and more delay).

**D169: Port prediction and IPv6 candidates** (agent-default, 2026-11-02, #58; D123 deferred both)
A symmetric router that gives out ports in steps (its two STUN answers no more than 16 apart) posts the step, and the partner punches to the next 32 ports. In the NAT simulator that connects a symmetric router to a port-restricted one, the most common home router, which failed before; two symmetric routers, or one that picks ports at random, still fail with D123's advice. IPv6: a second socket on the same port, only for transports listening everywhere, and the global address as a candidate; IPv4 handling and the LAN broadcast are unchanged. Options considered: a dual-stack socket (one socket, but IPv4-mapped addresses everywhere, and broadcasts on it aren't portable); a birthday-style many-port punch for two symmetric routers (hundreds of packets, and still a guess). Untested on real networks: the simulator's sequential ports are the best case.

**D170: The jitter buffer holds the partner back far less** (agent-default, 2026-11-02; Tucker: about half a second between a move and the partner seeing it, in the 0.14 playtest)
`netplay_partner_lag` measures how far behind each game shows the other: the partner's frame counter now, minus the one stamped on the presence being shown. On the playtest connection (30 ms each way, jitter, hitches) the median was 133 ms, of which the jitter buffer (`link/playout.py`) held back 50 to 117 ms; on a LAN it's one frame. The buffer now waits for the 80th percentile of jitter (was the 95th), at most 0.1 s (was 0.25 s), and falls back 0.1 s a second (was 0.02, so one spike held it up for over 10 s): 67 and 50 ms, the same as no buffer at all, with no presence arriving too late. The partner's body runs its own inputs with rollback (M13), so a late presence costs a small correction rather than a hitch. Reports now log round trip, loss, the buffer's delay, late presences and bytes sent once a second, so the next playtest's half second can be traced. Settings > Show ping shows the round trip in the top right while playing online. Not measured on real networks: the simulator's jitter is milder than Wi-Fi at its worst.

**D171: An enemy's item drop is one item, for whoever takes it** (agent-default, 2026-11-05, #156; narrows D37)
D37 shared every `AddToInventory`, so one kill's item gave each player a copy. An item dropped by an enemy (`EntityEquipItemDrop` made by hit detection, no 0x8000 in its params) now goes only to the player who takes it; a guest who touches one collects it in its own game, as with hearts (D66). Placed items and vessels are finds, and stay shared. Options: keep D37 for drops (what the playtesters called a bug), or roll each drop once per player (more items, not fewer).

**D172: Placed finds travel as their castle flag** (agent-default, 2026-11-05, #154)
A placed item or vessel taken in one game reaches the other as the flag it sets, not as an item event: the receiving game gives its player what that flag's pickup holds (`module/collectibles.c`, generated from each stage's `PrizeDrops`). Flags also come back on a reconnect, so a player who took something and quit without saving gets it again, and one who joins late catches up on what was found. A partner back after 5 s of silence is sent every flag again. Options: copying the host's whole inventory on join (overwrites what the joiner used or bought), or a ledger of finds in the joint save (a format change).

**D173: Start skips the prologue's text crawl, for each player alone** (agent-default, 2026-11-05, #159; Tucker asked for it as a skippable scene)
The game skips the crawl only once it's been seen or the game finished, and every new castle has a fresh card. Start now skips it as the game's own skip does (step 16, the fade-out). It's each player's own: the crawl isn't shared and nobody waits on it, so the scene vote (issue 107) would only make one player wait for the other.

**D174: The randomizer is the first supported mod, layered on the player's machine** (Tucker, 2026-11-05: the randomizer first and only, double Alucard first; how: agent-default, #144)
The player randomizes their own disc on sotn.io (or brings a seed's `.ppf`), and the launcher merges three discs locally: retail, theirs and the co-op disc (`patcher/randomizer.py`, `layer.py`). Nothing of the game or the randomizer is shipped. Options: run the randomizer inside the app (node and its UI in ours, and its updates); a patch per randomizer release (it makes a different disc per seed, so it can't work). The seven presets whose `FrameHook` takes the instruction co-op redirects get co-op's version moved into their trampoline (`layer.relocate`). Design: `design/M20-randomizer.md`.

**D175: One randomized disc at a time, in Game files; each castle keeps its seed** (agent-default, 2026-11-06, #144) *(replaced by D195: game discs)*
Settings › Game files › Randomizer chooses the randomized disc and turns it on or off. New castles use it, and keep the seed in `castle.json` (`mod`), and opening one on another disc asks first. HELO carries the seed (`mod`), so partners on different seeds are told both. Options: a disc per castle, picked at New castle (the online joiner boots its game before it knows the host's castle, so it would need a restart mid-connect); a randomizer switch per session. Reversible: the castle already records its seed.

**D176: Placed finds give the item the disc holds, not retail's** (agent-default, 2026-11-06, #144; amends D172)
The randomizer moves items by rewriting each stage's `PrizeDrops`, and D172's table came from retail, so about 300 of 740 finds would have given the partner the wrong item. The table is tagged (`COOPCLT1`) in `COOP.BIN`, and layering remakes it from the disc's own `PrizeDrops` (`layer.adapt`, positions in `patcher/collectibles.json`). On retail it reproduces the built table exactly (`patcher_layer`). Options: send the item with each find (lost for finds caught up after a reconnect, which carry only flags); read `PrizeDrops` at run time (only the loaded stage's is in RAM).

**D177: "Relics teach Richter and Maria" off gives them every move from the start** (Tucker, 2026-11-06, #168)
Off used to mean they learn nothing, so a castle with it off had no slide or rolling attack for Maria. Now off means every move a relic would teach is theirs at once (`COOP_CAN` in `characters/richter-ps1/coop_ric.h`, which Maria shares). Extra jumps keep their own rule.


**D178: "Use Alucard's stats" is its own rule, apart from levelling up** (Tucker, 2026-11-07: an optional launcher rule, and every character-balance change optional and modular; the split: agent-default, #160)
"Richter and Maria grow" was one switch for levels, STR and INT in their attacks, and poison. It's now two: **level up** (`OPT_NO_GROWTH`: XP gives levels) and **use Alucard's stats** (`OPT_NO_ALUCARD_STATS`: STR and INT in their attacks, poison, and Alucard's damage rules on hits they take: weakness, resistance, immunity, then defense, at least 1, in `progress.c`'s `TheirDefense`). Both default on. A castle saved before the split with growth off gets both off. Options: defense under the growth switch (Tucker: no, its own rule); a switch per stat (more switches than anyone will use; split later if asked).

**D179: Tests by category; a small, earned PR gate; nothing reruns on the same build** (Tucker, 2026-11-07: "only run the relevant test categories... when you're ready to make a PR run the everyday suite. For releases, run the full suite"; supersedes D138's everyday tier)
`harness/categories.py` puts every test in categories (richter, maria, bosses, network and so on) and maps source files to them. `run.py -c CAT` and `run.py --changed` run only those. The PR gate (`categories.EVERYDAY`, 125 tests, about 5 minutes) holds the tests that have caught a bug on their own, plus a quick one or two per category. The old everyday tier was 343 tests and 14 minutes, and 277 of them had never failed alone in any recorded run since 2026-10-18 (session transcripts mined for `FAIL` lines). The runner skips a test that passed after the disc and the sources last changed (`--again` overrides), and logs every result to `.env/out/history.jsonl` for `run.py --history`. Options: drop the never-failed tests (they guard what's built, so they stay in their categories and `--full`); compute the gate from history automatically (it would drift silently; a list in the repo is reviewed in PRs).

**D180: Other mods' characters join next to ours; Ultimate Maria first** (Tucker, 2026-11-07: keep Co-op Richter and Maria, add SOTN Ultimate's as Ultimate Richter and Maria, "giving players options is always best"; how: agent-default, #182)
Ours are now **Co-op Richter** and **Co-op Maria**. **Ultimate Maria** (`CHAR_ULT_MARIA`, `characters/maria-ultimate`) is SOTN Ultimate's glue on upstream's `src/maria`, built without `COOP_MARIA`, so she plays as that mod built her: none of the co-op characters' rules apply (levels, Alucard's stats, relic moves, extra jumps, off-hand weapons, familiars, poison: `CHAR_COOP` in the module). Its three hooks in Ultimate's own DRA have stand-ins, because ours must stay size-neutral: her icons go over DRA's table, the module calls her two-icon HUD at `0x8013C7F8`, and her flags use the same spare save-name byte. Left out for now: Ultimate's voice layout, which needs retail Richter's sound bank from the PS1 disc in our patch, and the PSP item-drop frames, which come from the PSP's DRA, a file our patch doesn't read yet. She uses Co-op Maria's voice bank, and her drops show the PS1 art. Both Marias are in one `maria.blob` (982 KB of the 1 MB before `COOPRIC_ADDR`). **Ultimate Richter** is only the Saturn coat on retail Richter, and it needs the Saturn disc, which the dev machine doesn't have yet.

**D181: Saturn Maria is made on the player's machine, from their Saturn disc** (Tucker, 2026-11-07: Saturn Maria next, with SOTN Ultimate's converters in the launcher; the rest: agent-default, #185)
Her art isn't in any disc file, so no patch can copy it. Her build ships with each of the 946 arrays her art fills zeroed (as Ultimate's own release does), and `launcher/saturn_maria.py`, a Python port of Ultimate's `mar_assets.ts`, fills them from the player's disc. Each array and each Saturn file is checked against an MD5. The disc must be the Redump original: a translation is refused in words. Her code is upstream's `src/ric` plus Ultimate's changes as a patch (`ultimate-ric.patch`), built by our toolchain with her code in the 8 MB. Memory: the blobs move to `0x80300000` (1.75 MB for three Marias, to Ultimate Maria's partner build at `0x804C0000`), and her partner build runs at `0x80200000`, since the partner space is 256 KB and she needs 300. Her HUD (D182) and sounds (D183) came after.

**D182: Saturn Maria's own HUD is drawn by her overlay** (agent-default, 2026-11-07, #185)
Ultimate draws her Saturn HUD from its DRA, in place of Richter's. Our DRA has no room for that, so her overlay draws it: the module calls `CoopSatMarHud` (`0x8013C588`) each frame after DRA's HUD, and it hides Richter's sprites and draws hers on eight of its own. Its art (`mar_hud_vram`) is made from the player's Saturn disc like the rest of her art, and uploaded where Ultimate's disc has it. Her HP bar and digits use palette 0x109, a copy of the Saturn's palette 0. Ultimate's use 0x103, which is mostly black on our disc. Richter's HUD still runs underneath and advances the pause animation, so hers only reads it.

**D183: Saturn Maria's own sounds, synthesized in pure Python from the player's discs** (Tucker, 2026-11-07: pure Python, once; the rest: agent-default, #185)
Her 31 sounds aren't in any disc file as the PS1 plays them. Most are SEQs of the Saturn's `SD_MARI.CRT` played by a synth, and the rest are her voice clips and one PS1 common sound. `launcher/saturn_maria_sounds.py` ports SOTN Ultimate's builder (its Saturn synth, resampler, numpy's pairwise sums) and its `satxa.c` VAG encoder, and builds her two banks on the PS1's `SD_RIH`/`SD_MAR` layout. On the dev disc the result is SOTN Ultimate's `MARIA_SD.BIN`, byte for byte, in about 3 seconds, so the manifest keeps the banks' MD5s and the launcher checks them. The blob's two spare words carry the second bank's sizes. The module sends both banks after her load, and while she's loaded it sets her priorities and Seiryuu's loop channels, as Ultimate's DRA does.

**D184: Ultimate Richter is retail Richter in the Saturn's coat, made on the player's machine** (Tucker, 2026-11-07: "the coat"; how: agent-default, #185)
SOTN Ultimate's Richter is its RIC.BIN with the sprite sheet redrawn from the Saturn's coat (RICHTER2.PRG/CHR, RIC_W2.CHR), plus a block of recoloured palettes and the coat-sleeved arm that its DRA uploads. `launcher/saturn_richter.py` ports its converter (`ric2.ts`), and on the dev discs it gives Ultimate's `RIC2.BIN`, byte for byte, in about 13 s. His code is retail's, so nothing of ours ships for him: his blob is the converted RIC.BIN up to its last change (96 KB), which the module copies over the retail load. It then uploads his palettes and arm (`CharacterRicCoat`). Retail code can't run anywhere but `0x8013C000`, so as the partner he runs our Richter's partner build with his coat's sprite table and colours. That means his partner body follows our Richter's co-op rules, not retail's, and the presence snaps it to where he is. Its two moved frames keep Richter's offsets. The JP flame-whip fix Ultimate's own Richter has is left out: it plays as retail.


**D185: An F9 report holds the reporter's game online** (agent-default, 2026-11-08, #192, #193)
Online, the report's boxes ran the game on with no buttons held, so the partner's link never stalled (playtest 0.14). Players died while typing, and Game Over went on to the title. Options: pause both games (the 0.14 complaint), press the game's own Start (a vote to skip in scenes, a no-op on the map), or hold the game in the module. Chosen: the app sets `CONTROL_HOLD` while the boxes are up. The module skips `UpdateGame` as it does while a card is written, keeps the link running, and reports the game as paused, so the partner takes a shared room (D158) and this game comes back as its guest.

**D186: Richter's and Maria's gear effects, done by the module** (agent-default, 2026-11-08, #197, #200, #202)
Alucard's code does what the faerie's potion, Healing Mail, Blood Cloak and the Library Card need, and theirs doesn't. The module now does it for them, with Alucard's amounts. Healing Mail heals while they walk or run on the ground (only his walk sets the bit his check reads). The Library Card warps at once, without Alucard's teleport effect, which is his entity. Fury Plate and the other special gear are still open (#202).

**D187: A pose Maria doesn't have is drawn as her stand; her owl moves out of the weapon sheet's way** (agent-default, 2026-11-09, #203, #209)
- Scenes set the player's frame from Alucard's numbering (the Colosseum's Richter scene: 0xBF). Richter's table has those numbers (a wrong pose); Maria's has 123 frames, and reading past its end garbled the arena. While entities are drawn, any frame of hers past 123 becomes her stand (68), in her game and in the partner's. Considered: her own pose per scene (she has no art for most, and we make none), or hiding her (she'd vanish mid-scene).
- Her owl (her □ attack) shared 0x240,0x180 with the off-hand weapon's sheet (D106), on the belief it was unused. It's copied to 0x1C0,0x180, free in every library state (`vram_survey.window_free`), and her owls draw from there while a weapon's sheet is in. Considered: moving the sheet (no other free 64-word-wide spot in the first bank).

**D188: Co-op Maria's familiar draws from VRAM's second bank** (agent-default, 2026-11-09, #208)
- A familiar's graphics share a texture page with her HUD set, turtle and cat, and the first bank has no free page left. In her game they're copied to page 0x100,0x100 of the second bank as they load, her graphics go back, and the familiar draws from the bank: its sprites in a RenderEntities pass of their own (tagged with the bank's texture bit), its primitives switched to that page around RenderPrimitives. The partner's copy of it is taken at the same moment.
- Considered: moving her three graphics instead (only one free 32-word strip in the first bank, now her owl's: D187); the familiar's page in the second bank at its own coordinates (the partner's graphics and familiar are there).

**D189: Every character-balance change is behind a castle rule; Richter's body attacks follow his whip** (Tucker, 2026-11-09: "make sure all these balance modifications are optional in the launcher"; #190 option A; the grouping: agent-default)
- Audit of what co-op changes about Richter and Maria (module, `coop_ric.c`, `coop_maria.c`, the src/ric and src/maria patches). Already behind rules: levels, Alucard's stats, relic moves, extra jumps, off-hand items, familiars. Not behind any: Healing Mail and Blood Cloak (D186), and poison water. Now:
  - **"Richter's and Maria's gear effects"** (new, on; `RULE_NO_GEAR_EFFECTS`): Healing Mail and Blood Cloak. The faerie's potion stays under familiars, the Library Card under off-hand items.
  - **Poison water** goes under "Use Alucard's stats", with poison.
  - **Blade Dash, the slide, the slide kick and the high jump** (#190) were outside D166's tuning and kept INT scaling on top: Blade Dash did 4.3 times the whip. Under "Use Alucard's stats" they now do the whip's damage times their own attack over the whip's (32), his game's ratios (Blade Dash 2.5 times). Off, both are his own game's.
- Left as they are: fixes rather than balance (arena walls, one attack at a time, the Library Card's warp). Maria's guardians and Richter's subweapons keep "INT adds" (D166 didn't tune them; no report yet).

**D190: Maria's run is capped at 6.5 px a frame** (agent-default, 2026-11-09, #172)
- At its 8 px start her run went through a step's wall and out of the room. The cap touches its first four frames (8, 7.6, 7.3, 6.9 become 6.5) and shortens the dash by about 4 px of ~85. Considered: a sub-stepped collision for her run (her own code's collision, bigger change), or starting at 7 (keeps 1 px of margin, loses about 20 px of dash).

**D191: The host trusts nothing from the network, and the mailbox's layout is checked by the build** (agent-default, 2026-11-10; the code audit)
- On main, one malformed datagram stopped a host's frame, and with it the session: a `HELO` that's a JSON list, a presence or `ACK` cut short. A `HELO` is taken from any address, so anyone who could reach the game's port could do it. Now a host drops what it can't read, never unpacks more than the game can hold (a snapshot 0xF000 bytes, a control message 1 MB), and keeps at most 4096 reliable records from ahead of a gap. `link/test_malformed.py` sends each to two linked hosts with no games, in under a second: 17 of its checks fail on the old code. The wire format is unchanged, so `WIRE_VERSION` stays 13.
- In real-time play a failure in the host's frame no longer ends the session: the game's frame comes back, the partner stalls at worst, and the first five failures are in the worker's log (`harness/session.py`'s `link_frame`, `launcher/test_link_errors.py`). Tests step with `step`, which still raises. A worker that dies during a skipped scene's fast frames now gets the crash window, as in any other frame. Considered: showing the player a notice (the partner-gone box already comes up when the partner stops being heard).
- `module/link.h` and `link/mailbox.py` say the mailbox's layout twice, by hand. `module/coop.c` now asserts every offset comment at compile time (`COOP.BIN` is byte-identical with them), and `link/test_layout.py` checks the Python against the header: 31 offsets, 90 constants, 9 sizes. It found one wrong comment (`CoopStatus` is 0x84 bytes, not 0x80). Considered: generating `mailbox.py` from the header (one copy, but a C parser and a build step for the app, for a file that changes a few times a month).
- The module builds without `-Wno-unused-function`: it has no unused functions, and the next one stops the build.
- Deleted, all marked Vestigial with nothing running them: `launcher/play.py`, `launcher/smoke.py`, `scripts/install_launcher.sh`, `harness/power_curve.py`, `harness/session_net.py`, and the notes of two versions never released (0.16.1, 0.16.4). `harness/vram_survey.py` isn't vestigial (Maria's graphics tests use it), and `link/test_portmap.py` is in the runner: their labels are fixed.
- `link/relay.py` and the transport's relay mode are deleted (Tucker, 2026-11-10; reverses D123's last line). Nothing set `COOP_RELAYS`, the relay check sat in the path of every packet, and its encryption was our own. The design stays in `design/M14-relay.md`, and the code in git before this commit.

**D192: The launcher's menus are the game's own, drawn with the player's disc** (Tucker chose the style, 2026-11-10; how: agent-default; `design/launcher-overhaul.md`, #227)
- The menus are drawn in the game's menu font, in windows as its pause menu draws them, with its logo, portraits, save icons, title music (Prayer) and file-select sounds. All of it is read from the player's own disc into their data folder (`launcher/gameart.py`, `gamesound.py`): nothing of the game ships. Where each piece is on the disc: `research.md`.
- They're drawn on a 480x270 canvas of the game's pixels and shown at a whole multiple of it (2x from 960x540, 4x at 1080p), so the pixels stay square and crisp. Options considered: the window's real size with scaled layout (more code in every screen), and the old 1032x532 canvas smoothed to fit (blurs pixel art). A window too small for 2x gets the canvas scaled to fit.
- The cursor is the pause menu's own red bar, pulsing as it does there. The first mock-up had a hand cursor: the game's pause menu has none.
- A castle shows its save's icon, the one the game picked at random when it saved and its file select shows (`SaveInfo.cardIcon`), with the three frames the game plays. A castle not saved yet has none.
- A disc the art can't be read from leaves the menus as they were before (`Launcher.menus` is None). That fallback goes when the last old screen does.
- Couch co-op picks the castle before the players join, as solo and hosting do. The main menu starts on its first item each time. Discs & mods opens the old Game files screen and Options the old Settings until their own screens are built.
- The music loops from where the game loops it (57.7 s in), stops when a game starts, and pauses while the window is in the background. The sounds ignore each tone's envelope, so a tail can differ slightly from the console's.

**D193: Difficulty is a castle setting, damage dealt isn't, and a boss rush is a new castle's mode** (Tucker, 2026-11-10; how: agent-default; `design/launcher-overhaul.md`, #227)
- A castle's settings start with **Difficulty**: Easy, Medium, Hard, Nightmare. Each sets four sliders at once: enemy HP with a partner (100 / 200 / 300 / 400%), enemy HP alone (half of that: agent-default), damage taken (50 / 100 / 150 / 200%) and XP (150 / 100 / 50 / 50%). Medium is what every castle had already, so no castle changes. It isn't stored: a castle's difficulty is whichever row its four values match, else Custom (`rules.difficulty`).
- The **Damage dealt** slider is gone: Tucker would rather enemies have more HP than players' numbers go down. A castle that had changed it is back at 100%. The game's `dealtPct` word stays in the mailbox, always 0 (no module change; removing it is on #224's list), and `rules_damage_dealt`-style tests still drive it through the mailbox.
- A new castle's settings come before it exists, with **Mode**: Story or Boss rush. Boss rush left the bottom of the Load castle list. Back from the settings returns to the castle's name, and nothing is made until Start.
- The settings screen groups the rules under headings and shows a slider as a bar and a rule as the game's own ON / OFF switch (`launcher/ui/screens/castle_settings.py`).

**D194: The first run is the discs screen** (agent-default, 2026-11-10; `design/launcher-overhaul.md`, #227, #213)
- One screen holds all three discs: the PlayStation one (needed) and the PSP and Saturn ones (characters). A file dropped on the window goes to its slot by what's in it (`launcher/discs.py`), and one browsed for in the wrong slot goes to its own and says so. Re-attaching the PlayStation disc that's already there says so instead of making the co-op disc again. On first run only Continue (once the PlayStation disc is there) and Quit leave it.
- Before the disc is attached there's no game art, so this screen draws in the same layout with a system font in the game's font's 8x8 cells (`theme.plain_font`); it changes to the game's own as soon as the disc is in.
- The Randomizer and the BIOS are buttons on this screen until the game discs list and the Options screen take them (the design's steps 7 and 8). The old Game files screen is still there for a disc the art can't be read from.
- Long jobs (making the co-op disc, Maria) still show the old progress screen.
- The lobby shows each character's portrait from the disc: Alucard's pause-menu one, Richter's and Maria's cutscene ones. Saturn Maria and Ultimate Richter have the PlayStation pair's, tinted, until their own are read from the Saturn disc. A locked character has an empty frame and the disc that unlocks them.
- Options lists every item of the window's menu bar except the game-only ones (the pause menu has those) and the ones the main menu has, so a controller, fullscreen and Android reach them all; `launcher/test_ui.py` checks it against `winmenu.MENUS`. It adds Menu music and Menu volume. The menu bar itself stays (Tucker, 2026-11-10).

**D195: Game discs: several, each a recipe of mods, and a castle keeps its own** (Tucker, 2026-11-10: mods live with the discs; how: agent-default; `design/launcher-overhaul.md`, #227, #144)
- A game disc is the co-op disc with mods: a randomizer seed, SOTN Editor's tested hacks, Alternate Scarlet Symphony -Final-, or another `.ppf` (marked untested). The player keeps any number and switches; "Co-op (no mods)" is always there. Castles store theirs ("disc") and switch to it without asking; one from before is matched by its seed in words. The old randomizer setting becomes a game disc, in use if it was on.
- Each is kept small: a randomized disc as the sectors that differ from retail (the player can delete theirs), patches as they are. Its image is made when it's used (2 s to a minute), and only the three used last are kept (540 MB each). The audio track is a hard link to the co-op disc's where the filesystem allows, else a copy. Options considered: one image per disc kept (fills phones), or one image rebuilt on every switch (slow).
- SOTN Editor's hacks ship as the bytes each writes, made from the pinned editor by `harness/make_hack_patches.py`, never the game's (no 32-byte run of them is on the retail disc). Six item hacks write shared code differently together, so they ship as one patch per combination (63); every selection tried is byte for byte the editor's.
- Alternate Scarlet Symphony is downloaded from its author's ASS-F.01 release (the one we tested, checked by SHA-256), so the download counts for them and we don't ship a remix of the whole game. A player can drop their own copy instead.
- Two mods that change one byte differently can't be on one disc: the builder says which two. A mod that changes co-op's own code is refused as before, by name.
- A joiner on another game disc is told the host's. If they have it, one press switches; then the host hosts again (the design had them reconnect to the same room: a refused HELO ends the host's session, so that would need the host to keep waiting, which it doesn't yet).
- The BIOS left the discs screen for Options.

**D196: Everything in one folder, and updates from GitHub** (Tucker, 2026-11-10; how: agent-default; `design/launcher-overhaul.md`, #227, #82)
- The installer asks where (prefilled `C:\Games\sotn-coop`, still no admin rights; a folder the player can't write to is refused) and everything goes there: `app\` and `python\` (the program), `data\` (everything of the player's). An update replaces only `app\` and `python\`; an uninstall asks before deleting `data\`, No by default. A launcher that finds itself installed (`python\pythonw.exe` beside `app\`) uses `data\`; a dev checkout keeps Documents, and Android its own storage.
- Settings keep a path inside the data folder relative to it (`@data/...`), so the folder can be moved to another drive or PC.
- Installed, the player's PlayStation disc is copied into `data\discs` when attached (540 MB), and the co-op disc is made there, so the folder depends on nothing outside it. The PSP and Saturn discs aren't copied: they're read once.
- A player from before has their Documents folder moved in on the first launch: copied, checked file by file, settings' paths rewritten, then the old copy removed and a note left saying where it went. The settings file moves last, so a move cut short is simply done again. A full disk, or a copy that fails, leaves everything where it was, and the old folder stays in use. The old logs stay (this run's are open in the new folder). An update installs into the folder they already have (Inno's previous folder).
- Updates: an installed launcher looks at the latest GitHub release in the background (3 s timeout, at most hourly unless one was found), and the main menu shows the prompt as soon as it's found: what's new (the release notes' items), that saves are safe, Update now or Later. Update now downloads the installer, checks it against the release's `SHA256SUMS.txt`, runs it with `/VERYSILENT /DIR=<this folder>` and quits; the installer starts the launcher again. Help › Check for updates looks now. A dev checkout never looks.
- Android opens the release page instead of installing the APK itself: installing needs a FileProvider and the install permission, which the app doesn't have yet (agent-default; the design said download and hand to the system installer).
- On Android, Options leaves out fullscreen, the folders, the log and the BIOS, and the discs screen says "select to choose" instead of "drop". Links open in the phone's browser.

**D197: Mods on the main menu, as presets; a randomized castle in one click; the player's own settings in the pause menu** (Tucker, 2026-11-10, #232; how: agent-default)
- **Mods** is its own main menu item; **Discs** only attaches discs. A *mod preset* is a game disc (D195) the player names: choose the mods, name it, "Building modded disc". A new castle picks its preset in its settings (Co-op, no mods, by default), and keeps it. Online, partners already compare the disc in words and by its image's CRC in HELO, so two players on different presets don't connect, and are told each other's.
- **A randomized castle in one click**: a preset from the 67 that work with co-op (casual first, "Surprise me", names and descriptions from the randomizer's own preset data, WTFPL, shipped as `patcher/mods/rando-presets.json`), and a random seed unless the player types one. The randomizer (sotnrando, WTFPL) and Node.js are downloaded on first use into the data folder's `tools/` (Tucker chose this over shipping them: the installer stays small): Node by its published SHA-256, the randomizer at the tested commit by a hash of its files' contents (GitHub's zip of a commit isn't promised to be byte-stable), its packages by npm against the lockfile. A PC with Node already uses it. Android can't run Node: there a seed comes from sotn.io as a file, as before.
- **Disc art**: box art is Konami's copyright, not public domain, so it's neither shipped nor downloaded. An attached disc shows art from the player's own disc: the PS1 logo, the PSP game's own icon (`PSP_GAME/ICON0.PNG`), the Saturn characters' portraits.
- **Your settings** (each player's own: sound, what shows while playing, shortcuts and right-stick spells) open from the pause menu, apart from the castle's rules, and from Options. Changes reach the running game at once.
- **Alucard's spells on the right stick** is each player's own switch in Your settings, beside their four spells (Tucker, 2026-11-13: it sat alone in an "Alucard" group of the castle rules). On by default; off, the launcher sends that player's game no stick spells (no module change). A castle's old `stick_spells` rule is ignored.
- Text that runs past its window is caught by the theme, and `launcher/test_screens_fit.py` draws every screen with long content.

**D198: Five characters in the lobby, every co-op feature kept** (Tucker, 2026-11-11, #232)
- Alucard, Richter, Maria (PSP), Maria (Saturn), Richter (Saturn). Our Richter and Maria keep their co-op features (gear, levels, relic moves, Alucard's stats), each a castle rule. Ultimate Maria isn't offered (her character id stays, so old saves load); one remembered from before plays Maria (PSP). No tint on the Saturn pair's portraits. `design/one-richter-one-maria.md` has the analysis.
**D199: Gear's special effects for Richter and Maria** (2026-11-11, #202; how: agent-default)
- Their hits never go through Alucard's HandleDamage, so the module applies its gear there in the same order: an element their gear absorbs heals (with "Alucard's stats", as resistances); with the castle's gear effects on, the Cat-Eye Circlet heals twice a kind-7 hit, the Ballroom Mask takes a fifth off, the Talisman dodges (LCK in 512 per Talisman) with Alucard's 12 frames of invincibility so one hit isn't rolled again every frame, and the Fury Plate raises DEF for 0x200 frames. A dodge shows nothing: Alucard's sparkle is a DRA entity their games don't run.
- Their sub-weapons, as Alucard's: a Heart Broach halves the heart cost (a third with two; crashes unchanged, as his); Brilliant Mail adds 10 to the attack; a Staurolite doubles Richter's holy water and its flames (Alucard's ids 4 and 12). Maria has no holy water. Her +10 goes on each guardian's own value (src/maria/pl_subweapons.c).
- The gear rule reaches their code through g_CoopOptions as OPT_NO_GEAR_EFFECTS (0x10000000): the castle's rule bit stays 0x800, as saved castles have it.
- Alucard-only gear stays so: Axe Lord Armor, Alucart set, Mojo Mail, Mystic Pendant, Secret Boots. Stat, defense and resistance gear already counted for them through make_all.

**D200: Maria's guardians grow with INT, her own attacks with STR** (Tucker, 2026-11-11, #238, both rules; he'd rather they err underpowered early on, since they also get Alucard's weapons)
- Under "Alucard's stats", every guardian attack (src/maria/pl_subweapons.c, which now says so through `g_CoopMarGuardian`) is × (1 + INT / 50), as CoopMarAttack always meant; they had gone through her own attack's rule (half, plus STR).
- Her body's moves (slide kick 20, blade dash 15, high jump 80) scale as her owl does (12: half, plus STR), in proportion to their own value, as Richter's do to his whip's. At the start (STR 14) the slide kick goes from about 22 to 33 and the high jump from 90 to 133; before, they grew with INT. Options considered: × (1 + STR / 50), a smaller change (25 at the start), but it treats her kicks unlike her owl and unlike Richter's.
- The turtle's crash poisons with Gas Cloud again: it never knew it was the turtle's.

**D201: Widescreen's shape** (2026-11-11, #51, design/M19-widescreen.md; how: agent-default, then confirmed by Tucker)
- Widths 352 (16:9), 448 (21:9) and 688 (32:9), keeping the game's pixel shape; 16:9 and 21:9 first, stage by stage, 32:9 once the third VRAM bank is in. In co-op each player sees their own width, and enemies wake for the widest view in a shared room.
- The game's camera isn't changed: it keeps its 256 view, and the wider window slides over it to stay inside the room (room transitions and cutscenes assume a screen x under 256). Rooms narrower than the view show their background layers past their edges rather than black bars.
- Options considered: moving the camera itself (more of the game to change, more to break); square pixels (427 for 16:9: slightly thinner than at 4:3).
- Tucker, 2026-11-11: this is the behaviour he wants (the window waits at a room's edge, so you see the room ahead, and follows once you pass the middle; small rooms show their background). No zooming, and nothing that compromises the pixel art: the picture is shown as the app shows every game picture (whole-pixel enlargement, then fitted to the window), never zoomed or rescaled per room.

**D202: Playtester suggestions for the launcher** (2026-11-11, #249-#254, from playtester zhikajira; Tucker approved each idea, the details are agent-default)
- **Controllers by position:** the bottom face button is Cross on every controller (SDL's `SDL_GAMECONTROLLER_USE_BUTTON_LABELS=0`), so a Switch pad no longer swaps Cross and Circle. Each player then sets their own buttons and keys in Your settings (a page each: select a button, press what you want; a button already in use swaps). Stored in settings as differences from the defaults. Options considered: per-controller profiles (more to explain; a player usually keeps one pad). The castle's Button remap rule stays, for both players at once.
- **Character select:** left / right picks Alucard, Richter or Maria; up / down their version (PlayStation or Saturn Richter, PSP or Saturn Maria), each remembered while you browse. The cards show the characters either side, dimmed, at the art's own size (no scaling, D201's rule).
- **Pages:** Castle settings, Options and Your settings show one group a page, turned with L1 / R1, Q / E or a click on the arrows. Rows before the first group (Start, Mode, Difficulty, Back to the defaults) go on the first page.
- **Installer:** the folder page shows on every install, filled in with the current folder. Choosing another folder copies `data\` there, deletes the old one only once the copy is whole (robocopy's exit code), and removes the old program. The launcher's silent updates stay in place.


**D203: 2.0 is the inverted castle** (2026-11-12, Tucker; replaces D114's "v1.1")
- 1.0 is the first castle with any two characters. 2.0 is the inverted castle with any pairing of characters, every ending working for both players, and no soft locks (#47). The work toward it is resilience first: tests that fail, then fixes.

**D204: Richter's chained backflips go the way the player holds** (Tucker, 2026-11-12, #198, #199; the details are agent-default)
- With Soul of Bat, each backflip after the first turns his back to the held direction, so it carries him that way and he can climb toward a ledge on either side (the Gravity Boots' way in). With nothing held he flips backwards, as ever. The first backflip still needs a standing jump, as in his own game: a jump with a direction held is a forward jump, and Cross again is the Leap Stone's double jump.
- Options considered: facing the held direction (the flip then goes away from it: backwards to what the player asked for); steering through the whole flip (changes his air control, which no relic gives him).

**D205: A full disk never costs a save; save history on Triangle** (2026-11-14, #277, #278, #279; Tucker asked for Triangle, save history and the glyphs, the details are agent-default)
- **Writes:** memory cards, the joint save, castle.json and the menu sound cache are written to a `.tmp` beside them, then replaced. A full disk keeps the last good file; the player is told at most once a minute, and play goes on. Options considered: checking the free space before each write (racy, and still leaves half a file), or a crash (what 1.1.0 did).
- **The disc copy-in** needs twice the disc's size plus 1 GB free (the copy and the co-op disc made from it, and room for saves), removes anything it wrote if it fails, and every start removes a stopped copy's `.part`. Under 500 MB free, the home screen's status line says so.
- **Save history:** Triangle on a controller, H on the keyboard (S is castle settings), or a click on the footer's words, in Load castle. Every moment, newest first, scrolling: the old Savestates screen showed the newest 9.
- **Who plays is asked, never assumed** (#280): the menu bar's Continue and New game ask Solo, Couch co-op or Host online; debug starts and save history ask Solo or Couch co-op. Solo plays A's state in one game; a solo moment on the couch plays A's state in both.
- **The glyphs** are the font's own (`{x}` and the like). A controller's bound face button is shown as the PlayStation glyph at that place: the bottom button is Cross, whatever the pad prints on it.

**D206: Shaft's orb is seen by each player's own Holy Glasses** (2026-11-14, #283; Tucker confirmed: one orb both players fight together, one shared outcome, each seeing it by their own Glasses)
- **The rule:** as in the original game, a player sees the orb, and can hit it, while wearing the Holy Glasses; in a shared room the guest's copy follows the guest's own Glasses (it followed the authority's player's). A hit from the guest lands on the authority's orb whatever the authority's player wears, so the orb's defeat is one, for both.
- **Options considered:** either player's Glasses show it to both (a player without them could take the good path for both, by watching a partner); each player's own (chosen: retail's rule, per player).
- **No shared room during the walk to the warp after Richter's fight** (#285): each game walks its own player (a guest had the partner's walk, left at its last step).


**D207: The status page shows what Richter's and Maria's buttons hit for** (2026-11-15, #204; agent-default)
- Beside □, their own attack as it hits: the whip's or the owl's share plus STR, with Fire of Bat and Force of Echo (`characters/coop_attack.h` holds the numbers both their code and the page use). Beside ○, the attack of the hand ○ uses (the right hand first), 0 if it doesn't hit. DRA's `make_all` calls the module instead of `make_att` (one call for another, so DRA keeps its size), so the equip menu's preview follows the item tried on.
- Options considered: leaving Alucard's per-hand numbers (a thrown weapon showed 57 that their □ never used); a line of its own for the whip (DRA's page has two).

**D208: The partner's body is eased back to its real spot, not snapped** (2026-11-15, #291; agent-default)
- More than 8 px off, it moves an eighth of the way back each frame; more than 96 px off (a door, a teleport), or still off after a second (easing loses to gravity when it stands on a lower floor; a knockback is undone sooner), it's put there. A hit in the partner's own game that its body here doesn't take (a zombie's knockback) made it drift 48 px and snap, three times in eight seconds of running: the "rubber-banding" of the 1.1.1 playtest.
- Options considered: a smaller snap (more, smaller jumps); sending each hit's knockback (the body's hit reaction already follows its HP, but not where the hit came from).

**D209: Richter's and Maria's □ uses the first hand, as Alucard's** (Tucker, 2026-11-17; the details are agent-default)
- □ uses what's in the first hand and ○ what's in the second, as for Alucard. With nothing □ uses in the first hand (empty, or a shield), □ is their own attack (the whip, the owl), so "taking the whip off" is emptying that hand; a two-handed weapon fills both hands, so both buttons swing it and there's no whip. ↑+□ still throws the subweapon whatever the hand holds. Replaces D105's "○ uses the right hand, else the left" and D207's ○ line: the status page's □ line is the first hand's weapon when it holds one.
- **A cost:** with a weapon in the first hand, a special of theirs that ends in □ (Richter's Blade Dash) is that weapon's swing instead.
- **Death can't take the whip or the owl:** they're no item. His scene plays only for Alucard (src/st/no3/cutscene.c), and co-op's catch-up for a player who missed it (`progress.c` RobbedUpdate) takes only Alucard's prologue pieces; any other weapon in their hands stays.
- **VRAM:** Richter and Maria have room for one hand's weapon sheet; the swinging hand's is copied in from the 8MB as its swing starts.
- Options considered: a "Vampire Killer" item in the equip menu (the item table is DRA's, fixed in size, with names, icons and inventory counts per item: too invasive); keeping ○ for both hands (two weapons were never both usable, which is what this fixes).

**D210: F9 shows each game's hitboxes, and what last hurt each player** (2026-11-17; agent-default)
- The report runs three frames of every game with DRA's own hitbox viewer on (`g_DebugEnabled`, `g_DebugHitboxViewMode` 1: half-transparent boxes), no buttons held, keeps each screen as `now/A-hitboxes.png`, and turns the viewer back off. On the couch that's three frames the games wouldn't otherwise have run; online they run anyway. A crash report doesn't do it (the game may be gone).
- `about.json` gets `last_hit` per game: the entity `PLAYER.unkB8` points at (slot, id, update function, stage, place, attack). `scripts/read_report.py` names the function from the stage's map.
- Options considered: a key to toggle the viewer in play (not for players); drawing our own boxes (DRA's are the game's truth).

**D211: 3+ players connect in pairs, each pair as two players do now** (2026-11-17; agent-default, M17 step 3)
- Every game keeps a host and a UDP socket per partner (`mailbox.Partners` gives each host its partner's slot). The room's first player (the one who made the code) is player 0 and hands out the roster; each pair then finds each other as two players do today (STUN, the relay, hole punching), on a topic of its own: the room code and the pair's two numbers.
- A pair that can't reach each other goes through player 0: the datagrams are wrapped and forwarded on the links both already have (design criterion 2).
- Options considered: one socket shared by all partners, told apart by address (one NAT mapping for all, but the transport's STUN, punching, peer learning and simulated internet are per socket today: a rewrite of the part that took longest to get right). Per-pair sockets reuse all of it unchanged; the cost is a NAT mapping per partner, which home routers allow.

**D212: The test suite is cut to the tests that pay** (Tucker, 2026-11-17; which tests stay is agent-default)
- **From 630 tests (13 hours of test time; the release run about 2 hours) to 145 (104 minutes; about 15 with tests side by side).** Across every working copy's history (11,700 runs since 2026-11-07), 532 tests had never failed alone. 483 of them are deleted (91%). Of the 99 that had failed, 96 stay (3 more endings went, below). The 49 never-failed tests that stay are quick, and each guards something nothing else does: the link and launcher unit tests, the patcher, booting, the save room, the shared finds, the online handshake and leaving, PvP's switch, and the bat carry.
- **What went:** the long runs (the 30- and 10-minute soaks, the chaos run, the long teleport fuzz, the first castle's boss chain), the room crawls, every boss one by one and in pairings, the PvP matrix, the two-rooms edge cases, the 72-weapon sweeps, and 8 of the 10 endings (one mixed pair per ending stays). Also the per-mod tests (`session_mods.py`): `mods.py --test` now builds and boots a mod and keeps no discs (2.7 GB less).
- **Why:** test time was the project's biggest cost after Tucker's, and the tests that never fail were most of it. A deleted test is in git if its bug comes back; the time is better spent on new tests where bugs are found.
- **The soaks:** a two-game session runs about 2–3× real time in a full run (the Python hosts and driver each frame), not the 25–30× of one game, so a 30-minute soak took 13 minutes, and its random buttons kept both players near the entrance.
- Options considered: moving them out of the gate only (the Nov 7 cleanup: the full run never got shorter); a rotating subset per release (the same tests that never fail, just less often).

**D213: Difficulty is a choice, Custom shows the sliders, and enemy HP is per player** (Tucker, 2026-11-17; the curve and migration: agent-default, #316)
- **Easy, Medium, Hard, Nightmare or Custom**, stored with the castle. A preset sets enemy HP, damage taken, XP and boss aggro, and hides them; Custom starts from the preset it was on and shows the four sliders. A castle from before reads as the preset its values match, else Custom.
- **Enemy HP is one number, for one player.** The game multiplies it by the players it has heard from in the last 10 s, itself included: 1, 2, 2.75, 3.5 times (the M17 design's curve; `module/boss.c` PLAYERS_HP, `launcher/rules.py` the same). So it follows players arriving and leaving, between boss fights as before (never mid-fight: a boss's HP decides its phases). Two players at Medium is the old 200%, one is the original game.
- Old castles: HP alone becomes the per-player figure; a castle with only "HP with a partner" changed gets half of it.
- Options considered: keeping the two HP sliders and adding more per player count (four sliders nobody would tune); a linear N times (4 players' 400% makes fights drag: each extra player adds less, as their hits overlap); rescaling enemies already alive when a player arrives (an enemy's HP can drive its behaviour, and a fresh room uses the new figure anyway).

**D214: Each partner's body has a VRAM bank, a tint and statics of its own** (2026-11-18; agent-default, M17 step 4)
- **Banks:** partner k's body draws from VRAM bank k + 1 (`link.h` VRAM_BANK_OF and the others): its character's graphics, its sprite uploads, its familiar's sheet and palettes. A partner build's own uploads go to the bank the module names for that body's frame (`g_CoopPartnerVram`, a word in the module's fixed table). Two players: bank 1, as before.
- **Two partners on one character share its partner build** (one per character), so each body keeps the build's statics of its own: the linker scripts put what never changes first (sprite frames, art, rodata), then each body's data, and the BSS; the trailer says where. The build holds the last body that ran it; another's frame exchanges its statics with them (two buffers of 20 KB in the module: three bodies on one build keep two apart). Maria's copy of her palettes (24 KB) stays shared: at worst one Maria's hit flash shows on the other.
- **Tints:** blue, red and green for partners 0, 1 and 2, drawn when a body shares its character with player 1 or with another partner here.
- **Weapon swings:** the window's palette rows are per partner and hand (72 rows), leaving 152 rows of tiles (from 200).
- Options considered: a second copy of each partner build per extra partner (about 230 KB each: no RAM left); swapping a build's whole data (100–135 KB: most of a frame); identifying each changing static by hand (fragile). The split by object file is checked by each partner build's linker script (statics under 20 KB) and by the two-Richters test.

**D215: With three or four players, each rule of play picks the partner it's about** (2026-11-18; agent-default, M17 step 5)
- **Shared rooms:** whoever was in the room first runs it, of everyone sharing it (a tie: the lower player number); the rest are its guests. Two games that settle on the same role, or guests left with nobody running the room, go by player number. Each game's host takes a partner's room snapshot only from the one running its room, and a partner's hits, spawns and drops taken only while that partner is in its room.
- **Enemies aim at the nearest** player sharing the room; **a boss** goes for each player fighting in its room in turn.
- **Arrivals, pulls, scene holds and revives** follow one partner at a time: one fighting a boss, else one leading a scene, else one in this room, else one alive. So a fallen player revives at a living partner, and waits while one fights a boss.
- **Progress:** a partner heard from again after 5 s (one rejoining, or joining for the first time) gets everything sent again, as with two.
- **HUD:** an HP bar and a map cursor for each partner, in their colour.
- Two players: every rule is partner 0's, as before (the gate).
- Not yet for three: the bat carry, standing on a partner, PvP (partner 0 only).
- Options considered: one "main partner" for everything (shared rooms need all of them); a vote among guests for the authority (more messages, and the first-in rule already settles it).
**D216: Streamer mode hides codes where text is drawn** (Tucker asked for it, 2026-11-19, #327; how: agent-default)
- With the setting on, every text the app draws goes through one filter (`launcher/streamer.py`): room codes (any case, with or without the dash), connect codes and IP addresses become "(hidden)", and a code box shows dots. The code is still copied to the clipboard, and the host's pause menu offers "Copy the room code" instead of showing it.
- Options considered: hiding the code at each screen that shows it (misses the next screen someone adds), or a separate "streamer" build of each screen. One filter where text is drawn covers screens that don't exist yet.
- Not done: posting the address lists with ntfy's `Cache: no`. A leaked code is still the risk it guards, and the cost is a joiner waiting up to 20 s for the host's next post.

**D217: A Life or Heart Max Up that isn't a placed find is one find for both** (2026-11-19, #296; agent-default)
- A boss's Life Max Up (`src/st/e_life_up.h`) has no castle flag, so it travels as EV_GRANT, and both games can make one. The partner's grant clears this game's still lying in the same stage, and two taken within 3 s are the same one. Options considered: no grant at all, each player taking their own (in a shared fight only the authority's game has one), or a castle flag of our own per boss (a table to keep).

**D218: Richter and Maria get Alucard's curse and stone** (2026-11-19, #102; the details: agent-default)
- A curse hit lasts his time; a hand's button does nothing while that hand holds something swung (whip, weapon, sub-weapon), but potions, food and Uncurse still work, so a cursed player can cure it. What lands is halved, as under poison. The "Alucard's stats" rule turns it off.
- Stone holds them still until they press buttons 8 times (CON/16 fewer, at least 3), Start and Select aside. His own count (`GetStatusAilmentTimer`) came out near 1 for them, so one stray input broke it: a fixed count plays like his.

**D219: 3-4 players in the app: drop-in rooms, and castle slots that follow players** (Tucker, 2026-11-18: a slot per player, drop-in joining; the details: agent-default, M17 step 6)
- Host and Join by room code always make a Room (`link/mesh.py`), even for two: seats go in join order and the host's seat stays open while it plays. ip:port and connect codes still link two players directly.
- A player is known by a lasting id (`settings.json` `player_id`, sent in HELO), not their seat, which changes with join order. The castle file keeps each slot's id (format 2; format 1 still reads, slot 1 this machine's player as before).
- A save asks every partner; each answer is kept under its player's id, so each machine keeps what it heard (the host all of them). The host's load gives each player their own slot, or a copy of its own to someone new; a player who drops in, or comes back, out of play, gets theirs after 5 s and arrives beside the host.
- Options considered: slots by seat (a returning player could get someone else's save), the host's file only (joiners couldn't host later: M11).

**D220: Three or more players means online, each on their own PC or phone; couch stays two** (Tucker, 2026-11-19)
- M17's couch 2×2 (four emulators and controllers in one window) is dropped. Couch co-op stays two players; three and more play online, one player per machine.

**D221: Up to 4 players is a castle setting, 2 by default** (Tucker, 2026-11-19: "compromises only felt by castles with max players 3 or 4"; the default: agent-default)
- Castle settings' "Max players" (2, 3, 4) caps the room the host makes; a two-player castle never seats a third, so nothing three or four bodies cost (frame time, savestate size, room traffic) reaches it. Options considered: a global option (applies to castles that never wanted it), always 4 (a stranger's drop-in in every castle).

**D222: No Discord status** (Tucker, 2026-11-19)
- A Rich Presence status ("Playing SoTN Co-op") was built and then dropped before release: it needed a Discord application of ours to register. It's in git (coop-m17, 6a71453) if wanted later.

**D223: An off-hand weapon swing lasts 28-40 frames for Richter and Maria** (2026-11-19, #310; agent-default)
- Their swings ran on their own animation (Richter's about 60 frames, Maria's 16) and a press mid-swing brought out the whip or owl as well, so they out-damaged Alucard. Clamped to his length, and presses during a swing are the swing's: within 0.7-1.1x his damage a second (`damage_rate_first_hand_*`).

**D224: Richter and Maria get Alucard's mist form, with Form of Mist** (Tucker, 2026-11-20, #191)
- Their way past the possessed Richter's Hydro Storm (it fills the screen, and they had no answer but an item crash). When Alucard's Form of Mist is found, they can turn to mist as he does, with his button, MP cost and rules; it replaces the Mist Step they borrowed for grates (D84's mapping, `design/M8b-character-balance.md`). Options considered: weakening Hydro Storm for them, invincibility frames on a dodge.

**D225: Soak and startup tests measure play, with real budgets** (2026-11-20, #333, #322; agent-default)
- `mixed_soak_10min` leaves out the 10 s after the test itself sends the players back to the hall (a load, not play), and its frame-cost bar is the budget, p99 under 200 of 263 scanlines (as `crowd_four_in_the_hall`), not "within 5% of two Alucards": a Richter or Maria body runs their whole player code, more than an Alucard body (155 against 135), with no more missed frames.
- `ui_startup`: the app's picture within 1.5 s, and the title by game frames (1300), not the clock: a busy machine or one with no audio device missed 1 s and 20 s by a fraction.

**D226: 16 MB of RAM and a copy engine in our SwanStation, for the partner body's rollback** (Tucker, 2026-11-20: "expand the emulator RAM so we can fit full rollback"; the details: agent-default, #86)
- Our core's 8 MB option now gives 16 MB: the 8 MB more sits at 0x80800000, where a PS1 has nothing, so no retail code sees it. Savestates are v60 (about 23 MB); a v59 or older one loads into the first 8 MB.
- A copy engine at 0x1F802100 (EXP2, unused) copies or exchanges whole words in a few cycles. A Richter body's state is about 45 KB a frame with its statics and primitives: the CPU's own loop took some 20 of a frame's 263 scanlines per partner just to keep it, which full rollback can't afford. `Swap` uses it too. Without it (another emulator), the module copies itself and rollback stays off.
- Rollback (design/rollback.md option A) runs each partner's body up to the frame the partner is at now, guessing buttons that haven't come (the last ones held), and runs again from a wrong guess, its sounds heard once. Re-running stops at 100 scanlines a frame; the body catches up over the next frames. A rollback is given up when a primitive the body gave up was taken since (the presence's pull puts it right).
- Options considered: rollback in the host (it would touch game memory outside the mailbox), prediction without rewinding (option C: corrections show as slides), a CPU overclock for the re-runs (changes the game's own slowdowns: game feel).

**D227: Rollback takes hits by frame, and three of Slippi's tricks** (2026-11-20, #86; Tucker asked for Slippi's tricks; the details: agent-default)
- Each frame's input (`INPT`) carries the player's buttons and its HP after the frame, the last 8 frames in every datagram (Slippi resends what isn't acknowledged). A hit in the partner's own game lands on its body at that frame, and a frame whose hit came late is run again with it. It came from its status before: at most every 10 frames, applied at "now".
- `SUGG` is Slippi's input suggestions: the app sends the buttons when it reads them for a frame, and again whenever they change while it waits for the next (polled every 2 ms), and the partner's body guesses with them instead of the last buttons held. Only while those buttons are what moves the player; real inputs always decide.
- A re-run frame plays only the sounds its first run didn't (Slippi's sound log).
- The partner's swings and hitboxes from its game are placed against where it stood at their own frame, so they stay on the body that runs ahead. They still come at the network's delay, a few frames after the body starts the attack: #343.
- Not taken: Slippi's time sync and delay frames (our games aren't in lockstep, and no player is delayed), its rollback limit and stalls (the body is cosmetic).

**D228: The partner's own sounds are played by the host, and an Alucard body runs its partner's own weapons** (2026-11-20, #344, #343; Tucker: "can we hear partners' attacks?"; the details: agent-default)
- A game's sound memory holds its own character's banks; another character's (Richter's 57 KB) doesn't fit beside them (research.md). The game hands the partner's sounds from those banks to the host, which plays them from that character's bank, read from the disc (SD_ALK, SD_RIH, SD_MAR) or a Marias' blob, mixed into the game's sound (`link/partner_voices.py`, the menus' VAB decoder). No envelope or reverb: the sample as it is, at the game's volume and pan. Options considered: a second sound memory in our core (its voice addresses have no spare bits to choose it), a few of his sounds squeezed into the 20 KB left (the reverb uses it).
- An Alucard body runs its partner's own hand weapons: for its frame the game's one copy of each weapon program is exchanged with the body's own (made from the partner's weapon copy), with that hand's palettes; the sheet and palettes are in the body's VRAM bank. Its swings now move and sound with the body and roll back with it, within a frame of the partner's own. Not while the disc is loading (player 1's own weapon could land in the body's copy). Richter's and Maria's hand weapons go through `offhand.c`, shared with player 1: they're still drawn from the link.

**D229: The app's HTTPS trusts certifi's CA list as well as the system's** (2026-11-21, #351; agent-default)
- Python on Windows reads only the roots already in the Windows store, and Windows adds one there only when its own networking first needs it. A player's PC had never fetched Let's Encrypt's root, so the lobby couldn't reach ntfy.sh. A player's `SSL_CERT_FILE` pointing at curl's `cacert.pem` fixed it, which confirmed the cause. The installer now ships certifi, fresh from pip each release, and `link/tls.py` trusts it alongside the system's store and `SSL_CERT_FILE` (Android's). The bug report uploader uses it too.
- Options considered: certifi in place of the system's store (it would lose roots that antivirus or work networks add), calling Windows' own certificate checks (needs native code), shipping our own `cacert.pem` in the repo (goes stale between pip and us).
- The relay's failure message now names the cause (certificate, DNS, timeout, refused, 429), and reading it after an error backs off from 2 s to 30 s so it doesn't use up ntfy.sh's per-IP limit.

**D230: A shared room's authority widens its stage's windows to the guest's camera across; up and down it stops sharing** (2026-11-21, #355; agent-default)
- A stage spawns, updates and keeps its entities only to 64 px past its own screen, but a room was shared while the cameras were up to 256 px apart. A guest on another screen saw doors and relics missing and enemies frozen, and its hits on a frozen enemy never took. That is likely the Reddit pair's "one of us can't hit". Across, the authority now widens those windows by the cameras' distance, rounded up to 32 px, with widescreen's patcher (`SharedStageExtra`, the larger of it and the view's). Vertically nothing widens them, so the room is shared only while the cameras are within 128 px (112 to start): at 64, a player arriving or falling beside the partner fell through the partner's lift before it could join (shared_room_lift_on_lag).
- Options considered: sharing only within 64 px both ways (hand-overs whenever players spread out across a room), widening the y windows too (their lower bounds share values with x's, so finding them by value isn't safe).

**D231: The guest keeps the pickup icons it's sent** (2026-11-21, #354; agent-default)
- DRA puts every icon slot back from its own record after a menu or the save screen (func_800EB6B4). The guest's record never had the authority's pickups, so they became icon 0, the "NOW MAKING" placeholder. The module now runs that restore itself, `CoopRestoreIcons`, and puts back the pixels and palettes the guest was sent.

**D232: The core's wide band is the framebuffers' 240 lines, and a stuck fall's rescue spot is over solid tiles** (2026-11-22, #359, #364; agent-default)
- The core sent everything a wide view touched in VRAM's lines 0-255 to the second bank. The game keeps its palettes in lines 240-255, and loads read them back, so a readback while wide got zeros: a stage's palettes went black and its tiles drew nothing. The band is now 240 lines, the framebuffers' own.
- The stuck-fall rescue (#336) kept the last spot the player stood on, a lift included. Once the lift had gone, every rescue dropped the player down the shaft again. The spot is now the last one over a solid tile, while in play and not arriving, and it's kept across rooms.

**D233: Rescues for a room bounce, and for a copy that lost its primitives** (2026-11-23, #363, #335; agent-default)
- A room change less than 8 frames of play after the last one is a bounce, and 3 in a row put the player on their last floor spot (D232's). No one walks through doors that fast. The report's loop couldn't be started from a fresh game, so this catches the loop rather than its cause.
- A guest's copy whose primitives couldn't be allocated keeps the authority's primIndex. When the guest takes the room over, such copies are destroyed instead of run (the Spirit Orb hang's evidence: step 9 with no primitives of its own).
- In the lobby, a seated joiner not heard for 5 s gives its seat back (seats are numbered lowest-free). Seats aren't freed in play, where rejoining goes through the old seat.

**D234: A rejoining player skips the Prologue and catches up** (2026-11-22, #356; Tucker chose the skip and the bonus)
- A game in the Prologue while its partner has been in play in the castle for 2 s ends the Prologue the way Dracula's fall does, with Richter at full health, so Alucard keeps the no-damage bonus. With no Dracula time of its own it takes 301 s, which adds nothing (no time counts as the fastest). The crawl is skipped, and once the player is in the castle they join the partner.
- Options: skip with the bonus (chosen), ask the player first, or leave it.
- Catch-up (Tucker: "rejoining characters are caught up"): a resync now also sends relics found, the XP (the one behind takes it), and the boss Life Max Ups taken, as bits in the unused time attack record 31, so they're saved with the castle. A Life Max Up a boss leaves is now that bit, live too, not an EV_GRANT, which also covers #296's two at once. Castle flags (story scenes, Death's robbery), the map, boss kills and placed finds already caught up (D172). Death's robbery now also runs when its flag arrives after the game came into play.
- In the Prologue only the shared Dracula's events apply, and no gold or relics are sent. The Prologue has every relic, and InitStatsAndGear sets Alucard's stats, relics and gold from scratch when it ends. A game coming into the castle from it asks for a resync, and with it the purse.
- Not caught up: consumables and gear an enemy dropped (each player's own, D171), and gold for a rejoin from an older save (gold is pooled by deltas; only a game from the Prologue takes the purse).

**D235: Richter's and Maria's relic-locked moves are explained, not changed** (Tucker, 2026-11-24, #372)
Two players found co-op Maria confusing: □ is her first hand's weapon or else her owl, and the R2 blade dash did nothing until Skill of Wolf. Options were a "Classic Richter and Maria" switch, Classic as the default, or clearer text. Chosen: clearer text. The lobby says "Relics unlock Richter's (Maria's) moves (on by default)" under their names. The rule now reads "Their moves are locked behind obtaining relics". In play, a relic that unlocks one of their moves names it ("Blade dash unlocked": `character.c` MoveNewsUpdate, M8b §3's table), whether they found it or the partner did, and only while the rule is on.

**D236: Maintenance mode: a nightly agent fixes reported bugs, and the goals are trimmed** (Tucker, 2026-11-26)
Tucker is stepping back. A nightly agent on his PC fetches the inbox (F9 reports and Reddit replies), fixes real bugs with a test that fails before and passes after, and publishes a minor release; feature requests wait for Tucker (`design/maintenance-mode.md`). Options considered for where it runs: a cloud schedule (it can't: the tests need the discs) or this PC (chosen). Gemini's review was weighed there. Contributor setup stays small, since no one has asked to contribute: the dead self-hosted `ci.yml` was deleted, and #222 waits in the backlog. Trimmed as not planned: M21, M22, Thor dual screen, community characters, code signing, `.chd`, the rescue menu, the F9 form, per-enemy ownership and the test backlog (#69–#76). Kept: #300, #301, and SOTN Ultimate and ASS compatibility (#181, #52), which start when Tucker says. Then 2.0 (#47).

**D237: Players can install another version; every APK from 1.5.0 has one version code** (Tucker asked for going back, 2026-11-29; how: agent-default, `design/older-versions.md`)
Options › Help › Install another version lists the published releases and installs one with the updater's checked download. Android refuses an APK with a lower version code, and an uninstall deletes the player's castles, so from 1.5.0 every APK has version code 102500000 (`android/build.sh`, checked by `scripts/release.py`). Options considered: a backup-and-restore on Android, and release notes only. Why: one screen on both, and nothing for a player to lose. Going back skips the version left; the installer deletes `app\` before copying.

**D238: Co-op on SOTN Ultimate is a mod preset that runs Ultimate's own builder** (Tucker approved, 2026-11-29, #398, `design/ultimate-coop.md`)
1.5.0's feature is co-op on SOTN Ultimate.
- **How it's built:** co-op is compiled into Ultimate's own build, and we ship a patch from the Ultimate disc to co-op Ultimate.
- **How players get it:** Mods › New preset › SOTN Ultimate makes the Ultimate disc with Ultimate's release `builder.html`, run headless from the PS1, Saturn and PSP discs the launcher already holds. It then applies the patch.
- **First use:** the launcher downloads a pinned Node on a PC, or nodejs-mobile on Android, each checked by SHA-256.
- **Versions:** each of our releases names one Ultimate version, so partners always match.
- **Options considered:** the player using Ultimate's builder page themselves (kept as the fallback), and porting the builder to Python (months of work, and always behind Ultimate).
- **Overlaps:** where Ultimate and co-op overlap, Ultimate's options become castle rules that are the same in both games, and the lobby offers both kinds of Richter and Maria.

**D239: On SOTN Ultimate's disc, everyone plays in Alucard's world, and its cutscene skip isn't a rule** (agent-default, 2026-11-29, #398)
- **Characters:** Ultimate's Richter and Marias are game modes of their own (`g_PlayableCharacter`), but co-op's world is Alucard's whoever plays (M8). So its Player Select is passed through as Alucard, and the lobby's characters play as they do on retail: Co-op Richter and Maria, and Ultimate's Richter and Marias as co-op runs them, built for its game (its Richter is its own `RIC2.BIN`). Options considered: playing its Richter and Maria modes as they are, which would need co-op to share a castle between an Alucard game and a Richter game (gates, relics and levels differ), much bigger and not designed.
- **Cutscene skip:** Ultimate's START skips any scene, always; it isn't a choice it saves, so it isn't a castle rule. In a scene both players watch, co-op's own skip vote applies as on retail (both press START, the scene runs fast); elsewhere, Ultimate's skip works as it does. (Superseded by D243: co-op's vote took Start in every scene, so Ultimate's skip never ran.) Options considered: one player's START skipping the scene in both games, which changes how shared scenes feel on retail too.
- **Balance** is one rule, the Saturn's gear and enemies or the PS1's, for everyone. Ultimate's open castle and 100 HP for Richter and Maria come with its Richter and Maria modes, which co-op doesn't use.

**D240: Co-op Richter throws again once his last throw's 4 frames are past; a partner's save heals you only by castle rule** (agent-default, 2026-11-30, #300, #301)
- **Richter's sub-weapons (#300):** his throw held him for its whole animation (33 frames), so he threw 5 daggers to Alucard's 9 in 3 s. Now a tap of Up+Square mid-throw throws again once the last throw's 4-frame timer has run out (`timers[PL_T_10]`, the same 4 frames Alucard waits), up to the sub-weapon's chain limit: 8 to 9 (`subweapon_rate_richter`). Options considered: cancelling the throw's animation into walking as Alucard does, which changes how every throw looks.
- **Maria's are unchanged:** her sub-weapons are her four guardians, each held one at a time while it's out, and the Cat, the Cardinal and the others drive her own pose while they act. Matching Alucard there would mean letting guardians stack, a change to her kit, left to Tucker on #300.
- **Coffin heals (#301):** "Partner's save heals you" is a castle rule, off by default, as the report asked for an option. When it's on, the partner's game restores its player's HP and MP as the coffin does the saver's, unless that player has fallen (`save_room_heals_partner`).

**D241: The suite is pruned again at 1.5.0, and runs at most one test per 2 GB** (Tucker asked to prune, 2026-11-30; which tests: agent-default)
- **Why:** since D212 (145 tests), 81 were added and none removed: `--full` was 226 tests (128 min of test time), the gate 108 (45 min). No release had run D212's pruning step. 17 of the 81 are SOTN Ultimate's; the rest are bug fixes' and features' tests from 1.1 to 1.4.
- **Removed**, from every environment's history combined (about 17,000 runs; a catch is a failure in a run with fewer than 9): tests that never caught anything and cost 10 s or more, and twins of a check another pairing makes. `crowd_four_in_the_hall`, `online_4p_lossy`, `partner_bodies_three_players`, `shared_rooms_three_players`, `rules_enemy_hp_three_players`, `gold_pooled_three_players`, `ui_hud`, `ui_online_streamer`, `online_room_saves_follow_players`, `online_solo_death_reloads`, `gear_on_hits` and `gear_on_subweapons` (Richter and Maria each), `shared_room_lightning_alucard_and_maria` (Richter's catches it), and the retail `scene_maria_alchemy_lab` (the Ultimate dub test plays that scene).
- **Kept though never caught:** D212's quick guards (under 10 s), tests still new (under 20 runs), `patcher_round_trip`, the one check that the patch holds no game data, now `--full` only, and `mixed_soak_baseline_10min`, which `mixed_soak_10min` compares against.
- **Out of the gate:** `char_select_session`, all 9 pairings in one 7-minute test, last caught 11-07. Each character's category tests its pairings, and it still runs in its category and `--full`.
- **Fewer at once:** the default is now the cores less 4 and at most one test per 2 GB of memory: 7 here, not 12. With 12 in WSL's 15 GB, savestates failed to load and the UI flows' audio devices collided, and every such failure meant a rerun. The UI flows now run one after another with the network tests (#388).
- **Result:** `--full` 210 tests, the gate 106 (35 min of test time, from 45). Next time: prune at every release, as D212 says.

**D242: The 1.5.2 prune** (agent-default, 2026-12-02, the nightly)
- From every environment's history combined (19,900 runs), three tests never caught anything in 20 or more runs and cost 10 s or more. **Removed:** `netplay_partner_swings_on_time_alucard_and_alucard` (23 runs, 15 s); its Richter pairing stays in the gate. **Out of the gate, `--full` only:** `patcher_modded` (76 runs, 14 s), kept for the same reason as D241's `patcher_round_trip`: it's the check that the shipped hacks hold no game data. `patcher_round_trip` stays as D241 left it.

**D245: The 1.5.7 prune** (agent-default, 2026-12-06, the nightly)
- From every environment's history combined (20,993 runs), nine tests never caught anything in 20 or more runs and cost 10 s or more. **Removed:** `sotn_ultimate_player_select_is_alucards` (20 runs, 24 s), whose check `ui_sotn_ultimate` also makes ("past Player Select by itself, as Alucard"), and `movement_room_bounce_rescued_ultimate_richter` (26 runs, 13 s; #363's bounce rescue is now untested, and the test is in git if it comes back). **Kept:** `patcher_round_trip` and `patcher_modded` (D241, D242), and five gate guards that now take 11–12 s at 7 at once (`relics_alucard`, `exactly_once_partition`, `map_shared`, `inverted_teleport_into`, `online_boss_rush`): D212's one check for their category.

**D243: Where SOTN Ultimate and co-op do the same thing, co-op's way wins, and Ultimate's own control is hidden or fed** (Tucker on the settings row and the skip, 2026-12-02; the rest agent-default)
- **"Ultimate settings"** on Alucard's System screen set the castle's four choices, and co-op undid each change the next frame. It's hidden: the module clears its code's magic, so DRA's stubs run retail's System screen. Options considered: showing it read-only, which needs Ultimate's menu code changed.
- **Cutscene skip:** Start stays co-op's vote (#107). On Ultimate, where any scene can be skipped, once everyone in the scene has voted the module gives Start back every 8 frames until the game's own skip ends it, in each game (alone, at once), instead of the launchers' fast-forward. Once wasn't enough: a scene reads Start only at some of its steps, and a vote early in Maria's was lost. Retail is unchanged: most of its scenes can't be skipped.
- **The Holder:** a partner's body used this player's Holder item and took it from this player's inventory: the body never uses it. With Spells on triggers, which takes L2, L2 pressed and let go within 15 frames with no face button is given back as the Holder's tap. Options considered: asking players to move the Holder to another button.
- **God Speed sprint:** its tap timer is DRA's one global, so one player's step and a partner's a few frames later made a sprint. It's swapped with each body, as the player's other statics are.
- **DRA's data moved on Ultimate** (220 variables), where research.md said it hadn't. Three fixed addresses were wrong there: the body's chair timers (fixed the same night for #413, by symbol) and both Marias' HUD icon table (`g_ricSubwpnIcons`, now taken from the tree's map). `scripts/check_fixed_addresses.py` fails the Ultimate build, and the `ultimate` tests, on another.
- **Ultimate's Richter and Maria modes** stay out (D239) until Tucker decides (#411). #400's costume and pause-menu checks belong there: neither can happen while they're out.

**D244: Richter's dive kick is Maria's, on Power of Wolf, and a castle rule** (Tucker: asked for it, then "rotate him clockwise 90 degrees so his feet point down", "the movement and hitbox match Maria's", "an optional setting", 2026-12-04; the rest agent-default)
- **Hers, line for line** (src/maria MarStepJump's 0x70, func_pspeu_092BFD30): ↓ + ✕ in any jump, not while attacking and not again off its own bounce until another jump in the air. Down at 6, forward at 4.5 with a direction held, then the jump's gravity (+28/128 a frame, to 7) and landing, with attacks cutting in. Her hitbox: 9 forward and 21 down, 4 by 5 each way, attack 30, stun and invincibility 16. A hit bounces him up at 4.25 (a full jump with ✕ held).
- **From any jump, unlike hers (Tucker, 2026-12-04):** hers needs the double jump first; his comes with Power of Wolf alone, so with the relic ↓ + ✕ in the air is the dive, not a backflip (✕ alone still backflips).
- **Damage:** her 30, scaled as his slide kick is (his whip's ratio, CoopRicAttack); hers is a flat 30.
- **The look:** he has no dive pose, so his slide kick's two poses turned a quarter clockwise (the game mirrors the turn when he faces left), about a point 12 below his position, which puts his boots on her hitbox. Turned back however the dive ends (RicMain calls the hook every frame).
- **The setting is a castle rule** ("Richter's dive kick", on), not a player's own: a player's settings don't reach the partner's copy of their Richter without a link change (only the shortcuts' bit does, FLIP_SHORTCUTS). It reaches his overlay as OPT_NO_DIVE_KICK, a free bit of g_CoopOptions.
- **Code:** his slide kick's step (`PL_S_SLIDE_KICK`, `step_s` 1) and hit entity, from one hook before `RicMain`'s step dispatch and one in that entity (`func_80160D2C`): both merge into Ultimate's copies unchanged. Options considered: a new step and hit entity, which Ultimate's Richter would need merged too.

**D246: Tests that need most of the memory run last, alone** (agent-default, 2026-12-11, #425)
- `ui_sotn_ultimate` failed in most `--full` runs and passed alone. Its log's "Audio device already open" is caught (the app plays silent); what failed is SOTN Ultimate's build, which needs about 4 GB, beside six other tests in WSL's 15 GB. The runner now has an `ALONE` set, run after the real-time tests with nothing beside it. It costs about 8 minutes of `--full`'s wall time, less than one rerun.
- Options considered: a dummy audio driver (it already has one: `harness/commands.py`), fewer tests at once for the whole run (slower everywhere), and a memory check before starting it (more code for one test).

**D247: The 1.5.12 prune** (agent-default, 2026-12-15, the nightly)
- From `--history`, 18 tests never caught anything in 20 or more runs and cost 10 s or more. **Removed** (in git if a bug comes back): `char_select_session` (68 runs, 311 s; each character's category tests its pairings), `ui_window` (40 runs, 66 s; its flow stays in `uxdriver.py`, run by hand), `boss_reward_survives_hand_over` (32 runs, 50 s), `mixed_soak_short` (66 runs, 48 s; the 10-minute soaks stay in `--full`), `boss_richter_pause_keeps_one_richter` (31 runs, 35 s), `partner_swing_drawn_richter` (42 runs, 21 s), `familiar_graphics_maria` (68 runs, 20 s; Richter's twin stays in the gate), `shaft_orb_unseen_richter` (68 runs, 18 s), `boss_richter_orb_by_own_glasses` (31 runs, 13 s; with the last two, #283's orb by each player's Holy Glasses is now untested), and `castle_flags_rejoin_three_players` (27 runs, 10 s).
- **Kept:** `no_effect_on_play` and `walk_entrance_rooms`, together the one frame-for-frame check against retail; `patcher_round_trip`, `patcher_modded` and `mixed_soak_baseline_10min` (D241, D242); and three gate guards at 10–12 s at 7 at once (`damage_rate_richter`, `maria_scene_richter_on_the_throne`, `partner_body_alucard_and_saturn_maria`), as D245 kept its own.

**D248: Richter's directional whip, and his sub-weapons on Up + Circle, are two castle rules, both on** (Tucker, 2026-12-22: two separate options, turning the whip on turns the button on too, down only in the air, both on from the start with no relic; the rest agent-default; #439, #38, #37)
- **His own art:** his held whip already has a body and an arm for 8 directions, standing, crouching and in the air (`RicEntityArmBrandishWhip`), so an aimed lash is his own lash with its last two poses (the chain flying out, then out) turned that way. Tucker's Rondo of Blood sprite sheets were the reference for poses, and none of that art is in the repo.
- **Same lash:** the chain is pulled as hard as ahead, so timing, reach (within 8 px), the links' hitboxes and damage are the same each way. Ahead, or with no direction, it's his own code untouched.
- **Aiming:** the last direction pressed in the lash's first 8 frames; letting go keeps it. Back turns him, as before. On the ground ↓ + □ stays the crouching lash.
- **The button:** ↑ + □ threw sub-weapons, so aiming up needs another. ↑ + ○ throws, and □ only whips. While □ holds a weapon instead of the whip, ↑ + □ still throws; with no sub-weapon, ↑ + ○ is the second hand's. With the button rule off, ↑ + □ throws if it can and otherwise whips up. Options considered: throwing on ↑ + □ whenever he has hearts, which makes aiming up unreliable.
- **Castle rules, not a player's own,** as D244: the partner's copy of him must play the same buttons the same way. They're his overlay's OPT_NO_WHIP_AIM and OPT_NO_SUBWPN_CIRCLE, the last two free bits of g_CoopOptions.
- **Not Ultimate Richter:** he runs retail Richter's code (D184), so he keeps the lash ahead and ↑ + □, and his body in a partner's game has both turned off.

**D249: The 1.5.16 prune** (agent-default, 2026-12-23, the nightly)
- From `--history`, 13 tests never caught anything in 20 or more runs and cost 10 s or more. **Removed:** `hands_like_alucard_richter` (41 runs, 10 s): Maria's twin runs the same hand code (`offhand.c`), and Richter's own ↑ + ○ throw is `richter_subweapon_button`'s, in the gate.
- **Kept:** D247's eight, and `sotn_ultimate_coop_richter_and_maria` and `sotn_ultimate_richter_and_ultimate_maria` (22 runs, 12 s each): each is the only check that its characters load and play on Ultimate's disc, and 7 of the night's 9 reports came from Richter and Maria on that disc.

**D250: A carried Maria hangs from the bat by her hands, as from her owl** (Tucker, 2026-12-28: a player's request, signed off on a clip; how she always looks while carried, not an option)
- **Her own art:** the owl is painted into her high jump's five frames, so the game makes copies of them with the owl's pixels cleared (`module/carry.c`), from the player's own graphics. The arms are the first frame's in all five, as the owl covers them in the fourth.
- **Only the drawing changes** (agent-default): her own code still has her falling, so grabbing, flying and letting go are as before. She hangs 24 px below the bat, not 20, so her hands meet it, and faces its way.
- **On the bat as each game draws it** (agent-default), not where the other game last said, or online her hands would trail it. She's in front of its wings in both games.
- **Lifted more than 12 px by the floor,** she's in her own pose: the bat is beside her, not over her.
- Co-op's and Ultimate's PSP Marias. Saturn Maria has no owl, and she, Richter and Alucard are carried as before.

**D251: A room stays open: anyone can join, leave and come back at any time** (Tucker, 2026-12-30: kags's four-player evening, #523; "rebuild those systems"; the design: agent-default)
- **What went wrong:** each joiner had a link of its own through the relay, the newest one judged by how long its PC had been on, and the host kept refusing a returning player while taking the rest of their traffic. They saw everyone and nobody saw them, or player 4 never got in.
- **One socket, one door:** a game has one UDP socket for every partner. The host's door on the relay never closes, and takes every joiner at once.
- **A seat is the player's, not the connection's:** it follows their lasting id, so coming back is the same as arriving. In a full room, a newcomer may take the seat of someone silent for over 5 s.
- **Through the host first:** guests see each other through the host at once, and change to a direct path when both hear each other on it. Before, a pair that couldn't connect was invisible for 30 s.
- **Sessions:** every datagram names the two runs it's between, so a run that ended can't be mistaken for one that's playing. The wire version is 16: everyone in a room needs 1.5.17.
- **Everyone dead without the host:** the lowest-numbered player still in starts the reload. Only the host did, so the others stayed on a black screen (report 20261229-210624).
- Considered: patching the old connector case by case. Its faults came from one link per pair, each with a life of its own.

**D252: Enemy HP tops out at 0x6FFF, and past that hits do less instead** (agent-default, 2026-12-30, #522)
- To the game an enemy's HP is also a flag: 0x7FFF can't be hit, 0x7FFE takes no loss, and spells and familiars skip 0x7000 and up. HP is 16 bits and the old cap was 0x7FFF, so Galamoth from 320% and Dracula from 350% couldn't be hurt, and four players at 100% couldn't finish the game.
- **The fight is as long as the setting says:** a hit takes off its share of the full HP, the remainder carried to the next one, at least 1.
- Considered: only lowering the cap. Every setting past about 230% would have made the same Galamoth.

**D253: The online lobby has a box for each seat in a room of 3 or 4** (Tucker, 2026-12-30: a player on Discord saw only two players on the screen)
- As many boxes as the castle's Max players: who's in each, their character, "Choosing" or "Playing", and the ping, or "Open". Couch and rooms of two look as before.
- **How it knows:** each `HELO` carries `who` (character, playing). Hosts ignore fields they don't know, so the wire version stays 16 and 1.5.17 can still join: its box says "Connected".
- **No "Ready"** (agent-default): whoever is ready starts at once and the others drop in (M17's choice), so nobody waits there ready.
- **While someone is refused,** the seats shrink to make room for why, until the next player gets in.

**D254: An update sets the old program aside first, and asks before closing an open launcher** (agent-default, 2027-01-02, #526)
- The installer renames `app\` to `app.old\` before it replaces anything and puts `app.py` in last, so a click during an update starts nothing. If the install fails, the old program comes back.
- **A launcher still open after 5 s:** it asks. OK closes it (a game in it too, so it says to save first), and Cancel keeps the version you have.
- Considered: Inno's `/FORCECLOSEAPPLICATIONS`, which closes a game without asking; and a "please wait" window, which doesn't stop a click.

**D255: The 1.5.18 prune** (agent-default, 2027-01-02, the nightly)
- From this environment's `--history`, 12 tests never caught anything in 20 or more runs and cost 10 s or more; 10 of them earlier prunes kept (D241, D242, D247, D249), for the same reasons. **Removed:** `sotn_ultimate_saturn_weapon_on_partner` (20 runs, 23 s): retail's weapons on a partner's body are still tested (`session_netplay.py`), but Ultimate's own (`WEAPON2.BIN`) no longer are.
- **Kept:** `sotn_ultimate_psp_dub_scene_together` (20 runs, 23 s): since D241 it's the only test of Maria's Alchemy Laboratory scene.
