#!/usr/bin/env python3
"""pi32v2: does our assembler build Tugboat's firmware byte for byte as JieLi's does?

JieLi's compiler turns felucca.c into assembly (-S) and preprocesses the .S files;
both assemblers assemble the results; cmp_obj.py compares each pair of objects;
JieLi's linker links each set with firmware/app.ld; the loaded sections (as
build.py takes them: text, data, ram_text, c1_text) must be the same bytes.
Run after ./build.sh (it needs build/gen).

    python3 toolchain/pi32v2/llvm/check_fw.py
"""
import os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = "build/pi32v2/fw"
LLVM_MC = os.path.expanduser("~/src/llvm-build-pi32v2/bin/llvm-mc")
TC = os.environ.get("JIELI_TOOLCHAIN", os.path.expanduser("~/.jieli/toolchain"))
CFLAGS = "-Os -ffunction-sections -fno-builtin -Wall -Wno-unused-function -Ifirmware/hal -Ifirmware/src -Ibuild/gen"
ASM = ["firmware/crt0.S", "firmware/hal/fm1_vec.S", "firmware/hal/fm1_isr.S", "firmware/hal/fm1_cpu1.S"]
SECTIONS = ["text", "data", "ram_text", "c1_text"]


def jieli(script):
    r = subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64", "-v", f"{SRC}:/work",
                        "-v", f"{TC}:/opt/jieli:ro", "-w", "/work", "debian:bookworm-slim", "sh", "-c", script],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"check_fw: JieLi's tools failed:\n{r.stderr[-3000:]}")


def main():
    os.makedirs(os.path.join(SRC, OUT), exist_ok=True)
    cc = "/opt/jieli/pi32v2/bin/clang -target pi32v2"
    names = [os.path.basename(a)[:-2] for a in ASM] + ["felucca"]
    steps = [f"{cc} {CFLAGS} -DFELUCCA_ID='\"FM-1\"' -S firmware/src/felucca.c -o {OUT}/felucca.s"]
    steps += [f"{cc} -E -P -Ifirmware/hal -Ifirmware/src {a} -o {OUT}/{n}.s" for a, n in zip(ASM, names)]
    steps += [f"{cc} -c {OUT}/{n}.s -o {OUT}/{n}.jl.o" for n in names]
    jieli(" && ".join(steps))
    bad = 0
    for n in names:
        r = subprocess.run([LLVM_MC, "-triple=pi32v2", "-filetype=obj", f"{OUT}/{n}.s", "-o", f"{OUT}/{n}.our.o"],
                           cwd=SRC, capture_output=True, text=True)
        if r.returncode:
            print(f"   {n}: llvm-mc failed\n{r.stderr[:2000]}")
            bad += 1
            continue
        r = subprocess.run([sys.executable, os.path.join(HERE, "cmp_obj.py"), f"{OUT}/{n}.our.o", f"{OUT}/{n}.jl.o"],
                           cwd=SRC, capture_output=True, text=True)
        print(f"   {n}.o: {r.stdout.strip().splitlines()[-1]}")
        bad += r.returncode != 0
    objs = lambda v: " ".join(f"{OUT}/{n}.{v}.o" for n in names)
    jieli(" && ".join(
        [f"/opt/jieli/pi32v2/bin/ld -T firmware/app.ld {objs(v)} -o {OUT}/felucca.{v}.elf" for v in ("jl", "our")] +
        [f"/opt/jieli/common/bin/objcopy -O binary -j .{s} {OUT}/felucca.{v}.elf {OUT}/{s}.{v}.bin"
         for v in ("jl", "our") for s in SECTIONS]))
    for s in SECTIONS:
        a = open(os.path.join(SRC, OUT, f"{s}.our.bin"), "rb").read()
        b = open(os.path.join(SRC, OUT, f"{s}.jl.bin"), "rb").read()
        print(f"   {s}.bin: {len(a)} bytes, {'identical' if a == b else 'DIFFERENT'}")
        bad += a != b
    print("check_fw: the firmware is the same byte for byte" if not bad else f"check_fw: {bad} differences")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
