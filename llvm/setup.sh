#!/bin/sh
# Build LLVM with the pi32v2 target (llvm-mc, llvm-objdump, llc).
#   toolchain/pi32v2/llvm/setup.sh [LLVM_SRC] [BUILD_DIR]
# LLVM_SRC: a checkout of llvm-project (tested: llvmorg-23.1.8), default ~/src/llvm-project.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=${1:-$HOME/src/llvm-project}
OUT=${2:-$HOME/src/llvm-build-pi32v2}
python3 "$HERE/gen_td.py" "$HERE/../isa.tsv" "$HERE/PI32V2"
python3 "$HERE/patch_triple.py" "$SRC"
ln -sfn "$HERE/PI32V2" "$SRC/llvm/lib/Target/PI32V2"
if [ ! -f "$OUT/build.ninja" ]; then
  cmake -S "$SRC/llvm" -B "$OUT" -G Ninja -DCMAKE_BUILD_TYPE=Release -DLLVM_ENABLE_ASSERTIONS=ON \
    -DLLVM_TARGETS_TO_BUILD="" -DLLVM_EXPERIMENTAL_TARGETS_TO_BUILD=PI32V2 \
    -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF
fi
ninja -C "$OUT" llvm-mc llvm-objdump llc
echo "setup: $OUT/bin/llvm-mc, $OUT/bin/llvm-objdump, $OUT/bin/llc"
