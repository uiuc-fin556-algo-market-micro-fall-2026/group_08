#!/bin/bash
# build.sh - compile the three parsers. Needs g++ (or clang) and, to read .zst files directly, libzstd.
cd "$(dirname "$0")" || exit 1
FLAGS="-O3 -std=c++17 -pthread"
if [ "$(uname)" = "Darwin" ]; then FLAGS="$FLAGS -I/opt/homebrew/include -L/opt/homebrew/lib"; else FLAGS="$FLAGS -march=native"; fi
rm -f NO_ZSTD
for p in itch_tape mdp3_tape iex_tape; do
  if   g++ $FLAGS -o $p $p.cpp -lzstd          2>/dev/null; then echo "$p: built (reads .pcap.zst itself)"
  elif g++ $FLAGS -o $p $p.cpp -l:libzstd.so.1 2>/dev/null; then echo "$p: built (reads .pcap.zst itself)"
  else g++ $FLAGS -DNO_ZSTD -o $p $p.cpp || exit 1; touch NO_ZSTD; echo "$p: built without libzstd (make_tape.py will pipe through the zstd command)"
  fi
done
