#!/bin/bash
# Prepares desktop/vendor/<os>-<arch>/{python,bin}: Python and ffmpeg that go inside the app.
# Usage, on a Mac: scripts/vendor.sh mac-arm64 mac-x64 win-x64
# Everything is LGPL or more permissive, and every download is checked against its published or pinned SHA-256.
set -euo pipefail
cd "$(dirname "$0")/.."
PY_TAG=20261215 PY=3.13.18
FF=9.1 LAME=3.100
LAME_SHA=ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e
check() { if command -v sha256sum >/dev/null; then sha256sum -c -; else shasum -a 256 -c -; fi; }
DL=vendor/downloads; mkdir -p $DL

python_for() { # <target> <triple>
  local file=cpython-$PY+$PY_TAG-$2-install_only_stripped.tar.gz base=https://github.com/astral-sh/python-build-standalone/releases/download/$PY_TAG
  [ -f "$DL/$file" ] || curl -fsSL -o "$DL/$file" "$base/${file/+/%2B}"
  curl -fsSL "$base/SHA256SUMS" | grep " $file\$" | sed "s# .*#  $DL/$file#" | check
  rm -rf "vendor/$1/python" && mkdir -p "vendor/$1" && tar -xzf "$DL/$file" -C "vendor/$1"
  # parts of Python the player does not use
  ( cd "vendor/$1/python"
    rm -rf include share tcl lib/{tcl*,tk*,itcl*,thread[0-9]*,pkgconfig,libtcl*,libtk*} libs Scripts
    for lib in lib/python3.13 Lib; do [ -d $lib ] && ( cd $lib && rm -rf test idlelib tkinter turtledemo ensurepip site-packages/* lib2to3 pydoc_data turtle.py lib-dynload/_tkinter* ); done
    rm -f DLLs/{_tkinter,tcl,tk,_test}* bin/{idle*,pip*,pydoc*,2to3*,*-config}
    find . -name __pycache__ -prune -exec rm -rf {} + ) 2>/dev/null || true
}

ffmpeg_mac() { # <target> <arm64|x86_64>: built from source, so it needs nothing but macOS
  local out=$PWD/vendor/$1 work=$PWD/vendor/build/$1
  [ -f $DL/ffmpeg-$FF.tar.xz ] || curl -fsSL -o $DL/ffmpeg-$FF.tar.xz https://ffmpeg.org/releases/ffmpeg-$FF.tar.xz
  [ -f $DL/lame-$LAME.tar.gz ] || curl -fsSL -o $DL/lame-$LAME.tar.gz https://downloads.sourceforge.net/project/lame/lame/$LAME/lame-$LAME.tar.gz
  echo "$LAME_SHA  $DL/lame-$LAME.tar.gz" | check
  rm -rf "$work" && mkdir -p "$work" "$out/bin"
  tar -xf $DL/ffmpeg-$FF.tar.xz -C "$work"; tar -xf $DL/lame-$LAME.tar.gz -C "$work"
  local flags="-arch $2 -mmacosx-version-min=12.0"
  ( cd "$work/lame-$LAME" && sed -i '' /lame_init_old/d include/libmp3lame.sym &&
    ./configure --host=${2/arm64/aarch64}-apple-darwin --prefix="$work/lame" --disable-shared --enable-static --disable-frontend --disable-decoder CC="clang $flags" >/dev/null &&
    make -j8 >/dev/null 2>&1 && make install >/dev/null )
  ( cd "$work/ffmpeg-$FF" &&
    ./configure --arch=$2 --target-os=darwin --enable-cross-compile --cc=clang --extra-cflags="$flags -I$work/lame/include" --extra-ldflags="$flags -L$work/lame/lib" \
      --disable-autodetect --enable-zlib --enable-libmp3lame --disable-x86asm --disable-doc --disable-debug --disable-network --disable-ffplay --disable-avdevice \
      --disable-encoders --enable-encoder=aac,mjpeg,libmp3lame,srt,subrip >/dev/null &&
    make -j8 >/dev/null 2>&1 && cp ffmpeg ffprobe "$out/bin/" )
  strip "$out/bin/ffmpeg" "$out/bin/ffprobe" 2>/dev/null
}

ffmpeg_win() { # ready LGPL build by BtbN, linked from ffmpeg.org
  local file=ffmpeg-n$FF-latest-win64-lgpl-shared-$FF.zip base=https://github.com/BtbN/FFmpeg-Builds/releases/download/latest
  curl -fsSL -o "$DL/$file" "$base/$file"
  curl -fsSL "$base/checksums.sha256" | grep " \*\{0,1\}$file\$" | sed "s# .*#  $DL/$file#" | check
  rm -rf vendor/build/win "vendor/$1/bin" && mkdir -p vendor/build/win "vendor/$1/bin"
  # Git Bash on Windows has no unzip, but the tar of Windows itself opens zip files
  if command -v unzip >/dev/null; then unzip -q "$DL/$file" -d vendor/build/win; else "$SYSTEMROOT/System32/tar.exe" -xf "$DL/$file" -C vendor/build/win; fi
  cp vendor/build/win/*/bin/* "vendor/$1/bin/" && rm -f "vendor/$1/bin/ffplay.exe"
}

for target in "$@"; do
  case $target in
    mac-arm64) python_for $target aarch64-apple-darwin; ffmpeg_mac $target arm64 ;;
    mac-x64) python_for $target x86_64-apple-darwin; ffmpeg_mac $target x86_64 ;;
    win-x64) python_for $target x86_64-pc-windows-msvc; ffmpeg_win $target ;;
    *) echo "Unknown target $target" >&2; exit 1 ;;
  esac
  du -sh vendor/$target/*
done
