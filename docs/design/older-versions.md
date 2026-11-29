# Install another version

**Asked for by** Tucker, 2026-11-29, after players on 1.4.10's Android app couldn't play online (#390) and one asked on Reddit how to go back to 1.4.9.

**Goal.** When a release breaks something, a player goes back to the version that worked, from the launcher, keeping their castles and saves. When the fix is out, they go forward again.

## What stands in the way
- **PC.** Nothing much. The updater already downloads a release's installer, checks it against `SHA256SUMS.txt`, and runs it silently over the same folder (D196); the installer has no version check. Two gaps:
  - Inno Setup copies over `app\` but deletes nothing, so a newer version's files stay behind when an older one goes in.
  - An older launcher offers the newer version at every start.
- **Android.** Android refuses an APK whose version code is lower than the installed one's (`INSTALL_FAILED_VERSION_DOWNGRADE`, checked on the emulator 2026-11-29). python-for-android derives the code from the version (1.4.9 → `102410409`), so every release is higher than the last, and going back needs an uninstall, which deletes `Android/data/org.sotncoop.app`: the player's castles, saves and disc. An APK with the *same* code installs over the other either way (checked too).

## Options
1. **A version list in the launcher; Android's version code fixed from 1.5.0 (chosen).** Options › Help › Install another version lists the published releases, and installs the chosen one with the update's own download, check and installer. Every APK from 1.5.0 on has version code `102500000`, above every code that versions up to 2.x would have had, so any of them installs over any other. Android lists only 1.5.0 and later.
2. **Back up and restore castles on Android**, then uninstall and install the older APK. Works for every old version, but it's six steps, and a player who skips the backup loses everything.
3. **Release notes only:** say where the old installers are. Nothing for Android, and the older launcher keeps offering the update.

## What was built
- `launcher/update.py`'s `releases()`: the published releases (no drafts or pre-releases) with this device's installer or APK and `SHA256SUMS.txt`, since 1.0.0 on a PC (`OLDEST`) or 1.5.0 on Android (`SHARED_CODE_SINCE`), newest first, at most 10.
- Options › Help › **Install another version**: the list (the one before yours is selected), a confirmation that castles, saves and discs stay and that partners need the same version, then the install. On Android it opens the release's page, where the system installs the APK.
- **Skip this one** on the update prompt; going back skips the version you left. The launcher offers a skipped version no more, but does offer the next one.
- `android/build.sh` passes `--numeric-version 102500000`, and `scripts/release.py` refuses an APK with any other code.
- The installer deletes `app\` before it copies, so another version leaves nothing behind. `data\` stays.

## Risks
- **Going back from 1.5.0 to 1.4.x on a PC** leaves 1.5.0's extra files in `app\`, because the older installer doesn't delete it. They're only Python files that the older code doesn't import. An older launcher also doesn't know about Skip, so it offers the update at each start, and Later dismisses it.
- **Older versions and newer data.** Castles and settings are JSON that older launchers read by key. A setting made by a newer version is ignored by an older one.
- **The fixed version code is for good.** Releasing a lower code would strand every player above it, so `release.py` checks it on every release.

## Acceptance criteria
- [x] The list holds only published releases this device can install, newest first: `launcher_update`.
- [x] Going back installs the chosen release and doesn't offer the one you left again; a newer one is offered: `launcher_update`.
- [x] Skip this one stops the offer: `launcher_update`.
- [x] Android installs an APK over another with the same version code, and refuses a lower one: emulator, 2026-11-29.
- [ ] 1.5.0's APK has version code 102500000: `release.py` checks it.
