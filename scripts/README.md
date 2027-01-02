# scripts

Setup, build, generator and release tools.

| File | What it does |
|---|---|
| `android_setup.sh` | Installs the Android toolchain. |
| `bootstrap.sh` | Sets up a dev machine. |
| `build_disc.sh` | Builds the co-op disc and enforces its layout rules. |
| `build_release.sh` | Builds the Windows installer. |
| `build_ultimate.py` | Builds co-op on SOTN Ultimate's source and makes `sotn-coop-ultimate-<version>.bps`, the patch the Ultimate preset applies (D238), and the harness's savestates on its disc. |
| `core_stamp.py` | Stamps each built emulator core with its SwanStation source; the builds refuse a stale one. |
| `check_disc_layout.py` | Checks every retail file stays at its sector. |
| `check_dra_symbols.py` | Checks every DRA symbol stays at its retail address. |
| `check_fixed_addresses.py` | Checks no fixed DRA address in our code points at something SOTN Ultimate moved (D243); run by `build_ultimate.py` and the `ultimate` tests. |
| `disk_space.py` | Stops a big job when C: (under WSL) has less than 30 GB free, or `big_files`' drive does when it's set. |
| `doctor.py` | Checks this machine has everything needed. |
| `export_test_castles.py` | Exports the test castles the app ships. |
| `gen_collectibles.py` | Generates `module/collectibles.c`: what each placed collectible gives. |
| `gen_flag_gated.py` | Generates `module/flag_gated.c` and `docs/flag-gated-entities.md`. |
| `gen_overlay_table.py` | Generates `module/overlay_table.c`. |
| `make_debug_starts.py` | Makes the harness's debug, boss and scene starts. |
| `mingw-w64.cmake` | CMake toolchain for the Windows SwanStation build. |
| `nightly.py` | The nightly maintenance run (D236): deletes reports' unpacked savestates after 14 days (their zips keep them), fetches the inbox, and when something's new rebuilds the game fixtures if main's game code changed since they were built (then SOTN Ultimate's build too), runs a headless agent with `nightly_prompt.md`, and emails Tucker its summary. `local/nightly.stop` or an open `pause-nightly` issue stops it. |
| `test_nightly.py` | **Manual.** Checks which savestates `nightly.py` deletes, and that `disk_space.py` names the short drive. |
| `nightly_prompt.md` | The nightly agent's instructions: triage, fix with a failing-then-passing test, release at most once, summarize. |
| `nightly_schedule.ps1` | Registers `nightly.py` in Windows Task Scheduler at 03:00, waking the PC, with no window. |
| `fetch_reports.py` | **Manual.** Fetches the project mailbox (IMAP, an app password in `~/.config/sotn-coop/gmail-imap.txt`), each email once: the players' bug reports, unpacked into `local/reports/`, and Reddit's notices of replies to our posts and comments, into `local/reddit/`. |
| `join_report.py` | **Manual.** Joins a report sent in parts (each under 9 MB) back into its zip. |
| `read_report.py` | **Manual.** Prints who was where in an unpacked F9 report, from its saved memory, and names what last hurt each player. |
| `rebuild_fixtures.sh` | Rebuilds the disc, Maria and every savestate after a module change. |
| `redux_check.sh` | Runs the module check in PCSX-Redux. |
| `release.py` | Builds both apps and a draft GitHub release. |
| `report_key.py` | Puts the key for F9's Send button in a build. |
| `test_installer.py` | **Manual.** Installs a renamed copy of the installer on Windows, twice, and checks a new folder gets the player's data. |
| `test_installer_update.py` | **Manual.** Updates a renamed copy of the real installer on Windows while its launcher is clicked, left open or a file is locked, and checks one whole version is left. Run it after changing `installer/`. |
| `worktree_env.py` | A worktree with its own build environment (`new`), and big files moved to another drive behind links (`offload`). |
