#!/bin/bash
# R240: build upstream xdelta3 (VCDIFF) from the pinned source tag.
#
# The GitHub release asset for v3.1.0 is not published (the documented
# xdelta3-3.1.0.tgz URL returns 404), and the tag tarball carries configure.ac
# without a generated configure. No autotools are installed in this environment, so
# the supported single-file build of xdelta3.c is used, with the size macros that
# ./configure would otherwise define. Nothing in the VCDIFF codec itself is patched.
set -euo pipefail
VER=v3.1.0
SRC=/tmp/xd2
OUT=/tmp/xdelta/bin
mkdir -p "$SRC" "$OUT"
curl -fsSL -o /tmp/xd2.tgz "https://github.com/jmacd/xdelta/archive/refs/tags/${VER}.tar.gz"
tar xzf /tmp/xd2.tgz -C "$SRC" --strip-components=1
cd "$SRC/xdelta3"
gcc -O2 -DXD3_MAIN -DXD3_USE_LARGEFILE64=1 \
    -DSIZEOF_SIZE_T=8 -DSIZEOF_USIZE_T=8 -DSIZEOF_XOFF_T=8 \
    -DSIZEOF_UNSIGNED_LONG_LONG=8 -DSIZEOF_UNSIGNED_LONG=8 -DSIZEOF_LONG_LONG=8 \
    -DEXTERNAL_COMPRESSION=0 -DXD3_DEBUG=0 -fno-builtin \
    -o "$OUT/xdelta3" xdelta3.c -lm
"$OUT/xdelta3" -V
sha256sum "$OUT/xdelta3" "$SRC/xdelta3/xdelta3.c"
