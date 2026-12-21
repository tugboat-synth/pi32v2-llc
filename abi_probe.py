#!/usr/bin/env python3
"""pi32v2: compile the C probes in cc/ with JieLi's clang, to learn its calling convention and frames.

Each probe goes through at -O0 and -Os, to assembly (.s), LLVM IR (.ll) and bitcode (.bc), into
build/pi32v2/cc/. LLVM still reads LLVM 4 bitcode, so the .bc files feed our own llc too.
The IR shows what the front end decides (sret, byval, signext, how structs are split); the assembly
shows the registers and the stack. Needs Docker.

    python3 toolchain/pi32v2/abi_probe.py [probe.c ...]
"""
import glob, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = "build/pi32v2/cc"
TC = os.environ.get("JIELI_TOOLCHAIN", os.path.expanduser("~/.jieli/toolchain"))
OPTS = ["-O0", "-Os"]


def main():
    files = sys.argv[1:] or sorted(glob.glob(os.path.join(HERE, "cc", "*.c")))
    os.makedirs(os.path.join(SRC, OUT), exist_ok=True)
    cc = "/opt/jieli/pi32v2/bin/clang -target pi32v2 -ffunction-sections -fno-builtin"
    steps = []
    for f in files:
        rel = os.path.relpath(os.path.abspath(f), SRC)
        name = os.path.basename(f)[:-2]
        for o in OPTS:
            base = f"{OUT}/{name}{o}"
            for ext, flag in ((".s", "-S"), (".ll", "-S -emit-llvm"), (".bc", "-c -emit-llvm")):
                steps.append(f"{cc} {o} {flag} {rel} -o {base}{ext} 2>{base}{ext}.err || echo FAILED {base}{ext}")
    r = subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64", "-v", f"{SRC}:/work",
                        "-v", f"{TC}:/opt/jieli:ro", "-w", "/work", "debian:bookworm-slim", "sh", "-c",
                        "; ".join(steps)], capture_output=True, text=True)
    failed = [l.split()[1] for l in r.stdout.splitlines() if l.startswith("FAILED")]
    for f in failed:
        print(f"   failed: {f} (see {f}.err)")
    if r.returncode:
        sys.exit(f"abi_probe: docker failed ({r.returncode}): {r.stderr[-2000:]}")
    print(f"abi_probe: {len(files)} probes, {len(steps) - len(failed)} of {len(steps)} outputs in {OUT}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
