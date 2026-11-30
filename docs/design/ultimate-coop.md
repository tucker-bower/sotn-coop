# Co-op on SOTN Ultimate (1.5.0)

**Asked for by** Tucker, 2026-11-29: full compatibility with [SOTN Ultimate](https://github.com/renanbianchi/sotn-ultimate) as 1.5.0's feature, with Ultimate's features and ours both available, and toggles where they overlap. This covers #52 (the PSP dub) and #48 (the Saturn character select and the PSP voices); #181 (ASS hacks) stays separate.

## What SOTN Ultimate is (v1.5, 2026-11-21)
- **A fork of sotn-decomp**, from upstream `698aab2`; our pinned upstream (`d12b397`) is only 15 commits later. It's AGPL, as we are. About 6,600 lines change in the decomp's own `src/` and `include/`, plus about 80,000 in its own folder (`mods/sotn-ultimate`). The game itself is compiled with the mod in it: DRA is rebuilt with its code moved, though its data and BSS stay at retail addresses.
- **Players build it themselves.** Ultimate's `builder.html` takes three discs (PS1 US, Saturn JP, PSP US) and makes one PS1 disc, checked by MD5 (v1.5: `bff57a70f92e84b0812b57a85450c35c`). It has released every one or two weeks: v1.3 on 11-03, v1.4 on 11-08, v1.5 on 11-21.
- **What it adds:**
  - **New areas.** The Underground Garden, the Cursed Prison, the Hell Garden and the Soul Prison, with the Saturn's enemies, the Skeleton Leader boss, the Saturn shaft in the Castle Entrance, and a sixth warp room.
  - **Items and relics.**
    - The God Speed Shoes, a sprint relic.
    - Saturn weapons 60–63, two capes, foods, and the Saturn's third hand (the Holder).
    - The Saturn's Jewel Sword rules and weapon reach.
    - The Japanese familiars, the Sprite and the Nose Devil.
  - **Characters.**
    - The Saturn Maria and the PSP Maria are playable, with the PSP Maria also as an optional boss.
    - Richter can wear his Saturn coat, as a player or as the boss.
    - Richter and both Marias get their own pause menu, button settings, and costume or version switching mid-game.
  - **Balance.** Alucard has Saturn or PS1 balance. Richter and the Marias have Ultimate or Classic: Ultimate opens the whole castle and starts them at 100 HP.
  - **Dubs.** The PSP's English dub and script, or the Japanese voices with a 2009 retranslation, or the PS1's. START skips any cutscene.
  - **Music and the rest.** The Saturn soundtrack, a Sound Mode, a Saturn-style Player Select after name entry, and about 60 fixes.
  - Its choices are kept in a spare byte of the save (`saveName[11]`).
- **How it changes the game's memory and disc:**
  - Player status (`g_Status`) grows by 0x14 bytes from `saveName` on, for 7 new hand items and 3 new body items.
  - Saves use its own "SAT4" format, which retail can still load.
  - 18 new files go before the XA stream, which it repacks.
  - It drops the 150 blank sectors after the XA stream, and its image has one track.

## What we already have from it
Ultimate Richter, Saturn Maria and Ultimate Maria are in our lobby (D180–D184). Each player's launcher makes them from their own Saturn and PSP discs, using Python ports of Ultimate's converters. These are Ultimate's v1.2 characters on the retail game: they have none of v1.4–1.5's changes, and none of Ultimate's castle, items, dubs or menus.

## How Ultimate's builder works
`builder.html` (12 MB, one page) holds five scripts:
- the audio core and the Saturn asset converter, both WebAssembly;
- the builder itself, TypeScript bundled into one script;
- a manifest of where each converter's bytes go, with an MD5 for each;
- an xdelta from the retail PS1 track to a "hollow" Ultimate disc, with every byte that comes from the Saturn or PSP disc blanked.

The builder applies the xdelta, fills the blanks from the player's Saturn (T-9527G) and PSP (ULUS-10277) discs, and checks the whole disc's MD5. Those are the same Saturn and PSP discs our launcher already takes for the Ultimate characters.

## Options
In every option, co-op is compiled into Ultimate's build. We keep a branch of Ultimate's fork with `patches/sotn-decomp.patch` merged in, build it with Ultimate's `build_disc.sh` plus our module, and ship a patch from the Ultimate disc to "Co-op Ultimate". Every Ultimate feature is then native, and co-op's work is making each one sync. The options differ in who makes the Ultimate disc.
1. **An Ultimate mod preset: our launcher runs Ultimate's own builder (recommended).**
   - Mods › New preset › SOTN Ultimate. The launcher builds the Ultimate disc from the PS1, Saturn and PSP discs it already holds, then applies our patch. The player never sees Ultimate's builder page.
   - We choose the Ultimate version. Each of our releases names one Ultimate release: its `builder.html` from Ultimate's GitHub release, checked by SHA-256, and the co-op patch made for it. A newer Ultimate reaches players with our next release, once it passes our tests.
   - The builder's scripts run unchanged in Node, without a browser. The spike shows it: the exact v1.5 disc in 8 minutes, using 2.8 GB of memory.
   - On a PC, the launcher downloads the pinned Node and `builder.html` the first time a player makes the preset (about 30 MB and 12 MB, each checked by SHA-256), from nodejs.org and Ultimate's GitHub release. The installer doesn't grow, and we don't redistribute Ultimate's code.
   - **On Android, the same prerequisite step installs nodejs-mobile.** The first time a player makes the preset, the launcher downloads nodejs-mobile's pinned Android release from its GitHub release and keeps the one `libnode.so` for the phone's ABI (62 MB for arm64).
     - **The download:** the release is a 57 MB zip, checked by SHA-256 (v18.20.4: `bd7321ea…`).
     - **Loading it:** since Android 10, an app can't execute a file it downloaded, but it can load one as a library. So the launcher marks the file read-only (Android 14 requires that), loads it with `ctypes`, and calls `node::Start` on a thread.
     - **The APK:** it grows only by the NDK's `libc++_shared.so`, about 1 MB per ABI.
     - **Each launch:** Node can start once per process, so a second build in the same session asks for a restart.
     - **The builder needs two shims** on nodejs-mobile, which has no full ICU and Node 18's globals. One is a windows-1252 `TextDecoder("latin1")`; the other is `crypto` from `node:crypto`'s `webcrypto`.
   - **Proven on the x86_64 emulator** (Android 14, 5 GB of memory): nodejs-mobile ran the release builder to the exact v1.5 MD5 in 6 minutes 17 seconds, peaking at 2.4 GB. A real phone will be slower. The preset needs a phone with about 4 GB of memory, and the screen kept on while it builds.
2. **The player makes the Ultimate disc with Ultimate's builder page**, as Ultimate's players do now, and Mods › SOTN Ultimate checks it by MD5 and applies our patch. It's simpler for us, but it's three more discs to pick in a web page, and players can make a version we don't support. It stays as the fallback for phones too small to build it.
3. **Port Ultimate's builder to Python**, as we did for the characters' converters. It's about 20,000 lines of TypeScript, plus the two WebAssembly modules (FFmpeg's ATRAC3 decoder and a Rust converter), and every output must match bit for bit. It would be months of work, and it would trail each Ultimate release.

