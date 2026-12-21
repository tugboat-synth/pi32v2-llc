#!/usr/bin/env python3
"""pi32v2: our code generator against JieLi's, function by function.

For each C file, JieLi's clang makes an object (-Os) and LLVM 4 bitcode (-Os, the
same optimized IR its own code generator gets); our llc turns the bitcode into an
object. Prints each function's size in bytes from both, and the totals. "same"
means the same bytes.

    python3 toolchain/pi32v2/llvm/cmp_cc.py [file.c ...]     # default: toolchain/pi32v2/cc/*.c
"""
import glob, os, struct, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = "build/pi32v2/cmp"
LLC = os.path.expanduser("~/src/llvm-build-pi32v2/bin/llc")
TC = os.environ.get("JIELI_TOOLCHAIN", os.path.expanduser("~/.jieli/toolchain"))
sys.path.insert(0, HERE)
from cmp_obj import Elf


def functions(path):
    """name -> bytes of each function (STT_FUNC symbols with their sizes)."""
    e = Elf(path)
    out = {}
    for i, s in enumerate(e.sh):
        if s[1] != 2:
            continue
        strt = e.sh[s[6]]
        for k in range(s[5] // 16):
            name, value, size, info, other, shndx = struct.unpack_from("<IIIBBH", e.d, s[4] + 16 * k)
            if info & 0xF == 2 and 0 < shndx < len(e.sh):
                sec = e.sh[shndx]
                out[e.str(strt, name)] = e.d[sec[4] + value:sec[4] + value + size]
    return out


def main():
    files = sys.argv[1:] or sorted(glob.glob(os.path.join(SRC, "toolchain/pi32v2/cc/*.c")))
    os.makedirs(os.path.join(SRC, OUT), exist_ok=True)
    cc = "/opt/jieli/pi32v2/bin/clang -target pi32v2 -Os -ffunction-sections -fno-builtin"
    steps, names = [], []
    for f in files:
        rel = os.path.relpath(os.path.abspath(f), SRC)
        n = os.path.basename(f)[:-2]
        names.append(n)
        steps.append(f"{cc} -c {rel} -o {OUT}/{n}.jl.o && {cc} -c -emit-llvm {rel} -o {OUT}/{n}.bc")
    r = subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64", "-v", f"{SRC}:/work",
                        "-v", f"{TC}:/opt/jieli:ro", "-w", "/work", "debian:bookworm-slim", "sh", "-c",
                        " && ".join(steps)], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"cmp_cc: JieLi's clang failed:\n{r.stderr[-3000:]}")
    tot_jl = tot_our = same = count = failed = 0
    for n in names:
        r = subprocess.run([LLC, "-O2", "-function-sections", "-filetype=obj", f"{OUT}/{n}.bc",
                            "-o", f"{OUT}/{n}.our.o"], cwd=SRC, capture_output=True, text=True)
        if r.returncode:
            print(f"{n}: our llc failed: {r.stderr.strip().splitlines()[0] if r.stderr else ''}")
            failed += 1
            continue
        jl = functions(os.path.join(SRC, OUT, f"{n}.jl.o"))
        our = functions(os.path.join(SRC, OUT, f"{n}.our.o"))
        print(f"{n}.c")
        for fn in sorted(jl, key=lambda k: list(jl).index(k)):
            a, b = jl[fn], our.get(fn)
            if b is None:
                print(f"   {fn:24} {len(a):5}      -")
                continue
            count += 1
            tot_jl += len(a)
            tot_our += len(b)
            same += a == b
            mark = "same" if a == b else f"{len(b) - len(a):+d}"
            print(f"   {fn:24} {len(a):5} {len(b):5}  {mark}")
    print(f"cmp_cc: {count} functions, JieLi {tot_jl} bytes, ours {tot_our} "
          f"({(tot_our - tot_jl) * 100 / max(tot_jl, 1):+.1f}%), {same} the same byte for byte")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
