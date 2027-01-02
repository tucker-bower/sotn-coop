# Research notes

What we've learned that the code and `TECHNICAL_SUMMARY.md` don't say: game internals, tools, and lessons that were expensive to learn. Search it rather than reading it through.

## Fonts on Android
pygame on Android finds no system fonts (`android/main.py` turns its fc-list search off), so every `SysFont` is pygame's own freesansbold, at 0.6875 of the size asked. In the APK's pygame (2.6.1), `@` and `_` come out a pixel taller than the other letters, so code that assumes a font's letters share a height breaks only there: every APK from 0.18.0 to 1.2.0 closed itself on a fresh install's first screen (#323). Test devices never saw it, because they already had the game's own font from their disc. `android/test_first_run.py` opens a fresh install on the emulator, and `release.py --android` runs it. A desktop venv with `pygame==2.6.1` (not pygame-ce) reproduces the APK's font rendering.

## Android version codes (checked on the emulator, 2026-11-29)
Android installs an APK over the installed one only if its version code isn't lower (`INSTALL_FAILED_VERSION_DOWNGRADE`); an equal one installs either way and keeps the app's data. python-for-android makes the code `"10" + minSdk + the version's parts, two digits each` (1.4.9 → `102410409`) unless `--numeric-version` is given. An uninstall deletes `Android/data/<package>`, which holds our players' castles, so going back needs one fixed code (D237).

## Running Ultimate's builder without a browser (checked 2026-11-29, v1.5)
The release's `builder.html` runs unchanged in Node 22:
- **The scripts:** the five `<script>` blocks are, in order, `AudioCore` and `SaturnAssets` (Emscripten), `SotnBuilder` (the TypeScript bundle), `const MANIFEST`, and the page's own code with `const PATCH_B64`.
- **Running them:** load the first four in a `vm` context that has `atob`, `WebAssembly`, `TextDecoder` and `performance`, and decode the patch.
- **The build:** call `SotnBuilder.build.buildDisc({ps1, ps1Fs, saturn, psp}, patch, MANIFEST, {audio, satconv}, log)`.
  - Each disc is an `IsoFs.open()` of a `{size, read(offset, length)}` source.
  - The tools are `() => AudioCore({})`, and `() => SaturnAssets({preRun: [m => m.ENV.SOTN_MOD_UNCAPPED = "1"]})`.
- **Cost:** 8 minutes and 2.8 GB of memory. Most of the time goes to applying the patch (2.7 minutes), the Saturn music, and the PSP and Japanese voices.
- **The discs it takes:** the PS1 US Track 1 (MD5 `acbb3a2e…`), the Saturn JP Track 1 (T-9527G, 204,813 sectors), and the PSP US ISO (ULUS-10277, 542,656 sectors).
- **On Android, nodejs-mobile v18.20.4 runs it to the same MD5.** On the x86_64 emulator it took 6 minutes 17 seconds, peaking at 2.4 GB.
  - Load `libnode.so` beside the NDK's `libc++_shared.so`, and call `node::Start(argc, argv)` with the arguments in one contiguous buffer.
  - stdout goes to stdout, but stderr goes to logcat (tag `nodejs`). A failure looks like a silent exit 1.
  - It has no full ICU, so `TextDecoder("latin1")` throws. Supply a windows-1252 decoder (WHATWG's "latin1").
  - It has no global `crypto` (Node 18), and the Saturn converter's `random_get` needs `getRandomValues`. Supply `node:crypto`'s `webcrypto`.
- **Its own command-line version:** `tools/builder/node/build_disc.ts` wants the patch and manifest as separate files.

## Building SOTN Ultimate from source (checked 2026-11-29, v1.5)
Its `build_disc.sh` assumes a tree that has been built before. From a fresh clone at a release tag, it took these steps to get the release's exact MD5:
1. `git submodule update --init --recursive`, a venv with `tools/requirements-python.txt` and the mod's `requirements.txt`, our env's `bin/cc1-psx-26`, and `cargo build --release` of `tools/sotn_str`. Link `disks/us`, `disks/saturn` (the Saturn disc's files) and `disks/psp` (`PSP_GAME/USRDIR/res/ps`).
2. `make extract`, then `make build_assets`.
3. Build the plain game once, for the stage maps its generators read: `#define NO_MOD_ULTIMATE` above line 1060 of `include/game.h`, `./sotn.sh build us`, then `ninja -k 0`; DRA and a few stages don't link that way, which is fine. Then restore `game.h`.
4. Delete objects with no symbols in them: they come from a failed compile, and ninja won't remake them.
5. The builder's two compiled modules: the `AudioCore` and `SaturnAssets` scripts from the release's `builder.html` saved as `$MOD_WORK/builder/audio/audio_core.js` and `builder/satconv/saturn_assets.js`, which skips building emsdk and FFmpeg. Copy `src/saturn/zero/gen` (the Saturn's sprite headers) from a tree that has them.
6. `NODE=$(which node)`: `psp_dub.py` checks that the path exists.
7. On the first run, `build_charmenu.sh` fails before `make disk` has written the new files' sectors into `include/lba_us.h`: run `build_selric2.py` and `make disk` once by hand (with `SOTN_MOD_NO_DIRT=1`), then `build_disc.sh` again.

`scripts/build_ultimate.py` does all of this from a fresh clone. What it learned on top of the steps above:
- **`lba_us.h`:** Ultimate's repo keeps `include/lba_us.h` without its new files' sectors (`OFF_BIN_RIC2`, `OFF_BIN_MARIA`, ...). Its `make disk` writes them, and DRA's code for them (`cd_mod_char_sd.h`'s `ModCharSdLocs`) compiles only then. A checkout reverts them: keep the plain build's copy and restore it, or the charmenu step fails with "ModCharSdLocs not in dra.elf".
- **The plain pass's objects are stale:** they're compiled with `NO_MOD_ULTIMATE` in `game.h`, not on the command line, so ninja doesn't remake them. Delete every `*.c.o` after it.
- **The first build on a fresh tree takes three tries,** with `build_selric2.py` and `make disk` between them.
- **`bin/satxa`:** compile it up front (`gcc -O2 -o bin/satxa mods/sotn-ultimate/tools/satxa.c -lm`), because a step before `gen_saturn_music.py` runs it.
- **`mod_ptbr_build.h`:** `build_disc.sh` writes it, and `make extract` needs it first.
- **Our `sotn-decomp.patch` merges** with git rerere replaying `patches/ultimate/rr-cache`. Its `mods/mariapsp-forpsx` change applies to Ultimate's copy too.
- **Its stage overlays moved.** Ultimate rebuilt 55 of the 56 stage and boss overlays co-op knows (its `stwrp` BSS starts at 0x80197FD0, retail's at 0x80193AA0), and its own four stages are in `build/us/mod/<name>/`. So the module's generated tables (`overlay_table.c`, `flag_gated.c`, `collectibles.c`) hold both builds' rows, `#ifdef COOP_ULTIMATE`, one size in both, since the launcher ships one `coop.map` and the module's symbols must match it. With retail's rows, the module's first-instruction check refused to patch the targeting helpers, so enemies never chased the partner, and a shared room copied the wrong memory. `build_ultimate.py` regenerates the tables and stops if they changed.
- **Its DRA code moved, and much of its data.** Anything the module calls or patches in DRA's code by a retail address breaks there: the joint save (the save room's static card functions) hung the game. The module links them by name: map symbols, and DRA's statics from `dra.elf` (the module Makefile's `DRA_STATICS`); widescreen finds its call inside `MainGame`. DRA's BSS from 0x80137000 on (the player's statics, `g_PlayerHud`, the sound groups) is at retail's addresses, but 220 of its variables before that moved, by up to 0x2A0: from 692E8.c's data (`D_800ACDF8`) on it's 0xB0 lower, `g_ricSubwpnIcons` went from 0x800A3014 to 0x800A2DF0, and its 42398.c BSS put `g_GodspeedTapTimer` first. The body's swap list hard-coded 71830.c's `0x800ACF74` and swapped another table on Ultimate (#413), and both Marias read Richter's HUD icons there (D243). Use map symbols; `scripts/check_fixed_addresses.py` checks every fixed DRA address in our code against both `dra.map`s. main.exe didn't move.
- **Its saves are converted only at its title screen.** Ultimate's `StoreSaveData` writes "SAT4": retail's status layout, so the plain game can load it, plus what that can't hold (its new items, the Sprite and Nose Devil cards, a save room in its own areas) in a record at the status's end. Only SEL's `ApplySaveData` converts it back (`save_mgr.h` is built twice, and DRA's copy has `MOD_SAVE_DRA`). Co-op loads joint saves in play through DRA's, which copies the status as it is. So the module keeps a joint save in Ultimate's expanded layout, marked "SAT3", which both its loads take as is (`arrive.c UltimateSaveLayout`), and the host reads its level and XP 0x14 later (`link/jointsave.py`).
- **Its older decomp names fewer of some tables' entries** (RDAI's PrizeDrops lists 16 of retail's 21; RLIB's Thick Bookcase isn't decompiled). The disc's bytes are retail's, so the Ultimate tables keep retail's entries where Ultimate's source is silent.
- **Its castle flag bytes from 0x2F0 on** are its own (its README's "Castle flag bytes used"): 0x2F0 is the God Speed Shoes' relic bits, and 0x2F1–0x2F8 each player's JP familiar stats. Co-op shares the shoes' "found" bit and keeps the rest per player.
- **Its Saturn Maria isn't the one our retail port has (checked 2026-11-30, v1.5).** Since df11991 its generator (`gen_mar_assets.py`, and the builder's `mar_assets.ts`) moves her frames 1 px up and levels her walk, maps her skid (`ric_anim_stop_run`) and adds two animations (`mar_anim_stop_run_b`, `mar_anim_hit_air`). It writes byte-identical animations once and links the other names as aliases (`mar_alias.txt`). Her sounds' attacks are 6 dB up, and each tone's pair voice is the sound at volume 0: the blank pair never stopped, which held DRA's channel groups and silenced the stage's sounds until the next stage. Its `RIC.BIN` holds Richter's timings 16 bytes later past his skid (offset 103600 on). `launcher/saturn_maria.py` and `saturn_maria_sounds.py` make both versions (`v15`). Her retail build keeps df11991's code, but its manifest asks the launcher for v1.5's frames and sounds (`"fixes"`): both are data the launcher makes, while the two animations need v1.5's code (#402, `saturn_maria_sounds_end`).

Co-op on top (`COOP=1`, our patch merged): `make disk` relinks DRA, which drops the boot stub, so append `boot.bin` after it and remaster with `./sotn.sh disk` (which doesn't relink), after `psp_script.py --apply` and `prologue_scroll.py --apply` as Ultimate does. `design/ultimate-coop.md` has the result.

## Lessons
**Testing**
- **The game's palettes live under its framebuffers, in VRAM lines 240-255** (x 0-255 DRA's, 256-511 g_Clut[2], 512-767 a stage's), and loads read them back into RAM (cd.c: the stage's graphics file into g_Clut[0], F_GAME's into g_Clut[1]). Our core's wide band once covered lines 0-255, so a readback while the view was wide got the second bank's zeros: a stage's palettes black, tiles invisible (#359). The band is 240 lines.
- **A stage's world ends 64 px past its screen.** Update freezes or destroys entities beyond -64..320 x and -64..288 y, and the spawner brings them in at the same edges (src/st/st_update.h). Anything that shows another camera's view of a room has to widen those windows (widescreen_stage.c) or stay within them (#355). Widening isn't enough on its own: the spawner (`UpdateRoomPosition`) brings objects in only as the camera scrolls (`g_ScrollDeltaX`), so a window widened under a still camera stays empty until it moves. The module runs the spawner once over the new width, with a scroll delta that seats its cursor at the old edge (#441).
- **Equipment icon 0 is a "NOW MAKING" placeholder.** A pickup drawn as "NOW MAKE" means its icon slot was reloaded from a record that never held it (#354).
- **Python on Windows doesn't see every root Windows trusts.** It reads only the roots already in the store, and Windows fetches one only when its own networking first needs it. A PC that had never fetched ISRG Root X1 couldn't verify ntfy.sh (#351). To reproduce on Linux, point `SSL_CERT_FILE` and `SSL_CERT_DIR` at an empty file and folder (`link/test_tls.py`).
- **ntfy.sh allows an anonymous IP 250 messages a day**, on a rolling 24 hours (docs.ntfy.sh/publish, Limitations), plus a burst of 60 requests refilled one per 5 s; messages are cached 12 hours. Past the 250, every post gets 429 until the day rolls on, while reading still works. A room that re-posted "full" every 20 s used it up in about 90 minutes of play, and the host's next lobby couldn't post its addresses (#423). Count a feature's posts per hour of play.
- **Test the path players use.** Android's Python has no CA certificates, so every request to the room-code relay failed silently, and the Android tests never caught it because they joined by `ip:port`. `android/test_pair.py --room` now uses the real relay.
- **A character applies from a game's next load.** The first PvP pairing tests were all two Alucards. Check that a test really runs as its character.
- **`set_player` writes into the game at once.** It used to wait for the host's next frame, and Continue sends the joint save's load right after it: solo and online castles continued as Alucard in 0.16.0. Couch never showed it, because its session is created with the characters (`castle_continue_keeps_character`).
- **A scripted boss kill can skip the death sequence** that writes the time-attack record.
- **UI flows test the last release patch**, which `rebuild_fixtures.sh` now remakes. Before that, they tested a three-day-old build.
- **Frame-drop baselines vary between soak runs:** sessions link over real loopback UDP with wall-clock hosts. Each game stays deterministic; the soak's 0.5% tolerance covers it.
- **Android emulator hosts can't be reached in tests:** two emulators sit behind the PC's NAT, and they can lose outside access after a WSL restart. Real devices aren't affected.
- **Writes through NULL land in BIOS RAM.** Player 1's controller dying for good has been this, three different ways (M13).

- **An attack hits an entity once through `unk6D[attack's enemyId]`**, a per-attacker cooldown the stage's hit detection counts down (`src/st/collision.h`), not through `nFramesInvincibility`. A guest's mirrored copy keeps its own cooldowns over each snapshot (`shared.c`): the authority's snapshot, from before it heard of the hit, had them at 0, and Richter's whip landed on every frame of the round trip (issues 157, 158).
- **The game's timer stops in the pause and equip menus.** A hang is the module's heartbeat stopping (it ticks every main-loop frame), not the timer: 10 s in a menu used to count as a hang (issues 150, 152).
- **Mirrored copies never run their update,** so whatever a stage's manager entity does at the end of a fight (NZ0's music, steps 5 and 6) doesn't happen in a guest's game. The module puts the music back (`boss.c`, issue 175).
- **A guest's copied scenery runs its setup again.** It's copied from the authority already set up, then started at step 0. A setup that moves the entity moves it twice: the red door's (`posX += 4`, `posY += 0x1F`) left it 4 px right of where it opens from, out of reach (#163). The module takes the red door's move back first; another scenery entity with a moving setup would need the same.
- **Placed collectibles are castle-flag bits.** `EntityPersistentItemDrop`'s params are an index into the stage's `PrizeDrops[]`, and its flag is bit `HEART_DROP_CASTLE_FLAG + index` of `g_CastleFlags[0x100...]`. `include/items.h`'s `ItemDrops` enum has gaps: read its values from the `/* 0x... */` comments, not by counting (`gen_collectibles.py` first gave the wrong items that way).
- **Richter's and Maria's standing status isn't Alucard's.** Their player code adds `NO_AFTERIMAGE`, and Maria's `0x200000` while she has hearts for a crash. Stage code that compares `g_Player.status` with 0x10000000 exactly (NO1's telescope) never works for them, in retail Richter's game too.
- **Mind branch delay slots when patching stage code.** The word after a branch runs with it: a `jal` placed there did nothing useful. The telescope's call goes one word later.

**Debugging with real devices**
- **Check installed versions first.** Four rounds of a device connection failure came from old builds on one side. Different versions now say so by name.
- `android/device.py` runs Windows adb on port 5038: the default port reaches WSL's adb server, which can't see USB.
- Logs: `session.log` in the data folder on PC, logcat through `device.py log` on Android. F9 reports include them.
- Windows RedirectionGuard crashed the launcher when the installer started it (fixed in M7b). A saved window position can land on no monitor (fixed in 0.11).
- A silent installer shows nothing, so players click the shortcut meanwhile. That launcher held `python\` open, and Inno Setup aborted and deleted the new `app\`, the old one already gone: `No module named 'gameart'` (#526). Inno's rollback never restores what it deleted or replaced. Its Restart Manager can't close our launcher. `{sys}` PowerShell is 32-bit there and sees no path for a 64-bit process: use `{sysnative}`.

**Release**
- `release.py` uploading to an already-published v0.7.1 replaced the public installer, so it now refuses a published release.

## Where shared state lives
| What | Where | Merge rule |
|---|---|---|
| Castle flags (walls, doors, switches, bosses, pickups, cutscenes) | `g_CastleFlags[0x300]` (`include/castle_flags.h`, `0x8003BDEC`) | Mostly set-only, so merge as a **union**. Any flag that gets cleared or counts has to be found and handled as an exception. |
| Explored map | `g_CastleMap[0x800]` | Bitwise OR |
| Relics | `g_Status.relics[NUM_RELICS]` (`0x80097964`) | "Owned" is shared. Each player's on/off toggle stays their own. |
| Equipment | `g_Status` inventory counts | **Add-on-find events** ("+1 Alucard Sword"), not a state merge, so each player gets their own copy. |
| Max HP/MP/Hearts upgrades | `g_Status` max fields | Events ("+5 max HP") |

**Player state outside the obvious structs.** DRA's live collision sensors (`g_SensorsCeiling`, `g_SensorsFloor`, `g_SensorsWall`) are rewritten each frame from the player's form, and grow back a pixel a frame when leaving bat, mist or wolf: they're the player's, swapped with the partner's body (#415). `module/partner.c` `s_Regions` lists everything that is.

## Engine findings
### Engine and disc
- **DRA has zero spare bytes.** Its code and BSS end exactly at `0x8013B6A0`, where the fixed `dra_data` block (the `ARC_F` area) starts. Hooks must retarget existing calls (D33).
- **Retail files must keep their sector positions.** One extra sector in `DRA.BIN` shifted every later file, and boot hung in the intro FMV, which is read from a fixed sector. `lba_us.h` was regenerated correctly, so the fixed position lives somewhere `lba.h` doesn't cover (not tracked down). New content goes in `COOP.BIN` after the retail files (D32, D34).
- **Free VRAM:** the texture page at `(0x1C0, 0x100)`–`(0x1FF, 0x1FF)` is never written in NO3, NZ0, NO0 or NO1 (VRAM sampled every 30 frames while walking). It's at offset 8,920,275 in SwanStation's savestate, right after the BIOS copy.
- **Free VRAM, more:** `(0x1C0, 0x180)`-`(0x1DF, 0x1FF)` holds Maria's owl (her □ attack) while a weapon's sheet covers its home at 0x240,0x180 (issue 203). `vram_survey.window_free` filled it with garbage in all 45 library and debug-start states: no screen changed. Familiars load into texture page 0x2C0,0x100 (0x40×0x80 words, then 0x20×0x80 below), where Maria keeps her HUD set, turtle and cat, and her init re-uploads the HUD set at every stage (issue 208). Richter's HUD set is there too: DRA draws his HUD from tpage 0x1B, and retail never gives him a familiar (#454). In Co-op Maria's and Co-op Richter's games the familiar's graphics move to page 0x100,0x100 of the second bank as they load (nothing else uses it there), theirs are put back, and the familiar's sprites and primitives draw from the bank (`module/familiar.c`).
- **`rand()` is a BIOS call** (A0 table 0x2F), so its seed lives in the kernel area. The BIOS thread context (`[0x80000110]`, the registers saved at each interrupt) shifts with any code change, so state comparisons must exclude it.
- **The map screen opens on Select** whenever pausing is allowed. It's `g_GameEngineStep` 20 (`Engine_Map`), and the cursor is drawn only while `g_canRevealMap` is set.

### Pickups, loads, death
- **US `DebugUpdate` returns nothing** (`jr ra`). The main loop branches on a stale `v0`. See D39.
- **Pickups:** item drops (`E_PERSISTENT_ITEM_DROP`, `0x0C`) and relic orbs (`0x0B`) have the same IDs in every stage. A drop's collectible flag index is at entity offset `0xB4`. `g_ItemIconSlots` is per stage, so a despawned drop keeps its icon slot until the next stage load.
- **Layouts:** `assets/st/<stage>/entity_layouts.json` has `entities` (lists) and `indices` (`objLayoutId` → list). A room's `objLayoutId` is in its `RoomHeader` (`g_api.o.rooms`, 8 bytes each, ending at `left == 0x40`). A standing player's y is about 18 px above an item resting on the same floor.
- **Death:** HP 0 alone doesn't kill. A hit does. The engine goes to `Engine_10` when `g_Player.status` has `0x80000` (death animation over), and `Engine_10` at `MENU_STEP_INIT` is the last frame before Game Over.
- **Loads:** `ApplySaveData` + `D_8003C730 = 1` + `Game_NowLoading`/step 2 is the card-load path, from the title or from play. `InitStatsAndGear` keeps the status when `D_8003C730` is set. Door transitions: `D_8006C374` indexes `D_800A245C` (131 entries, `{x, y, roomId, unk6, stageId}`), and `g_RoomBossTeleports` follows it (M5).
- **Flag-gated objects** (secret walls etc.) apply their flag in their init step, so re-running init with `step = 0` updates them. Breakable walls use the enemy fields (`enemyId` ≠ 0) to be hittable.

### Save rooms, spawning, the camera
- **Save rooms** are marked by a room layer flag (`D_8003C708.flags & 0x20`), not an entity.
  - Alchemy Lab save rooms: room IDs 184, 192, 200. Marble Gallery: 248, 256.
  - In the coffin, Up heals and saves with no further input. The card save is the static state machine at `0x80103ED4` (reset `0x80103EAC`), with state 6 = saved and 7–11 = card errors.
  - The title's Load path: Start → ✕ (File select) → ✕ on the save.
  - SwanStation exposes memory card 1 as libretro save RAM (128 KB).
- **Rooms overlap.** A tall room can hold another room's cells: the Royal Chapel's (26,10)-(29,13) holds its save room (29,13) and a loading room (29,12). An exit entity (`src/st/dai/e_tower_exit.c`) shortens the room's `g_Tilemap.width` once the player walks past its spot, so the room's edge loads the save room. A player put inside such a cell loads the tall room itself, over and over (#461): rescues never put a player in another room's cell.
- **The Librarian's theme is a SEQ, and his room keeps `g_CutsceneHasControl` set.** The game undoes both only when you walk out of his room (`e_shop.c`, `PlaySfx(7)`). A stage change doesn't stop a SEQ, and a `PlaySfx(SET_STOP_SEQ)` queued as a load starts is lost: call `StopSeq()` (#466).
- **The pause menu's second framebuffer** is 384x240 at 128,256 (`SetMenuDisplayBuffer`): anything kept in VRAM there is gone after the menu (#462).
- **The stage's layout spawner** is `g_api.o.UpdateRoomPosition` (offset 8). It only creates entities in a window from 64 px left of the camera to 320 px right of the camera's left edge as the camera scrolls.
- **Entities and primitives are camera-relative.** The engine shifts `FLAG_POS_CAMERA_LOCKED` entities (and parallax ones by `unk68`) by the scroll delta every frame.
- **Targeting helpers** `GetSideToPlayer` and `GetDistanceToPlayerX/Y` are in all 52 stage and boss overlays (addresses in their maps). `GetPlayerCollisionWith` is platform collision, not targeting.
- **The castle entrance hall** (NO3 14,40) has zombies and a Warg idling just left of the entrance. The Warg wakes on player distance.

## Memory layout (wiki: Internals)
Alucard mode:

| Range | Contents |
|---|---|
| `80010000–8009FFFF` | `main.exe`: SDK and shared memory |
| `800A0000–8013BFFF` | `DRA.BIN`: engine, including all of Alucard's player logic |
| `8013C000–8016FFFF` | `ARC_F.BIN`: Alucard spritesheet (208 KB) |
| `80170000–80179FFF` | Familiar program (`SERVANT/TT_*`) |
| `8017A000–8017FFFF` | `WEAPON0` / `WEAPON1`: right- and left-hand equipment code |
| `80180000–801DFFFF` | Stage overlay |
| `801F0000–801F7800` | Heap |

Richter mode replaces `ARC_F` + servant + weapons (`8013C000–8017FFFF`) with `RIC.BIN`.

## Player and enemies
- `PLAYER` is a macro for `g_Entities[0]`. `g_Player` is a single global `PlayerState` (0x3D0 bytes). DRA references `PLAYER.` about 1,700 times and `g_Player.` about 900 times.
- There are 256 entity slots. Slots 0–63 are for the player and its effects, and stage entities start at 64.
- `g_pads[PAD_COUNT]` already reads both controller ports.
- Slot 1's `entityId` is DRA's afterimage counter (`alu_anim.c`), so it can't mean "this slot is empty".
- Enemy targeting call sites (stages and bosses): `GetSideToPlayer` 419, `GetDistanceToPlayerX`/`Y` 350, `GetPlayerCollisionWith` 111 (platform collision, not targeting), direct `PLAYER.posX/posY` or `g_Entities[0]` about 135.

## 8 MB RAM, and our 16
Enabled by writing the RAM_SIZE register at `0x1F801060`. Most modern emulators offer it, and modders commonly put a jump in the original code and new code in the 8 MB area. Our SwanStation build gives 16 MB with the same option (D226): 0x80800000-0x80FFFFFF is ours alone, for what only a game with a partner (always our core) uses. Nothing there may be needed to boot or play alone: `scripts/redux_check.sh` plays in PCSX-Redux's 8 MB.

| From | To | What |
|---|---|---|
| 0x80800000 | 0x80800400 | Each partner's buttons by frame (`link.h` CoopRollIn, 0x100 apart), and the snapshot clock for a guest's copies (0x808003F0) |
| 0x80800400 | 0x80800488 | The partner sounds the host plays (`link.h` CoopSfxOut, #344) |
| 0x80801000 | about 0x80E91000 | Rollback snapshots: 32 frames for each of 3 partners, about 70 KB each (the body, its statics, its primitives, its weapons; `partner.c` RollSnap) |
| 0x80F00000 | 0x80F13800 | Each partner body's own weapon programs and palettes (#343: `partner.c` BODY_WEAPON, 0x3400 a hand) |
| 0x80F13800 | 0x81000000 | **Free: 0.9 MB** (and about 0.4 MB before 0x80F00000; `partner.c` RollFits checks the snapshots end before it) |

**Sound memory is full (#344).** The SPU's 512 KB holds the common bank (VAB 0, 0x1010-0x42CC0), the player's character bank (VAB 1, 0x42CC0-0x50E50: SD_ALK 57,696 bytes, SD_RIH 57,744), the second bank (VAB 2, to 0x60A40: the familiar's, or SD_MAR for Richter and Maria) and the stage's (from 0x60A40; the largest, ST/TE*/SD_ZKTE*.VB, 108,288 bytes, ends at 0x7B140). That leaves about 20 KB before the end, some of it the reverb's: another character's 57 KB bank can't be loaded beside one's own. So the partner's character sounds are played by the host instead (`link/partner_voices.py`).

What co-op keeps there (2026-11-18, M17 step 4: three partners; the addresses are in `coop_api.h`, `link.h` and `offhand.c`):

| From | To | What |
|---|---|---|
| 0x80200000 | 0x80280000 | Saturn Maria's partner build |
| 0x80280000 | 0x802F11B0 | The module, with each partner body's copy (3 x 15 KB) and two 20 KB buffers for statics of a shared partner build (D214); `coop.ld` stops it at 0x80300000. **Free: 0x802F2000-0x80300000, 56 KB** |
| 0x80300000 | 0x804C0000 | Character blobs. Maria's, Saturn Maria's and Ultimate Richter's together are 1.75 MB on retail, 1.77 MB on Ultimate's disc (of 1.75 MiB): full |
| 0x804C0000 | 0x80500000 | Ultimate Maria's partner build |
| 0x80500000 | 0x80540000 | Our Richter (COOPRIC.BIN) |
| 0x80540000 | 0x80571BEC | Alucard's sprites (ARC_F.BIN, 203,756 bytes) |
| 0x80572000 | 0x80579400 | Partner 2's hand 1 weapon copy. **Free to 0x80580000: 27 KB** |
| 0x80580000 | 0x805C0000 | Alucard's F_GAME strips |
| 0x805C0000 | 0x80680000 | Our Richter's and Maria's code and BSS, one address each |
| 0x80680000 | 0x806C2000 | F_GAME2 (Richter's graphics) |
| 0x806C2000 | 0x806CE400 | Alucard's F_GAME palettes, the portraits, the familiar pictures and what they cover |
| 0x806D0000 | 0x806F9400 | Partners 1 and 2's familiar copies (0x10400 each, at 0x806D0000 and 0x806E1000), partner 2's hand 0 weapon copy (0x806F2000). **Free to 0x80700000: 27 KB** |
| 0x80700000 | 0x8070C000 | Hand weapon sheets (2 x 16 KB), Richter's left-hand save (16 KB). **Free to 0x80710000: 16 KB** |
| 0x80710000 | 0x80730000 | Weapon copies: self, partner (0x10000 each) |
| 0x80730000 | 0x8073F800 | Each partner's status (0x100 apart), then partner 1's weapon copies (0x80731000, 0x80738400) |
| 0x80740000 | 0x807C0000 | Richter's and Maria's partner builds (0x40000 each) |
| 0x807C0000 | 0x80800000 | Familiar copies: self, partner (0x20000 each; Maria's HUD set at 0x807D8000) |

**For 3+ players (M17):** each more partner needs its weapon copies (0x7400 a hand: header, overlay, sheet, palettes), its familiar copy (0x10400) and its status (0x84), placed in the gaps above (`link.h` WEAPON_MORE_ADDR, FAMILIAR_MORE_ADDR, STATUS_MORE_ADDR). Partner builds are per character, not per partner, so they need no more RAM; two partners on one character share one build, each with its own statics (D214). What's left: about 130 KB in gaps, 56 KB of it the module's. A fourth partner (five players) doesn't fit as things are.

## Slippi's rollback (checked 2026-11-20, from source)
Read from `project-slippi/Ishiiruka` (`Source/Core/Core/Slippi/SlippiNetplay.cpp`, `SlippiSavestate.cpp`, `HW/EXI_DeviceSlippi.cpp`), `slippi-ssbm-asm` (`Online/Online.s`, `Online/Core/LoopEngineForRollback.asm`) and `slippi-rust-extensions` (`input-suggestions/`), for #86.
- **Input suggestions** (v3.7.0, 17 Nov; their re-implementation of Arte's "subframe rollback"). The GameCube adapter reports several times a frame, the game reads once. Each report that changes the input enough to matter (`pad.rs` `is_meaningful_change`: buttons, the stick past the deadzone, dash and smash ranges) is sent at once as a suggestion: (the frame it first applies to, a sequence number, the pad). The receiver predicts with the newest suggestion in effect instead of repeating the last input; real inputs still decide, and the ASM rolls back on a difference. A player whose suggestions keep being worse than repeating their last input is ignored for the game (a bucket: 3 points a wrong button, 1 a farther stick, draining 1 every 200 frames, over 15 ignored). Release notes: "an effect similar to reducing ping by 16.7 ms". **Taken (D227):** `SUGG`, sent when the app reads the buttons and when they change while it waits for the next frame, only while the buttons are what moves the player.
- **Every input not yet acknowledged goes in every packet**, so a lost one costs nothing. **Taken:** `INPT` carries the last 8 frames.
- **Rollback depth:** `ROLLBACK_MAX_FRAME_COUNT` 7 (`Online.s`). Past it a client stalls for the other's inputs (`shouldSkipOnlineFrame`), and drops a player stalled 7 s. Ours guesses up to 12 frames and never stalls: the body is cosmetic, each game runs its own world.
- **Re-running:** the ASM branches back to the start of the engine loop inside one frame until it reaches the frame it was on (`LoopEngineForRollback.asm`); only the last frame renders. Ours: the body's update only, capped at 100 scanlines.
- **Sounds:** each frame's sounds are logged (pending and stable, a ring of 7). Re-run, a sound the first run played and the new one doesn't is stopped (`SFX_StopSFXInstance`), and one already playing isn't started again. **Taken:** a re-run frame plays only the sounds its first run didn't (we can't stop one).
- **Savestates:** Melee's RAM in four ranges (about 0x80005520-0x80005940, 0x803B7240-0x804DEC00, 0x8065C000-0x8071B000, 0x80BD5C40-0x811AD5A0), with the sound system's blocks excluded, so a load never disturbs audio. Ours keeps only the body (45 KB), with our core's copy engine.
- **Time sync:** each received input gives an estimate of how far ahead this client is (the partner's send time from half the ping, against when this client sent that frame); every 30 frames the middle third of 30 samples is averaged. Ahead by more than 8 ms: emulation slowed by up to 0.5%; behind: sped up by up to 1%; behind by more than a frame and 10 ms: up to 3 frames advanced (one every 5); early in the game, ahead: frames skipped. Not taken: our games aren't in lockstep, and the host's estimate of the partner's frame already follows its clock (`playout.partner_now`).
- **Transport:** ENet's packet throttle is turned off (it drops unreliable packets while the round trip rises, which shows as stalls). Ours is raw UDP with no throttle.
- **Delay frames:** Melee runs the local player 2+ frames late so fewer frames roll back. Not taken: our local player is never delayed (each game is its own world; only the partner's body is predicted).

## The decomp's PC port
Work in progress on PsyZ, with no release date. It can jump into a stage (`--stage`), run boss demos (`--demo N`), and `src/pc/replay.c` records inputs with a periodic state check. Our code is shared C, so it can move over when a true port exists (D8).

## Dracula X Chronicles
- We use the USA release, **ULUS-10277**; the decomp extracts from the EU release, ULES-00841. See D15.
- USA `maria.bin` is `0x33F80` bytes against EU's `0x3F700`: it omits 5 European HUD textures (`font_eu`, `hud_sp`, `hud_it`, `hud_ge`, `hud_fr`). Every Maria asset from `subweapons` to `crash_cardinal_pal` sits at a constant `-0xB780` offset from EU's.
- **Maria's sound:** `PSP_GAME/USRDIR/res/ps/snd_e/SE/sd_mar2.spk` (English), `sound/SE/sd_mar2.spk` (Japanese), built with `tools/maria-sfx`.
- **DXC dialogue:** cutscene scripts in `PSPBIN/{st0,cen,dai,dre,lib,no3,no4,sel}.bin`; voices in `snd_e/XA/*.at3` (English) and `sound/XA/*.at3` (Japanese).

## Emulator automation (checked 2026-10-18)
- **PCSX-Redux** (Windows, nightly 608 = the same commit as our OpenBIOS) runs headless with `-cli -8mb -fastboot -bios … -iso … -run -dofile x.lua`. The Lua API gives `PCSX.getMemPtr()` (RAM via ffi), `GPU::Vsync` events, `SIO0.slots[n].pads[1].setOverride(button)` and `PCSX.quit(code)`. Its stdout doesn't reach WSL, so results go to a file. A full route takes about 5 min (real time).
- **DuckStation** has no scripting or headless mode. It's portable when `portable.txt` sits next to the exe, and `settings.ini` takes the same option names as SwanStation's (`Console/Enable8MBRAM`, `BIOS/PathNTSCU`).
- **SwanStation** detects self-modifying code by itself. PCSX-Redux's dynarec doesn't: code written by the CPU only runs after `FlushCache()`. That's real-hardware behavior too.
- Libretro: a core can only be loaded once per process, so the lockstep check uses two processes.

## AYN Thor (for the dual-screen backlog item)
Android 13 clamshell. Top: 6.0" AMOLED, 1920×1080, 120 Hz. Bottom: 3.92" AMOLED, 1080×1240, 60 Hz. `DisplayManager` + `Presentation`, or a second `Activity` with `setLaunchDisplayId`, lets one process draw on the bottom screen.

## First-castle route and bosses (checked 2026-10-20, for the boss debug starts, D83)
- **Typical critical path** (Gamer Corner walkthrough, guides.gamercorner.net/sotn/walkthrough):
  1. Entrance (Cube of Zoe)
  2. Alchemy Lab: **Slogra & Gaibon**
  3. Marble Gallery (Spirit Orb)
  4. Outer Wall: **Doppleganger10**
  5. Long Library (Faerie Scroll, Jewel of Open), then Outer Wall (Soul of Wolf)
  6. Royal Chapel: **Hippogryph**
  7. Castle Keep (Leap Stone)
  8. Colosseum: **Minotaur & Werewolf** (Form of Mist)
  9. Long Library: **Lesser Demon** (Soul of Bat)
  10. Clock Tower: **Karasuman** (Fire of Bat); Castle Keep (Ghost Card, Power of Mist)
  11. Olrox's Quarters: **Olrox** (Echo of Bat); Sword Card, Holy Sword, Gravity Boots
  12. Underground Caverns: **Succubus** (Gold Ring), Merman Statue, then **Scylla Wyrm** and **Scylla** (Holy Symbol)
  13. Abandoned Mine: **Cerberus** (Demon Card)
  14. Catacombs (Spike Breaker): **Granfaloon**
  15. Silver Ring, Holy Glasses, then Castle Keep: **Richter** (or Shaft's orb with the glasses)
- **Where the game keeps it (decomp):**
  - boss rooms: `g_RoomBossTeleports`, plus the stage teleports in and out of each boss overlay (`src/dra/5087C.c`)
  - in-stage bosses: Slogra & Gaibon in NZ0 room 16, Karasuman in NZ1 room 0, Lesser Demon in LIB room 0 (spawned by entity 0x41), Succubus in DRE
  - defeated bosses: `g_Settings.timeAttackRecords`
  - story flags: `include/castle_flags.h`
  - the explored map: `g_CastleMap`, 2 bits per cell
  - level ups: `CheckAndDoLevelUp`, `g_ExpNext`, `g_LevelHPIncrease`

## sotn-online-coop (jweyden; checked 2026-10-27, for D109)
`github.com/jweyden/sotn-online-coop`: a co-op mod with the same goal, first published 2026-10-26 (4 commits, AGPL-3.0). Read, not built or run.
- **Engine:** SymphonyRecomp (a static recompilation of the PS1 game into .NET), not an emulator. The mod is about 10k lines of C# inside the game's process, plus a 729-line patch to the engine (GPU, VRAM, sound, disc reading, recompiler), pinned to three upstream commits.
- **The partner is a real second player:** each frame they swap the partner's player state into RAM and run `EntityAlucard` again with the partner's input, with rollback (up to 8 frames) and a snapshot pull past 48 px. The engine's VRAM is 1024 lines: lines 512+ are a private texture and palette bank per partner. This is the basis of M13.
- **Same shared-room design as ours (D50/D51/D57):** the first in the room runs it, the stream is entity slots 64–255 plus primitives, hits and pickups go back to it. Their stream is a full deflated copy each frame with no jitter buffer, and packets over about 1200 bytes rely on IP fragmentation: our M7 design before M7b's playout and deltas.
- **Features we lacked:** up to 3 players (6 internally), PvP (the victim's game decides), Saturn Maria and the long-coat Richter (PS1 overlays in C, `decomp-mods/*-forpsx`, AGPL: the base of M16), the PSP recast Alucard voice, fairy and Life Apple revives, per-character respawn effects, Mac support, a relay fallback.
- **Weaknesses:** players need Docker Desktop, the .NET SDK, about 15 GB and all three discs (US PS1, EU PSP, JP Saturn); setup recompiles the game on the player's machine (30–60 min). No Android. A lobby server at a fixed IP whose source isn't published. No tests or CI in the repository.
- **Why Docker:** only the extra characters need it (a MIPS compiler, sotn-decomp's Go and Rust asset tools); their overlays have disc art compiled in, so they can't ship prebuilt. Our Maria avoids this with patches of code only (`characters/maria-dx/make_patches.py`).

## Moving the player from the module
`PLAYER.posX` is relative to the camera, and the engine keeps the world position in `g_PlayerX`/`g_PlayerY`. The module's frame hook runs after the engine compares the two, so a write to `posX` alone is undone the same frame. Write both.

## Scripts that assume Alucard
- **The walk after Richter's fight** (top `post_richter_cutscene.c`, step 3) holds Left and Cross once. Richter and Maria can't clear the ledge at x=550, and pause is off. With the Holy Glasses worn, the script lets go at the first landing instead.
- **The shop's Exit** (lib `e_shop.c`, steps 16 and 9) gives the pad back after 32 frames, but scene control stays on until the player walks past x=0xFF. Debug starts hold Alucard: `as_at_start` in `session_m12.py` puts the characters in play, and without it `characters=` has no effect on them.

## What a savestate costs
Serializing takes under 2 ms and a copy about 5 ms; the hitch was the 12.5 MB going through a worker's pipe. States that stay in the worker (`Emu.keep_state`) cost about 5 ms for both games together.

## Test starts and fights
- **A debug start can sit over a drop.** Maria in the Center's did: the player fell to a floor where her scene can't go on. Her scene needs the lift at x 384 on the floor at y 455.
- **A scripted boss kill hides what a long fight does.** Karasuman's chain fight ended in about 40 frames. Left alone, he can knock a player out of the door they arrived by: `boss_karasuman_stays_shared` keeps him alive for 30 s.

## Boot time is part of the tests
An extra CD read at boot shifts every savestate made afterwards, and `no_effect_on_play` and `pvp_familiar` fail on the shifted starts. Don't add boot reads: have the host write data to expansion RAM, as `link/portraits.py` does.

## Reading a crash from an F9 report
A report's `.state` file holds the game. After the header, the `CPU` marker is followed by 8 bytes, then 36 registers (pc is the 35th), and RAM starts 6702 bytes after the marker. A game stuck at pc 0x80000080 with a changed exception vector has been written over. Compare low memory with the partner's report: `g_Timer` stopped while emulator frames went on means the game itself stopped. Reports' `presences` are the player's own, not the partner's.

A game parked in the BIOS (pc 0xBFC0xxxx, sp near 0x8444, a black screen) took an exception the kernel didn't handle. The kernel saved the game's registers in the current thread's control block: the word at 0x108 points to it, and its word holds the block's address. The 32 registers start 8 bytes in, followed by epc, hi, lo, sr and cause. Cause bits 2-6 give the exception: 6 means a jump to an address with no memory behind it, and epc is where it landed. `ra` names the caller. In report 20261104-104320, epc 0x2F0F1F00 and ra in `func_8010A234` meant the menu's exit called a weapon overlay that was never loaded.

**Was it in the partner's body's frame?** The body runs with its own state swapped into the game's (`partner.c` Swap): entity 0 is the body, and slots 1-63 are its entities. If entity 0's screen position matches the partner's presence rather than the player's own, the game stopped in the body's frame, and a bad entity there is the body's (reports 20261123-151252 and -222820: the body's dropped Pot Roast).

## The Prologue runs retail Richter's code
In ST0 the module loads retail RIC.BIN, not Co-op Richter (`PointRichterLoad`), and `CharacterLoaded()` says Richter there whoever the player chose. Retail's `RicUpdatePlayerEntities` indexes its own table with any entity id in slots 4-63: an id only Co-op Richter's loop knows (the hit number's 0xCF, familiars' 0xD0-0xDF, off-hand weapons' 0xE0+) jumps into garbage there. Anything that spawns such an entity skips ST0 (#475). A report parked in the BIOS with epc 0x70001 and ra in `RicUpdatePlayerEntities` is this.

## SOTN Ultimate re-points Richter's load
Ultimate's DRA (its `src/dra/cd.c`) sets `g_LbaBinRichter` to its own RIC.BIN (or RIC2.BIN, MARIA.BIN) as each `CdFile_RichterPrg` load starts, over anything the module set before. So on its disc a load always brings Ultimate's file into Richter's slot; Co-op Richter's code is copied in from `COOPRIC_ADDR` after the load (`character.c`, #447). To tell which code is in the slot, compare RAM at 0x8013C000 with each file.

## Loading an F9 report's state
A report's state won't load as it is: the disc's path is blanked, in the header and in a trailer after the data. `harness/replay.py` points both at this machine's disc. `scripts/read_report.py` prints who was where from a report's memory, without an emulator.

## Doorways have gaps
The east door of the Marble Gallery's corridor (room (45,25) to (60,25)) has a one-tile gap in its floor under the door. Alucard's door walk crosses it. Richter's and Maria's walks check for a fall, and they drop in. In there, the wall pushes the player 13 px, which is through the door: the room changes, and the same happens on the other side, forever.

## Camera limits are a floor
`g_Tilemap.height` isn't only the camera: with no room below, a player is held there. A player past an `EntityLockCamera` it never ran for stands at y 251 on nothing, off the screen. If a report shows that y, look at the limits.

## ANIM_FRAME_LOAD
Bit 15 of `animCurFrame` means "the sprite is already in VRAM, don't upload it". A dead player's last frame has it: a body stuck at a frame like 0x8022 is a dead body.

## A mailbox can exist before its module runs
`magic` and `version` are set before the module's code runs, and a command written in that gap is lost. Anything sent to a booting game waits for nonzero presence flags: a running module always sets `IN_PLAY` or `BUSY`.

## The ending's movie stops g_Timer
`g_Timer` ticks in `MainGame`'s loop, and the ending's movie plays in its own (`VSync`, `StGetNext`). So in `Game_Ending` a stopped timer isn't a hang.

## Primitive chains need their full length
An entity's primitives are a linked chain, and its code walks them all. A chain cut short when a guest takes an entity over runs that code off the end (a Beelzebub part has 256 and froze the game). `CompleteChains` rebuilds them on hand-over.

## Fist weapons are primitives
A fist weapon's entity has no sprite (`animCurFrame` stays 0). Its overlay (`w_001.c`) draws four primitives on tpage 0x1A, and Alucard's own body plays the punch. So the link's weapon sprites carry nothing for a fist. Richter and Maria draw a crop of Alucard's own body frames instead (`DrawArm`, D164): frames 125-127 hold the reach, in front of x +12 and above his cape.

## The Android app has its own file list
`android/build.sh` stages the app separately from `scripts/build_release.sh`. A file added to one isn't in the other: 0.13 to 0.16.0 shipped an APK without `maria-partner.bps`, and every game start on Android with Maria's disc chosen crashed. `launcher_ship_lists` checks Maria's files are in both. On the Thor, 0.16.1 solo play holds 61 to 62 fps with the CPU at 200% (D154); a two-player session on it isn't measured.

## The Android cores are per ANDROID_HOME
`android/build.sh` ships `$ANDROID_HOME/cores`, and the bootstrap's `swanstation_android` step writes there too, so each `ANDROID_HOME` (the shared `~/android`, a worktree's `.env-local/android-home`) has its own copy that goes stale separately when `patches/swanstation.patch` changes. 1.4.10 shipped a worktree's core from before the 16 MB patch: the module writes above 8 MB, the old core mirrors it onto low RAM, and every online start on Android crashed with the exception vector overwritten. The bootstrap now stamps each core with its source (`scripts/core_stamp.py`), both builds refuse a stale one, and `launcher_shipped_cores` checks it. After changing the patch, rebuild with the `ANDROID_HOME` the release will use.

The decomp has the same trap: a worktree's `.env/src/sotn-decomp` holds `patches/sotn-decomp.patch` as it was when the decomp was last reset, and `rebuild_fixtures.sh` doesn't reapply it. The nightly's worktree kept 1.5.5's hooks after #434 changed the patch, so its game had no dive kick, and `richter_dive_kick` failed only there. `nightly.py` now resets the decomp and applies the patch before every fixture rebuild; by hand, `worktree_env.py` prints the two commands. SOTN Ultimate's build applies the patch itself.

## The APK's Python drops asserts
python-for-android compiles the app's Python with `-OO`, which removes every `assert`, call and all, and every docstring. `emu.py` called the core's `serialize` and `unserialize` inside asserts, so from the first APK until 1.5.5 every Android savestate was 32 MB of zeros and every load did nothing: moments, test castles, boss rush starts and F9 reports' memory (#428). A blank report state (only its 8-byte frame number set) means this. Never put work in an assert in code the APK ships; `launcher_optimized_python` checks it, and runs a save and load under `-OO`.

## Sound on Android
pygame on Android isn't pygame-ce. Its AudioDevice callback deadlocks, and SDL_mixer's `Channel.queue` starts the queued sound from a callback that needs Python's lock, so it starts late and the sound gaps. SDL_QueueAudio through ctypes works: `libSDL2.so` is already loaded, and `pygame.mixer` must be shut first because Android opens one device. Also, `Clock.tick(60)` there rounds to 16 ms, 62.5 fps. F9 reports' `audio` has the numbers: `path`, `underruns`, `gaps` (when, the frame gap, what was buffered), `fed_ms` against `seconds`.

## A stage's header loads before its code
A stage overlay streams in from the CD over several frames, first sector first, and the main loop runs meanwhile (`Play_WaitStagePrg`). So the `Overlay` table at 0x80180000 names the new stage's `Update` while the code there is still the last stage's. Anything that reads or patches a stage's code waits for `Play_Default`: widescreen's window patcher scanned the half-loaded Royal Chapel, widened the bell's `addiu sp,sp,320`, and the game hung in the tower (#437).

## A presence mid-load is half old, half new
While a game loads another stage (a teleport, a door to another area), its presence already has the new stage, but still the old room, the old scene's flag and a mid-load position such as (0, 4). Nothing may act on it then: a scene pull sent the partner there, and its own room change then waited for good on a graphics load of kind 0xFFFE that `LoadPendingGfx` never clears. Presences now say so (`FLIP_LOADING`), and pulls ignore them. Found by `crawl_dai`.

## A save's load takes longer than 5 s
A joint save's load (Now Loading, then the stage) takes about 400 frames in the harness and longer on a slow PC. A loading player is out of play (`BUSY`, no `IN_PLAY`), as is one waiting at the title, and the presence can't tell them apart. A command that waits for a partner to be "out of play for N frames" must not count a load it started: the room's re-sent load restarted the joiner's, every 6 s, forever (#407, report 20261130-154003). Its link log showed the 7 `load_save`s.

## Finding a place to stand in a room
An arrival inside a wall or ceiling goes wrong in ways no player would see (it can land in another room, or in a scene), so tests arrive on a floor. A room's collision is in sotn-decomp's extracted stage files (`assets/st/<stage>/layers.json`, the fg tilemap, the tile definition's `_cols.bin`): nonzero is solid. NO1, RLIB, RNO3 and RARE have no extracted room table.

## An arrival keeps the speed it had
A teleport (a pull, a map teleport, a revive) puts the player at the partner's ground spot, but the player kept its velocity from before, and the ground spot is the doorway the partner came in by until the partner lands. Pulled into a boss's room right after the partner, a walking player slid straight back out through the door. `ArriveFinish` now zeroes the speed and keeps the spot 40 px from a room's left and right edges. Adding the move to `g_PlayerX` as well counted it twice: the frame's own update derives it from the entity's move (boss rush's joiner landed elsewhere).

## A save room is never left for a pull
`D_80137598` is DRA's "in a save room". `CanBePulled` refuses then, so a partner standing in a save room is pulled into a boss fight only once it walks out (`edges_boss_pull_waits_for_the_save_room`).

## When a test's game process dies
Each game process writes a native stack trace (faulthandler) to `coop-worker-<pid>.txt` in the temp folder, and the harness reports the exit code (a negative one is the signal) and that trace. Issue 142 was found this way: a SwanStation segfault in `UncheckedReadMemoryHalfWord`. For a native crash, swap in a `RelWithDebInfo` build of the core (`cmake -B build-dbg`), run with `ulimit -c unlimited` (the core file lands in the worktree), and read it with gdb: `CPU::g_state.regs`, and `Bus::g_ram` plus a PSX address for the game's RAM. Then map the PSX pc through `coop.elf` with `mipsel-linux-gnu-objdump -d -l`.

During a stage change, `g_StageId` is the next stage from `Play_PrepareNextStage` (4) on, but its overlay isn't in RAM until `Play_LoadStagePrg` (9) is done. Anything that looks up the current stage's addresses (`FindOverlay(g_StageId)`) only does so with `g_GameStep == Play_Default`. Issue 142 was `ResyncSpawner` walking the old stage's memory as the new one's layout list.

## The randomizer's disc (sotnrando 26.07.13, checked 2026-11-05)
- It writes raw offsets in the track 1 image (sector headers included) and recomputes each sector's checksums itself; its `.ppf` leaves the checksums to the player.
- Items: `zone.items + 2 * index` is the stage's `PrizeDrops` (same offsets as the decomp's maps), and the value is `(candle << 8 | id) + 0x80` for an item. Candles and enemy drops are other tables.
- Its own code lives in low RAM (`0x8000C000`, its `FrameHook` target) and in `WARNING.TIM`'s sectors on the disc, which it overwrites. Co-op uses neither.
- **Its option code runs from the heap.** `randoFuncMaster` (`src/util.js`) puts a jump table and about 2 KB of MIPS at `0x800988B0`, read from the disc (`0x3711A68`) by a hook DRA calls: that's `D_800988A0`, the end of main's BSS, where `InitHeap` starts the heap. It isn't in any savestate of a disc without the randomizer. Report 20261127-033803 hung (reserved instruction, epc `0x8009897C`, ra `0x800988F8`) because 20 bytes at `0x80098978` had been written over (`00000000 ffff0000 00040001 0000ffff 00040002`) on the way into Medusa's stage (RBO3); the other 1,972 bytes matched `util.js`. What wrote them isn't known (#387).
- The seed and `<version> <preset>` are Shift-JIS text at `0x04389C6C` and `0x04389C8C` (its `setSeedText`). A hyphen comes back as U+2212 after NFKC.
- One seed URL on one randomizer version gives the same disc byte for byte, so two players' co-op discs match.
- Some presets take minutes to generate, since the randomizer retries placements until a seed is completable. From its command line (`node randomize`, pinned `3522dc6`), four presets never finish: **gem-farmer** and **bingo** crash in `randomize_relics.js:1249` (`target.min`: they have no `complexityGoal`), and **glitch** and **glitch-legacy** search past 15 minutes with every seed tried. That's the command line, not co-op: `mods.py` leaves them out (`RANDO_CANT_MAKE`), and a player's disc from sotn.io layers the same way as any other.
- **Start-room presets** (`startRoomRandoMode`, `startRoomRando2ndMode`: 12 presets, e.g. open, rampage, chaos-lite) rewrite NO3's room table at `NO3.BIN+0x3CC4` (`rooms`, 8-byte `RoomHeader`s). Retail room 16 (the corridor after the drawbridge, cells 4–10,40) becomes a one-cell "CD room" at (4,40). Room 24 becomes a teleport room at (5,40), with load `{100, 0xFF, 0, 0}`: entering it takes DRA's teleport entry 100 (`0x800A2844`), which the preset points at the seed's start room. Retail room 24's own content (Holy Mail) is unreachable on these seeds. Co-op's own teleport only targets a room the partner is in, so it's unaffected (#178).
- **2nd-castle start-room presets** (`startRoomRando2ndMode`) also patch NO3's `EntityTrapDoor` (disc `0x4BA934C`, back to `0x801BA4AC`). Stepping on it sets `g_StageId = 0x20` and calls `func_800F2120`, while the player stays in NO3's room 0. The game then counts as the 2nd castle, for the preset's gravity-boots rule, until the CD room's teleport. A new game auto-walks both players onto it. Co-op's presence reports that fake stage, so a teleport to such a player goes to the real RNO0 (#179).
- A disc image is 540 MB, and under WSL Linux's disk is a file on C: that never shrinks: keeping one per preset (72) filled C: and stopped WSL. Only the tested presets keep theirs (`mods.TESTED`).


## Other mods' Richter and Maria (checked 2026-11-07)
- **SOTN Ultimate's Saturn characters are converted, not patched.** Ultimate Richter (`RIC2.BIN`) is retail Richter's code with the Saturn's long-coat art, which `tools/build_ric2.py` redraws onto the PS1's sprites: it narrows the Saturn's 1.25x-wide images back, matches each PS1 sprite, and recolours the body palettes. Saturn Maria is `src/ric` built again with `MOD_MARIA_SAT`, with her art made by `gen_mar_assets.py` (925 lines). Neither output is in any file on a disc, so a BPS patch of one disc file (how both Marias ship: D7, M8 §4) can't make them. The player's machine would have to run the converters.
- **The Saturn disc Ultimate needs** is the Redump *Akumajou Dracula X: Gekka no Yasoukyoku (Japan) (2M)*, Track 1 MD5 `32f037579707e192320db6e8f24ef571`. Knight0fDragon's English fan translation (v1.021) has another MD5 (`e529505a…`). Ultimate's converters read `GAME.PRG`, `RICHTER2.PRG/.CHR`, `RIC_W2.CHR`, `MARIA.PRG`, `MAR_W.CHR`, `0.BIN`, stage files and `SD/*.PCM`.
- **Alternate Scarlet Symphony's Richter Mode:** [sotn-editor](https://github.com/pddmergilla/sotn-editor) is GPL-3.0 and public. Richter Mode is in it as `tools/extra-hacks/specs/final/richter-mode.json`: byte edits (`off`/`on` hex for `DRA.BIN` and other files, about 30 KB changed), not C source. A few smaller Richter boss fixes do have C (`tools/bosses/richter-stopwatch-crash/*.c`). Its DRA edits overlap the places our hooks go, and it's built for the ASS -Final- disc layout. Taking it as a character would need its source, or a port of its bytes onto our DRA.

## Hand items, VRAM and palettes for Richter and Maria
- **Richter draws from the left hand's area.** DRA loads a hand item's graphics at 0x240,0x100 (right) and 0x240,0x180 (left). Richter's whip links (`spritebank2`, tpage 32 + unk5A 0x46 = 0x66) and his effects with unk5A 0x66/0x67 are in F_GAME2 at 0x240,0x180; nothing of his is at 0x240,0x100. The menu loads the left hand's graphics for any item, food and shields too (a Pot Roast loads weapon id 21). The module keeps his area from his load (`OffhandRicKeep`, at 0x80708000) and puts it back after each left-hand load; a left-hand weapon's sheet goes to 0x240,0x100 for ○ (issue 195).
- **Some weapons upload their own palettes.** The Estoc (`w_051`) and the Monster Vials (`w_040`-`w_042`) animate a colour and `LoadImage` g_Clut's 0x110-0x13F to VRAM rows 0xF1-0xF3 themselves. In Richter's and Maria's games those rows are their own palettes, so run as a partner body's weapon (#343) the upload recoloured them (#493). `vram.c` now sends a weapon program's uploads to the body's bank while the body's weapons run (`g_CoopWeaponUploadBank`).
- **Palettes 0x2D0-0x2FF are the stage's too.** The off-hand weapons' entities use those numbers (OFFHAND_PALS), redirected to the second bank. Redirected for the whole RenderEntities pass, the castle entrance's Bloody Zombie (0x2D6, its body's parts 0x2D8) went invisible. The weapons now draw in a pass of their own (issues 206, 164).
- **A GfxEntry's xy is y low, x high.** DRA's `LoadPendingGfx` passes `xy >> 16` as x, and `GFX_ENTRY`'s first argument is the y (Maria's HUD set: `GFX_ENTRY(0x100, 0x2C0, ...)` is x 0x2C0, y 0x100). The second-bank bit for a partner build's queued loads goes in the low half. In the high half it was x bit 9, already set from x 0x200: Maria's HUD, font and guardians went over player 1's HUD name ("MARIA" in Richter's box), sheet and, for guardians at x 0x100-0x1C0, the stage's enemy graphics at 0x300-0x3C0 (issue 165; `partner_graphics_stay_in_their_bank_*`).
- **Their stat totals and hit numbers (issue 171).** `g_Status.statsTotal` (base plus gear: what attacks and the status page use) is worked out by DRA's `make_all`, which Alucard's level-up path runs and Richter's and Maria's don't: a level raised their base stats only. The module calls it after each level-up. Alucard's hit number is `CreateHPNumMove` (DRA entity 19, slots 0x38-0x3F); their entity loops run their own tables, so the module makes it with id 0xCF, which their loops route to DRA's code through the fixed word `g_CoopNumberEntity` (0x80280050).
- **The familiar list's pictures are Alucard's only.** They're F_GAME.BIN's strip 0x1A, which the game's load puts at VRAM (0x380, 0x181), 32x127, with palettes 0x1D0-0x1D6 in row 0xFD (`MenuFamiliarsDraw`, `src/dra/cd.c`). Richter's and Maria's games load F_GAME2.BIN (our `cd.c` patch reads `PL_CHARACTER`), which leaves that corner blank and has their own colours in the row. The module puts Alucard's in while the menu is open (`portrait.c`, #298). A character switch by a load from an Alucard game keeps Alucard's corner; only a game started as them shows the blank.
- **Maria's run (L1/R1) starts at 8 px a frame.** At 8 she went far enough into a step's wall in one frame (the Marble Gallery's dolls corridor, NO0 room 0, x 422) for the game's collision not to push her back: she sank and fell out of the room. 7 and under hold; it's capped at 6.5 (issue 172).

## Shaft's orb without the Holy Glasses
In the Castle Keep fight with Richter (BO6), Shaft's orb (entity 0x40, `src/boss/bo6/us_3E79C.c`) is unhittable without the Holy Glasses (head slot, item 0x22): the bad ending's way. It's drawn with `PAL_FLAG(PAL_PLAYER_HIDDEN)` (0x810D) to be unseen, a palette that's blank only in Alucard's game. For Richter and Maria the module keeps any BO6 stage entity with that palette out of RenderEntities (issue 189). It comes out about 1800 frames after arriving in the arena.

## The keep warp between the castles (retail; found 2026-11-14, #277's report)
Retail has a hidden warp between the two Castle Keeps, with no progress check: in the big keep room (TOP room 2, (30,5)-(37,12); RTOP room 2 is its mirror), stand still in front of the tall carved stone doorway and press up (`GetTeleportToOtherCastle`, `src/dra/692E8.c`: TOP at world (8000, 2127), RTOP at (8384, 14407), within 3 pixels). The screen flashes white, and teleport 0x25 or 0x26 (`D_800A245C`) moves you to the other keep: from RTOP you land at (320, 847) in TOP. So a player can reach the inverted castle before freeing Richter, and come back. Richter's door (`g_RoomBossTeleports`: TOP (0x21, 0x08)) loads his fight while `TIMEATTACK_EVENT_SAVE_RICHTER` has no record, so a castle that went this way meets Richter again, as retail does. In a report: a stage change from 0x2B to 0x0B with no load step, at (320, 847).

## Telling a boss's entities apart in a shared room
A guest's copies have no update function of their own (pfnUpdate 0: the guest's stage update is
switched off), and in the authority the module wraps boss updates for aggro (boss.c), so a
stage entity's pfnUpdate doesn't identify it in co-op. Use its entityId (and palette): Shaft's orb
in BO6 is entity 0x40 (palette 0x8252 seen, 0x810D hidden), Richter is 0x16 in slot 64 (BO6's
`RIC`). The guest's stage update and spawner are `GuestUpdate` and `Stub` while it's the guest;
a stage overlay's own table is its header at 0x80180000 (the `Overlay` struct g_api.o is copied
from), which is how a stub left in after a role ends is put back (#285).

## Arenas without side walls
Richter's (BO6), Shaft's and Dracula's (RBO6) and the Succubus's (DRE) rooms have no wall tiles at their sides: the screen's edges are the walls. Alucard's `CheckWallRight`/`Left` (`src/dra/6BF64.c`) report a wall at x 248 and 8 in those stages; Richter's and Maria's (`RicCheckWallRight`, `MarCheckWallRight`) never had to. The possessed Richter's tackle and Blade Dash hit with `DAMAGEKIND_5`, which flings the player until they meet a wall (`RicStepHit` step_s 2). Past the edge, DRA's room code holds them at x 255 (`src/dra/5087C.c`, no room to load), where no wall is ever met (#188). In a report, step 10, step_s 2 at x 255 is this. Note that Richter's and Maria's `CalcPlayerDamage` (the short one at the top of `5D5BC.c`) never makes kind 4 or 5 from a hit's size: only the attack's own `hitParams` can.

## Heals only Alucard takes
The faerie's potions (`src/dra/7E4BC.c`) and Healing Mail (`src/dra/5F60C.c`) don't heal: they set `g_Player.healKind` and `healAmount`, and Alucard's player code applies them (`src/dra/692E8.c`). Healing Mail also needs `PLAYER_STATUS_UNK4000000`, which only Alucard's walk sets. Blood Cloak's hearts and Fury Plate's defense live in Alucard's `HandleDamage`, which Richter's and Maria's hits don't go through (#202).

## The game's art and sound, for the launcher (found 2026-11-10, USA disc)

Read from the player's disc by `launcher/gameart.py` and `launcher/gamesound.py`. Sources: sotn-decomp's `config/gfx.game.json`, `config/assets.us.yaml`, `src/dra/menu.c`, `src/dra/sound.c` and `src/st/sel`.

- **`BIN/F_GAME.BIN`** is 32 sheets of 128x128 4-bit pixels, 0x2000 bytes each (64 bytes a row, the low half of a byte is the left pixel), then the palettes at 0x40000: 16 colours of 2 bytes each, and an 8-bit picture uses 16 palettes in a row. Colour 0 is clear.
  - **Menu font:** sheet 0x30000, palette 150. 8x8 glyphs, 16 a row; a character's code is its place (`MenuDrawChar`: u = (ch & 0xF) * 8, v = (ch & 0xF0) >> 1). It has the four PlayStation button symbols and arrows in its last rows.
  - **Logo:** two 64x128 8-bit halves at 0x2C000 and 0x2E000, palette 208.
  - **Alucard's pause-menu portrait:** 64x128 8-bit at 0x24000, palette 80; the top 96 rows.
  - **The settings' ON / OFF switches:** sheet 0x38000, palette 0x97, at (0,112) and (48,112), 48x16.
- **The pause menu's windows aren't textures.** Each is a gradient rectangle from `windowColors * 8 - 0x20` at the top to `+ 0x20` at the bottom (the default colours 0, 0, 8 give (0,0,32) to (32,32,96)), with a 1-pixel white border (`MenuDrawLine`). The cursor is a red rectangle behind the row whose red pulses between 0x60 and 0x7F every 32 frames (`MenuDrawRect`). There is no hand cursor in the pause menu.
- **The file select's animated icons are the memory-card save icons.** 16 of them, three 16x16 4-bit frames each, in `DRA.BIN`: palettes at 0x518 (32 bytes each), icons at 0x718 (0x180 bytes each, frames one above the other, 8 bytes a row). A save's icon is picked at random when it's written (`StoreSaveData(..., rand() & 0xF)`) and kept in the save as `info.cardIcon`; the file select shows frame `timer % 3`.
- **Richter's and Maria's portraits** are their cutscene ones, 48x72 8-bit with 128 colours (`link/portraits.py`).
- **Music is streamed CD-XA** in `SD/XA_STR1`: eight channels taking turns, sector by sector. `DRA.BIN`'s `g_XaMusicConfigs` at 0x1D224 has 16 bytes a track: sector within the file, length, file number, channel, volume. A music id is the row + 0x300. The game seeks to the sector plus the channel number. The row after a track is where it starts again from when it loops. The title screen and file select play **Prayer** (`MU_PRAYER`, 0x332): 115 s, looping from 57.7 s. Decoding it in Python takes about 2 s.
- **A menu sound** is a row of `g_SfxData` (`DRA.BIN` 0x1F554, 7 bytes: bank, program, note, volume, mode, tone, unknown), id - 0x600. Bank 9 isn't a bank: the sound is a script, `g_SfxScripts[program + 1]` (pointers at 0x21ECC), a list of 6-byte steps (bank, program, note, tone, volume, frames) ending in 0xFF. The samples are in `SD_J010.VH` / `.VB`, a standard PlayStation sound bank (VAB). The file select uses 0x67B (move), 0x633 (confirm), 0x67D (its back and main-menu select) and 0x686 (error).
- **LEVEL UP and Summon Spirit freeze the game** (`Engine_5`, `g_unkGraphicsStruct.unk28` = 3) until their own entity ends and sets it back to 0. Nothing else sets 3. If the entity goes early, the game stays frozen with the player standing still. The partner's body runs Alucard's code with player 1's level and EXP (they're outside its status), after the stage's update, so it could make player 1's level-up. It now sees no EXP and leaves the freeze as it was, and the module lifts an orphaned freeze (#376).
- **Richter's Stopwatch stops the stage** with `g_unkGraphicsStruct.D_800973FC` = 1 (`st_update.h` skips the enemies), and only its own entity's end sets it back. A Richter partner's body runs it in the other game too, so the body leaving early left that game's enemies frozen for good; the module lifts it when the body goes (#442). Alucard's Stopwatch uses `pauseEnemies` instead.
- **Only our Richter and Maria can run a familiar.** A player's entity loop has to send ids 0xD0-0xDF to the familiar's code, as DRA's does for Alucard. Our Richter and Maria are patched for it (COOP_RIC, COOP_MARIA). The other mods' characters (Ultimate Richter, who is retail Richter; Saturn Maria; Ultimate Maria) read past the end of their own entity table and jump to garbage. Relics are shared, so they can switch a familiar card on (#371).
- **The CD music's volume is set every frame by the game's sound update** (`func_801361F8`, after `DrawOTag` in the main loop): `g_CdVolume`, or 0 while `g_MuteCd` is set. The game sets `g_MuteCd` itself while paused (`MuteCd`, `UnMuteCd`). Writing the volume from anywhere else lasts only until that frame's update, so a mute has to go through `g_MuteCd`. Our first mute wrote 0 each frame and lost: the muted game's music played in a slice of every frame, a crackle under the other game's music (#347).
- Our decoder plays each tone at its note and volume and ignores its envelope (attack, decay, release), so a sound's tail can differ slightly from the console's.

## The characters' sprites (found 2026-11-11), for the main menu's title
`launcher/sprites.py` reads one standing frame of each from the player's discs. A sprite sheet is a table of pointers to frames, each width, height, pivot x, pivot y, then 4-bit pixels (low nibble left); frame 0 is standing.
- **Alucard** is drawn from parts as he plays (`AluFrame`, DRA), so no whole frame of his exists in DRA. The Doppelganger's stage, `BOSS/BO4/BO4.BIN`, has the same body as whole frames (table at 0x435C, loaded at 0x80180000); drawn in Alucard's own palette, `F_GAME.BIN`'s first (palette 0x100, at 0x40000), it's him. The frame faces left.
- **Richter:** `BIN/RIC.BIN`, table 0x20 at 0x8013C000; palette 0x120, `F_GAME2.BIN` at 0x40400.
- **Maria (PSP):** the DXC disc's `PSP_GAME/USRDIR/res/ps/PSPBIN/maria.bin`, loaded at 0x09228A00. On the PSP a sheet's table comes after its frames: back from 0x2D560 while the words point into 0x1D750-0x2D560. Palette at 0x14B18.
- **Richter (Saturn):** his blob is RIC.BIN in the coat after a 32-byte header; the word after "RIC2" points to the coat's palettes (a count, then each palette's number and 16 colours): 0x120 is his body.
- **Maria (Saturn):** `MARIA.PRG`/`MARIA.CHR` through `saturn_maria.MariaSaturn` (her first one-part frame, palette bank 0). The Saturn's colour 0 is a real colour, unused: treat it as clear.

## An overlay's state isn't all in its BSS
A variable the decomp defines with a starting value (`s32 g_BossMgrState = 0;`, `s32 g_bossDoorsLocked = 0;`) is in the overlay's `.data`, not its BSS, even when the value is 0. A shared room's snapshot used to carry only the BSS, so a guest kept its own stale copies: when the room passed to it mid-fight, the fake trio's count of fallen fakes (RBO0 `D_us_801806B4`, which ends the fight at 3) and Darkwing Bat's state were wrong, and the fight never ended (#248). `scripts/gen_overlay_table.py` now lists every overlay's such variables (file-scope scalars defined with a value, from the sources; statics' addresses from the ELF with `nm`, since the map lists only globals), and the snapshot carries their words after the BSS.

## The ending's dialogue waits for the music to stop
SEL's ending cutscene waits before each line for `func_80131F68()` to say no sound is playing: `D_8013B61C` or `g_PlayingXaBgmId != 0` (op 0x11). A death scene's fade stops the stage music with `SET_STOP_MUSIC` (`CdFadeOut2`, which zeroes the id once the CD is paused). A game sent into `Game_Ending` without that keeps its old id for good, since the ending's own CD reads end the stream without clearing it, and waits at the first line forever (#257). Anything that starts the ending by hand must stop the music first.

## Stage entities live in slots 64 to 255
`g_Entities` has 256 slots, and the stage's are 64 to 255 (`STAGE_ENTITY_START`, `TOTAL_ENTITY_COUNT`). The spawner puts most of a room's objects at 192 and up, so a scan of 64 to 191 sees almost nothing (`widescreen_edges.py` did, until #260). The same windows are written two ways in the stages' Update: signed (`slti 321`, with an `addiu -64` nearby) and, in most stages, unsigned (`(u16)(x + 64) < 385`: `addiu 64; sltiu 385`, and `addiu 128; sltiu 513` for -128..384). The y windows use the same offsets and end at 353 and 481.

## A snapshot's chain counts
A stage entity's primitives can be a long chain: a boss's life-up reward (`EntityLifeUpSpawn`, every boss stage) walks 385. A snapshot sends the first 64 and says how many more there are; a guest that takes the room over lengthens its copy to that. With the count in a byte, 255 more was the most, so the reward was handed over 319 long and wrote through a null pointer into low memory (#288). An F9 report shows it: low memory near address 0 holds primitive fields and pointers, and the entity's chain in the dead game ends early.

## Warp rooms: the Entrance is always on
Each warp room's entity sets bit 0 of `g_CastleFlags[WRP_UNLOCKS]` (the Entrance's warp) as well as its own when it loads (`src/st/wrp/warp.c`). So the first warp room a player finds already teleports to the Entrance's, in the original game too. A report of "a teleport before finding a second" is that.

The warp entity (`EntityWarpRoom`, entity 0x16) warps the game's own player: it reads `g_pads[0]` and moves `PLAYER`. In a shared room the guest only had the authority's copy, so the guest's Up did nothing, and it drew the authority's fade to white, which stayed on screen once the authority left (#290). It's on the guest's own-scenery list now (`scripts/gen_overlay_table.py`), as red doors are: each game runs its own. The list matches names, and the decomp renames things as it goes: Underground Caverns' water and parallax (`src/st/cavern_bg_effects.h`) were `func_us_*` by the pinned version, so the pattern missed them and a guest drew the authority's (#440). The generator now takes every update in that header by name.

## The sotn.fun wiki (read 2026-11-16)
[sotn.fun/wiki](https://www.sotn.fun/wiki/Main_Page) is the speedrun and decomp community's wiki: 39 pages, many of them stubs. The ones worth coming back to:

| Page | What's there |
|---|---|
| [RNG](https://www.sotn.fun/wiki/RNG) | The two generators (below) |
| [Damage-output](https://www.sotn.fun/wiki/Damage-output) | Alucard's ATT, damage and critical formulas (from GameFAQs; one worked example is wrong) |
| [Fire Boomerang Super Jump](https://www.sotn.fun/wiki/Fire_Boomerang_Super_Jump) | Entity factories and their slot pool (below) |
| [Overlay](https://www.sotn.fun/wiki/Overlay) | Every build's files with sizes and hashes (US `DRA.BIN` 1153136 bytes), and the RAM map |
| [Entity Identification](https://www.sotn.fun/wiki/Entity_Identification) | `PLAYER.unkB8` (0x80073490) points at the last entity that hurt the player: read its `pfnUpdate` to find an enemy's code. Set by the stage's hit detection (src/st/collision.h) on touch, and never cleared: the slot can hold something else later. F9's `about.json` has it (D210) |
| [GameShark](https://www.sotn.fun/wiki/GameShark) | A hitbox viewer (`800BD1C0 0001`, `801362B0 0001`) and debug prints outside play. In the US build only the drawing is left: `g_DebugEnabled` and `g_DebugHitboxViewMode` (1-4: the boxes' blend, 1 half-transparent) make `MainGame` call `DrawEntitiesHitbox` (src/dra/66590.c; white: the player's, green/red/blue/magenta by `hitboxState`). F9 uses it (D210) |
| [TPAGE layout](https://www.sotn.fun/wiki/TPAGE_layout), [Room IDs](https://www.sotn.fun/wiki/Room_IDs) | Annotated images of VRAM's texture pages and of every room's id |
| [Glitches](https://www.sotn.fun/wiki/Glitches), [Techniques](https://www.sotn.fun/wiki/Techniques), [Death Skip](https://www.sotn.fun/wiki/Death_Skip) | Shiftline, the Infinity Glitch, speedrun skips: what players may try in our castle |
| [Alucard](https://www.sotn.fun/wiki/Alucard) | His afterimages: 6, drawn 3 a frame in turn |
| [Game Versions](https://www.sotn.fun/wiki/Game_Versions), [Ports/Saturn](https://www.sotn.fun/wiki/Ports/Saturn), [Ports/PSP](https://www.sotn.fun/wiki/Ports/PSP) | The 15 builds and their lineage; the Saturn and PSP ports |

- **Two random number generators.** `Random()` (the "nice" one: seed × 0x01010101 + 1, top byte) moves only when called: Dracula's prologue teleports, Flea Men, the Library's books. `rand()` (the "evil" one: the PsyQ LCG, × 0x41C64E6D + 0x3039) also moves once every frame, and decides drops, their rarity, a Meal Ticket's food and critical hits. Both start at 0 (Saturn's evil one at 1). Each game's `rand()` runs its own course, so a shared room's drops are the authority's.
- **Entity factories come from slots 8-15 only** (`CreateEntFactoryFromEntity`). With them full, a factory isn't made: several Fire Boomerangs in flight stop Alucard's wolf transformation midway, and he keeps his speed (the "super jump"). Anything of ours that takes those slots (the partner's body, familiars, weapons) makes this likelier.
- **Damage:** ATT = STR + MaxATT when STR ≥ MaxATT, else STR + (MaxATT - STR/2); damage = ATT × (½ when poisoned, ½ when resisted, 2 when weak) - DEF. A critical picks the highest of INT, STR, LCK and CON, each plus `rand()` 0-63: STR doubles ATT, CON adds DEF/2, LCK adds up to LCK, INT adds the square root of "the room count" (the page doesn't say which). The chance: √(LCK×2 + 0..15) - 5 + the weapon's rate, out of 256.
- **The Infinity Glitch:** in the Underground Caverns a picked-up item (a Life Max Up too) can come back after leaving and returning. The wiki thinks entity slots filling up are the cause; nobody has looked in the decomp.

## Enemies that stay dead
A room's killed enemies are bits in `g_unkGraphicsStruct.D_80097428` (`PreventEntityFromRespawning`), cleared on every room change (`func_800F2404`, `src/dra/5087C.c`): leave a room and come back, and its enemies are back, in the original game too. What stays dead is kept in castle flags: the bosses and minibosses (Slogra and Gaibon's retreat and defeat, the Scylla wyrm), and the armors that hold an item, which are collectibles (`CAT_SPIKE_BREAKER_ARMOR`, the Library's `LIBRARIAN_AXE_LORD_ARMOR`; `include/castle_flags.h`).

In a shared room the authority's world is the room, so each list must reach it: the authority's goes out in every snapshot (the guest ORs it in, #293), and a game that becomes the guest sends its own list once, as `EV_ROOMKILLS` (#452). Without that, what the guest killed while the two cameras were apart (a tall or wide room isn't shared beyond half a screen up or down, or a screen across) came back the moment they met.
- **What the Prologue's end wipes.** `InitStatsAndGear` in NO3 (src/dra/5F60C.c) sets Alucard's stats, max HP/MP/hearts, relics (all disabled) and gold from scratch, and reads Richter's HP, sub-weapon, hearts and the Dracula time attack record for the bonuses; a missing record counts as 0 s, the fastest (+5 to everything). Castle flags, the inventory and time attack records survive it. In the Prologue itself every relic is marked found (Richter's init). So anything received in the Prologue is lost, and must be sent again once in the castle. Time attack records 28-31 are unused and saved with `g_Settings`.