The layering we use for ASS and the randomizer, a three-way merge of sectors, can't work here. Co-op changes 36 instruction words at DRA's retail addresses, and Ultimate's DRA has its code moved.

## Where Ultimate's features and ours overlap
| Area | Ultimate | Co-op today | Proposal |
|---|---|---|---|
| Richter and Maria | Its own: Classic or Ultimate balance, a pause menu, button settings, costume or version | Co-op Richter and Maria: Alucard's engine, gear, levels and relics (castle rules) | Both kinds in the lobby: Co-op Richter and Maria, and Ultimate's Richter, Saturn Maria and PSP Maria. On an Ultimate disc, Ultimate's are its own, and our ports aren't used. |
| Balance (Alucard: Saturn or PS1; the others: Ultimate or Classic) | Chosen at Player Select, kept in the save | Castle rules (difficulty, damage, experience) | A castle rule, the same in both games. Classic and Ultimate rewrite the castle's gates, so they can't differ between players. |
| Dub (PSP, PS1 or JP) | Kept in the save; voices change scene timing | — | A castle rule: scenes are paced by their voices, so story scenes pull both players in only when the dubs match |
| Cutscene skip | START skips any scene, even the first time | Story scenes pull in the partner, and both watch them together | A castle rule, on by default. With scene pull on, one player's skip skips the scene in both games. |
| Boss Richter's look, boss Maria (Saturn or PSP) | Player Select | Boss pull and authority, by stage | Castle rules. The PSP Maria fight is another overlay of the same stage, so both games must load the same one. |
| Player Select | A screen after name entry | Our lobby chooses; we drive the new game up to name entry | Our module writes Ultimate's choice byte from the castle's rules and the lobby's character, and the screen is passed through |
| Holder (third hand, L2) | Saturn balance | "Spells on triggers" takes L2 and R2 | Both stay. The player's own settings decide L2, and Holder's button can be rebound in Ultimate's menu. |
| Their pause menu (START) | Richter and the Marias | Co-op's pause (the window and the in-game menu) | Theirs opens as it does; co-op's pause rules (the world doesn't stop online) apply to it as to Alucard's |
| Familiars | The Sprite and the Nose Devil come back | Familiars for Richter and Maria; partners' familiars drawn | The two new familiars are drawn and synced like the rest |
| Widescreen | — | The sliding window (D201) | Extended to the four new areas |

## What co-op has to learn (the work)
1. **The combined build.**
   - Merge our 24-file patch into Ultimate. 17 of those files are in DRA, `ric` and `maria`, where Ultimate also changes things.
   - Keep our DRA hooks size-neutral within Ultimate's 4-byte DRA pad.
   - Put `COOP.BIN` and its padding after Ultimate's last file.
   - Link the module against Ultimate's `dra.map`, which the Makefile already reads.
2. **The bigger player status.** Our sync of shared gold, items, levels and the partner's gear must handle the new layout and the new items. That includes:
   - hand items 169–175;
   - combined drop ids;
   - relic 30 (the shoes), kept in castle flag 0x2F0;
   - the familiars' stats, kept in castle flags 0x2F1–0x2F8.
3. **The new areas.** Each needs the following, in both castles:
   - map sharing and map teleport;
   - entities and aggro;
   - the boss (the Skeleton Leader);
   - collectibles, the Prison switch (flag 0xF9), and the sixth warp room;
   - widescreen.
4. **Partners drawn right:**
   - Saturn weapons, loaded from `WEAPON2.BIN`;
   - the Saturn coat;
   - Ultimate's Saturn Maria and PSP Maria;
   - the God Speed Shoes' sprint and afterimages;
   - the Holder;
   - the Sprite and Nose Devil.
5. **Ultimate's options as castle rules.** Balance, dub, boss looks and cutscene skip are written into both games. Saves and castles carry them.
6. **Ultimate's characters in co-op:**
   - their pause menu and button settings;
   - switching costume or version mid-game, which changes the partner's sprite set;
   - Classic or Ultimate, switched mid-game, which reopens or closes gates in both castles.
7. **The launcher.**
   - A new mod kind, `{"kind": "ultimate", "version": "1.5"}`, in Mods › New preset. It needs the Saturn and PSP discs, so it asks for them if they're missing.
   - Making it: fetch and check Node and `builder.html`, run the builder on the three discs with progress shown, check the MD5, apply our patch, and delete the Ultimate image. Only the co-op disc is kept.
   - Partners compare the preset's mods as they do now, so both must have the same Ultimate version.
   - Ultimate doesn't combine with the other mods yet. ASS and the randomizer layer onto retail DRA.
   - The lobby lists Ultimate's characters.
   - The castle settings show Ultimate's options.
8. **Tests.**
   - Every test can run on an Ultimate disc built here from source.
   - A new `ultimate` category covers the following, each with two real games:
     - both games boot;
     - a walk into the Garden together;
     - the Skeleton Leader with boss pull;
     - a Saturn weapon on a partner;
     - the shoes' sprint;
     - the PSP-dub scene in sync;
     - a Saturn Maria and PSP Maria pairing;
     - a save and reload.

## Spike (2026-11-29): it works
- **Ultimate v1.5 builds here from source, byte for byte.** The disc's MD5 is `bff57a70…`, the release's. So we can make a patch against the exact disc players have. `research.md` has the steps it took.
- **Our decomp patch merges.** 19 of its 24 files apply cleanly to Ultimate. The other 5 conflict only where both sides add lines at the same place (DRA's `42398.c`, `5087C.c` and `dra.h`, `ric/pl_steps.c`, `gen.py`), and were resolved by keeping both.
- **The combined build passes Ultimate's own checks:**
  - DRA's data and BSS are where Ultimate needs them;
  - the literal sectors in `cd.c` and SEL match;
  - the XA headers are rewritten;
  - the dub scripts are applied.
- **The layout fits.** DRA still ends at `0x801B9870` with the size-neutral hooks, so the boot stub goes in its last sector as on retail. No Ultimate file moves, and our four files go after the XA stream.
- **The module boots and runs on Ultimate.** It loads from the disc, and its update hook is called every frame. One game went through:
  - the title;
  - Ultimate's Player Select;
  - the opening video;
  - the prologue as Richter, with the module's heartbeat counting (12,253 frames).
- **The patch is small and carries nothing of Ultimate's.** The patch from Ultimate v1.5 to co-op Ultimate is 1.4 MB. Only 2,924 bytes change inside Ultimate's image: the hooks, the boot stub and the disc directory. The rest is our own files.
- **Ultimate's release builder runs headless.**
  - Node loaded the v1.5 `builder.html`'s own scripts in a `vm` context, with no browser and none of its code changed. It made the disc from our three disc images.
  - The MD5 matches the release.
  - It took 7 minutes 58 seconds, with 2.8 GB of memory at the peak.
- **The builder runs on Android in nodejs-mobile.** On the emulator, it made the exact v1.5 disc in 6 minutes 17 seconds, peaking at 2.4 GB. It needed the two shims above.
- **Not tried yet:** loading libnode inside the launcher's own process, a real phone, two linked games, Ultimate's new areas, saves, and anything in the "What co-op has to learn" list.

## Acceptance criteria (1.5.0)
- [ ] On a PC and on Android (the emulator, then a real phone), Mods › New preset › SOTN Ultimate installs what it needs on first use (Node, or nodejs-mobile) and makes the co-op Ultimate disc from the PS1, Saturn and PSP discs the launcher holds. Its MD5 is the one our release names, and a wrong disc is refused with the reason.
- [ ] The patch carries no Saturn, PSP or PS1 data: `release.py`'s game-data check runs on it.
- [ ] Two games on the Ultimate disc play together through the `ultimate` category's tests, each with two real games.
- [ ] Ultimate's balance, dub, boss looks and cutscene skip are castle rules, the same in both games, and kept with the castle.
- [ ] The lobby offers Co-op Richter and Maria and Ultimate's Richter, Saturn Maria and PSP Maria on an Ultimate disc; every pairing that runs different code has a test.
- [ ] The gate and `--full` pass on the retail build, unchanged.

## Risks
- **Ultimate moves fast.** Each of its releases needs a rebuilt co-op patch. The preset pins the version, so players never hold one we don't support. The nightly can rebuild and test a new tag, with a human-readable note if the merge doesn't go through cleanly. We support one Ultimate version at a time, the latest one we've tested.
- **The pinned downloads.** If Ultimate's author removes an old release, a pinned `builder.html` can't be fetched. Our own GitHub release could carry a copy, since it's AGPL like us.
- **Two builds.** Every co-op change has to build and pass on both the retail disc and Ultimate. The `ultimate` category keeps that cheap; a full second suite would not.
- **DRA room.** Ultimate's DRA has 4 bytes of slack. Our hooks retarget existing calls and add none, but a future hook that needs bytes would have to free them in both builds.
- **Their pause menus and START.** Co-op already special-cases pausing. Ultimate's Richter and Maria menus are new code paths for that.
- **Asking upstream.** Ultimate's author might take co-op's hooks into their fork, which would make every one of their releases co-op-ready. Worth asking once this works.
