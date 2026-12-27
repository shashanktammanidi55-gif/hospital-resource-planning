#!/bin/bash
# Gets Python into the runtime folder if needed, then runs launch.py. Set NO_PAUSE=1 to skip the final pause.
MODE="${1:-start}"
SITE="${PYTHON_SITE:-https://github.com/astral-sh/python-build-standalone/releases/download/20261215}"
unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONUTF8=1

fail() {
  echo
  if [ -n "$1" ]; then echo "PROBLEM"; echo "$1"; fi
  if [ -z "$NO_PAUSE" ]; then read -r -p "Press Return to close. " _; fi
  exit 1
}

cd "$(dirname "$0")/.." || fail "This folder cannot be used. Copy the whole project folder to your Desktop and try again."
[ -f launcher/launch.py ] || fail "Some files are missing. Unzip the whole zip file and try again."

run() {
  "$1" launcher/launch.py "$MODE" || fail ""
  exit 0
}

PY=.venv/bin/python
if [ -x "$PY" ] && "$PY" launcher/launch.py check >/dev/null 2>&1; then run "$PY"; fi
PY=runtime/python/bin/python3
if [ -x "$PY" ] && "$PY" -c "import ssl, sqlite3, pip" >/dev/null 2>&1; then run "$PY"; fi

if [ "$(uname -s)" = "Darwin" ]; then
  [ "$(sw_vers -productVersion | cut -d. -f1)" -ge 12 ] || fail "This needs macOS 12 or later."
fi
# An Apple chip can report x86_64 when Terminal runs under Rosetta, so ask the hardware.
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = "1" ]; then
  CPU=aarch64; HASH=31560ea435133f1f81691492e56a84471e618ce242a835eb87e24c79c57c993c
else
  CPU=x86_64; HASH=9e108fdb39f20ebcd1e618c3ece8d34e9b98731429e5f81729c867e94604b191
fi
NAME="cpython-3.14.11%2B20261215-$CPU-apple-darwin-install_only_stripped.tar.gz"
PART=runtime/python.part
good() { [ -f "$PART" ] && [ "$(shasum -a 256 "$PART" | cut -d' ' -f1)" = "$HASH" ]; }

mkdir -p runtime 2>/dev/null || fail "Files cannot be saved in this folder. Copy the whole project folder to your Desktop and try again."
echo "First use: getting things ready. You need the internet for this step only."
if ! good; then
  echo "Downloading Python, 23 MB ..."
  curl --location --fail --silent --show-error --retry 3 --connect-timeout 20 --output "$PART" "$SITE/$NAME" \
    || fail "Python could not be downloaded. Check the internet connection and try again."
  good || { rm -f "$PART"; fail "The download was damaged and has been removed. Try again."; }
fi
echo "Unpacking Python ..."
rm -rf runtime/python.new runtime/python
mkdir runtime/python.new && tar -xf "$PART" -C runtime/python.new && mv runtime/python.new/python runtime/python \
  || fail "Python could not be unpacked. Check that there is 1.5 GB of free space and try again."
rm -rf runtime/python.new "$PART"
run "$PY"
