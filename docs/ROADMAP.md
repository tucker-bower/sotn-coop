# Roadmap

**Final goal (D19):** two players explore the castle **independently** over couch co-op or online with android-pc-linux-mac crossplay capabilities, each on their own screen, with **shared progression**. Boss fights and cutscenes are sync'ed and experienced together.

Project tracking is in [GitHub issues](https://github.com/tucker-bower/sotn-coop/issues), on the [tracker](https://github.com/users/tucker-bower/projects/1) (D150).

**Releases (Tucker, 2026-11-12):** 1.0 is the first castle with any two characters (released). **2.0 is the inverted castle with any pairing of characters**, every ending working, and no soft locks: #47.

**Maintenance mode (Tucker, 2026-11-26, D236):** Tucker is stepping back. A nightly agent fixes the bugs players report and ships minor releases (`design/maintenance-mode.md`). The goals that remain:
1. **1.5: maintenance-ready.** The nightly loop runs a week without help. #300 and #301.
2. **SOTN Ultimate and ASS compatibility** (#398, #181): each mod is tested with co-op and installable from the Mods menu. ASS is in (1.4); Ultimate is built (D238, `design/ultimate-coop.md`), with #399 and #400 left for 1.5.0.
3. **2.0: the inverted castle** (#47). After it, the project is feature-complete.

Trimmed: big lobbies and battle royale (M21, M22), Thor dual screen, community characters, code signing, and the test backlog.

## Decisions needed
None right now.

## Milestones
What's been built so far. Each milestone's acceptance criteria are in its design doc, in `design/`.

| # | Milestone | State | Design |
|---|---|---|---|
| M0 | Test harness, 8 MB verified | Done | `M0-harness` |
| M1 | Link and presence | Done | `M1-link-presence` |
| M2 | Shared progression, live | Done | `M2-shared-progression` |
| M3 | Teleport, respawn, pause rules, joint saves in the game's save rooms | Done | `M3-teleport-respawn-save`, `M3b-save-rooms` |
| M4 | Shared rooms: same enemies, fight together | Done | `M4-shared-rooms`, `M4b-playtest-fixes` |
| M5 | Bosses and cutscenes together | Done | `M5-bosses-cutscenes` |
| M6 | Playable Windows build | Done | `M6-playable-build` |
| M7 | Its own repository, online PC co-op, netcode, release | Done | `M7-repo-and-online`, `M7b-netcode`, `M7b-polish` |
| M8 | Richter and Maria playable | Done | `M8-maria-and-richter`, `M8b-character-balance` |
| M9 | Android | Done | `M9-android` |
| M10 | Thor dual screen: moved to the backlog; widescreen is M19 (D111) | Moved | `M10-widescreen-spike` |
| M11 | Castles: drop-in saves, solo, shared level | Done | `M11-castles` |
| M12 | Coverage, then v1.0 | Released: 1.0.0 (2026-11-11) | `M12-coverage`, `M12-v1-release`, `M12b-offhand-like-alucard` |
| M13 | The partner as a real second player | Done | `M13-partner-player` |
| M14 | Connect the way Slippi does (cut down, D123) | Done | `M14-relay` |
| M15 | PvP, the host's option | Done | `M15-pvp` |
| — | Boss rush | Done | `boss-rush` |
| — | Castle rules | Done | `M-castle-rules` |
| M16 | Saturn Maria, the long-coat Richter, the Saturn select, the PSP Alucard voice | #48 | `M16-saturn-characters` |
| M17 | 3-4 players online, a castle's Max players (couch stays two, D220) | Done: 1.3.0 | `M17-more-players` |
| — | Rollback for the partner's body and guests' copies moved on to now, in our core's 16 MB (#86, #292) | Done | `rollback` |
| M18 | Mac and Linux (Steam Deck) builds | #50, unplanned (D236) | `M18-mac-linux` |
| M19 | Widescreen: 16:9 and 21:9, experimental, in 0.19.0 (32:9 later) | #51 | `M19-widescreen` |
| M20 | Co-op on the randomizer, the first supported mod | #144 | `M20-randomizer` |
| M21 | Co-op lobbies of 4 or 8 | Trimmed (D236) | `M21-big-lobbies` |
| M22 | Battle royale, 8 to 32 players | Trimmed (D236) | `M22-battle-royale` |
| — | Other mods' characters next to ours: Ultimate Maria, Saturn Maria (her HUD and sounds too) and Ultimate Richter | Done (#182, #185) | `character-mods` |
| — | Co-op on SOTN Ultimate, made from the Mods menu on PC and Android | #398 (built; #399, #400 left) | `ultimate-coop` |

