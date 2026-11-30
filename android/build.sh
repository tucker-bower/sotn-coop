#!/usr/bin/env bash
# Builds the Android app (design/M9-android.md): .env/android/SOTN-Coop-<version>.apk, for arm64
# phones and x86_64 (the test emulators). Needs scripts/android_setup.sh once, and a disc built
# by scripts/build_disc.sh (the patch is made from it, as for the PC installer).
#
#   android/build.sh [version] [arch ...]      (default: the launcher's version; both arches)
set -euo pipefail
MOD="$(cd "$(dirname "$0")/.." && pwd)"
A="${ANDROID_HOME:-$HOME/android}"
if [ -f "$MOD/.env/src/sotn-decomp/sotn.sh" ]; then ROOT="$MOD/.env/src/sotn-decomp"; else ROOT="$(cd "$MOD/../.." && pwd)"; fi
PY="$ROOT/.venv/bin/python"
VERSION="${1:-$(grep -oP 'VERSION = "\K[^"]+' "$MOD/launcher/report.py")}"
shift || true
ARCHES=("${@:-arm64-v8a x86_64}")
ARCHES=(${ARCHES[@]})
OUT="$MOD/.env/android"
STAGE="$OUT/app"
DISKS="$("$PY" -c "import sys; sys.path.insert(0, '$MOD/harness'); from coop_env import DISKS; print(DISKS)")"
EMU="$("$PY" -c "import sys; sys.path.insert(0, '$MOD/harness'); from coop_env import ENV, path; print(path(ENV['paths']['win_emulators']))")"

echo "== patch (from your disc and our build: our changes only)"
"$PY" "$MOD/patcher/patcher.py" make "$DISKS/Castlevania - Symphony of the Night (USA) (Track 1).bin" \
    "$MOD/.env/out/disc/sotn_coop.us.bin" --out "$MOD/.env/release" --version "$VERSION"

echo "== stage $STAGE"
rm -rf "$STAGE"
mkdir -p "$STAGE"/{harness,launcher,link,patcher/maria,config,build/coop,bios,bin}
cp "$MOD"/harness/{emu,session,coop_env,module,savestates,bots}.py "$STAGE/harness/"
cp "$MOD"/launcher/*.py "$STAGE/launcher/"
cp -r "$MOD/launcher/assets" "$STAGE/launcher/"
cp -r "$MOD/launcher/ui" "$STAGE/launcher/" && find "$STAGE/launcher/ui" -name __pycache__ -prune -exec rm -rf {} +   # the menus in the game's style
cp "$MOD"/link/*.py "$STAGE/link/"
cp "$MOD"/patcher/{bps,patcher,sectors,layer,ppf,randomizer,modded,sectordiff}.py "$MOD/patcher/collectibles.json" "$MOD/.env/release/sotn-coop.bps" "$MOD/.env/release/manifest.json" "$STAGE/patcher/"
mkdir -p "$STAGE/patcher/mods" && cp "$MOD/patcher/mods/hacks.json" "$MOD/patcher/mods/rando-presets.json" "$MOD/patcher/mods/ultimate.json" "$STAGE/patcher/mods/"   # SOTN Editor's tested hacks; the SOTN Ultimate release we support
cp "$MOD/launcher/ultimate_builder.mjs" "$STAGE/launcher/"   # SOTN Ultimate's builder, run without a browser
cp "$MOD"/.env/ultimate/out/sotn-coop-ultimate-*.{bps,json} "$STAGE/patcher/" || { echo "no SOTN Ultimate patch in .env/ultimate/out: run scripts/build_ultimate.py" >&2; exit 1; }
ULT_V=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["version"])' "$MOD/patcher/mods/ultimate.json")
mkdir -p "$STAGE/patcher/ultimate-$ULT_V-maria" && cp "$MOD"/.env/ultimate/out/maria/*.{bps,json} "$STAGE/patcher/ultimate-$ULT_V-maria/" || { echo "no SOTN Ultimate characters in .env/ultimate/out/maria: run scripts/build_ultimate.py" >&2; exit 1; }  # its g_Status layout (launcher/ultimate.py character_patches): the patches only, never a blob (game data)
# the same as the installer's (scripts/build_release.sh): 0.13 to 0.16.0 left out maria-partner.bps
cp "$MOD"/.env/out/maria/{maria.json,maria.bps,maria-partner.bps,maria-vh.bps,maria-vb.bps,ult-maria.bps,ult-maria-partner.bps,sat-maria.bps,sat-maria-partner.bps,sat-maria.json} "$STAGE/patcher/maria/"
cp "$ROOT"/config/symbols.us.txt "$ROOT"/config/symbols.us.main.txt "$ROOT"/config/symbols.us.dra.txt "$STAGE/config/"
cp "$ROOT/build/coop/coop.map" "$STAGE/build/coop/"
cp "$MOD/.env/sys/scph5501.bin" "$STAGE/bios/openbios-fast.bin"   # OpenBIOS with FASTBOOT (scripts/bootstrap.sh)
cp "$EMU/PCSX-Redux/openbios.bin" "$STAGE/bios/openbios.bin"     # PCSX-Redux's build: savestates from before 0.12
cp "$MOD/env.example.toml" "$MOD/android/main.py" "$STAGE/"
"$PY" "$MOD/scripts/report_key.py" "$STAGE/launcher/report_key.txt"   # F9's Send button (D144)
mkdir -p "$STAGE/LICENSES" && cp "$MOD/NOTICE" "$STAGE/LICENSES/README.txt" && cp "$MOD/LICENSE" "$STAGE/LICENSES/AGPL-3.0.txt" && cp "$MOD"/licenses/* "$STAGE/LICENSES/"
# libretro.py: pure Python (its sample cores and their GL libraries aren't needed)
SP="$("$PY" -c "import libretro, os; print(os.path.dirname(os.path.dirname(libretro.__file__)))")"
cp -r "$SP/libretro" "$STAGE/libretro" && rm -rf "$STAGE/libretro/samples"
find "$STAGE" -name __pycache__ -prune -exec rm -rf {} +
echo "== cores ($A/cores: built from the current SwanStation source, #390)"
for arch in "${ARCHES[@]}"; do
    python3 "$MOD/scripts/core_stamp.py" check "$A/cores/$arch/swanstation_libretro_android.so"
    mkdir -p "$STAGE/bin/$arch" && cp "$A/cores/$arch/swanstation_libretro_android.so" "$STAGE/bin/$arch/"
    cp "$A/ndk/25.2.9519653/toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/$( [ "$arch" = arm64-v8a ] && echo aarch64 || echo x86_64 )-linux-android/libc++_shared.so" "$STAGE/bin/$arch/"   # nodejs-mobile needs it (SOTN Ultimate, launcher/ultimate.py)
done

echo "== no game data in the app"
if find "$STAGE" -iname "*.bin" ! -name openbios.bin ! -name openbios-fast.bin -o -iname "*.cue" -o -iname "*.iso" -o -iname "*.state" -o -iname "*.mcd" | grep -q .; then
    echo "game data found in the stage: refusing" >&2
    exit 1
fi

echo "== apk (python-for-android)"
# --numeric-version: every APK since 1.5.0 has the same version code (launcher/update.py
# ANDROID_CODE), so a player can install an older one over a newer one, keeping their castles
# (design/older-versions.md). Android refuses a lower code; it never needs to rise.
ARCH_ARGS=(); for arch in "${ARCHES[@]}"; do ARCH_ARGS+=(--arch "$arch"); done
cd "$OUT"
ANDROIDSDK="$A" ANDROIDNDK="$A/ndk/25.2.9519653" ANDROIDAPI=34 NDKAPI=24 \
"$A/p4a-venv/bin/p4a" apk --private "$STAGE" --package org.sotncoop.app --name "SOTN Co-op" \
    --version "${VERSION%%-*}" --numeric-version 102500000 --bootstrap sdl2 --requirements python3,pygame,pyjnius,android \
    "${ARCH_ARGS[@]}" --dist-name sotncoop --orientation landscape \
    --icon "$MOD/launcher/assets/icon.png" --permission INTERNET --permission ACCESS_NETWORK_STATE \
    --permission ACCESS_WIFI_STATE --permission CHANGE_WIFI_MULTICAST_STATE --permission WAKE_LOCK \
    --local-recipes "$MOD/android/recipes" --ignore-setup-py > "$OUT/p4a.log" 2>&1 || { tail -40 "$OUT/p4a.log"; exit 1; }
APK=$(ls -t "$OUT"/*.apk | head -1)
mv "$APK" "$OUT/SOTN-Coop-$VERSION.apk"

echo "== signing (D112: the release key, else this PC's debug key)"
read -r KS PW AL < <("$PY" -c "import sys, os; sys.path.insert(0, '$MOD/harness'); from coop_env import ENV
a = ENV.get('android', {}); e = os.path.expanduser
print(e(a.get('keystore', '-')), e(a.get('password_file', '-')), a.get('alias', '-'))")
if [ -f "$KS" ] && [ -f "$PW" ]; then
    "$(ls -d "$A"/build-tools/* | sort -V | tail -1)/apksigner" sign --ks "$KS" --ks-key-alias "$AL" \
        --ks-pass "file:$PW" "$OUT/SOTN-Coop-$VERSION.apk"   # (the key has the same password)
    echo "release-signed"
else
    echo "WARNING: no release keystore ($KS): debug-signed, can't be released or installed over a release" >&2
fi
ls -l "$OUT/SOTN-Coop-$VERSION.apk"
