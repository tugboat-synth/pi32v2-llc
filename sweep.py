#!/usr/bin/env python3
"""pi32v2 instruction sweep: JieLi's own disassembler as the oracle.

Every 16-bit first halfword goes into an object file under its own label (so
decoding starts afresh at each), followed by a fixed tail; JieLi's objdump
decodes it and we keep the length and the text. Black-box: nothing is read out
of JieLi's binaries, only what their tools print.

    python3 toolchain/pi32v2/sweep.py OUT.tsv [TAIL_HEX]

OUT.tsv: first halfword (hex), length in bytes (0 = unknown), text.
PI32V2_MATTR / PI32V2_MCPU: features and CPU for the disassembler.
Needs Docker and the JieLi toolchain (JIELI_TOOLCHAIN, default ~/.jieli/toolchain).
"""
import os, re, subprocess, sys, tempfile

TC = os.environ.get("JIELI_TOOLCHAIN", os.path.expanduser("~/.jieli/toolchain"))
CHUNK = 8192
MATTR = os.environ.get("PI32V2_MATTR", "")         # e.g. +fprev2,+cordic,+instrev2,+full-rep
MCPU = os.environ.get("PI32V2_MCPU", "")
LINE = re.compile(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)\s*(.*)$")
SYM = re.compile(r"^(t[0-9a-f]{8}):$")


def run(workdir, script):
    return subprocess.run(
        ["docker", "run", "--rm", "--platform", "linux/amd64", "-v", f"{workdir}:/w",
         "-v", f"{TC}:/opt/jieli:ro", "-w", "/w", "debian:bookworm-slim", "sh", "-c", script],
        capture_output=True, text=True, check=True).stdout


def decode(cases):
    """cases: halfword sequences, each decoded on its own. -> [(len, text)] (len 0: not decoded)"""
    out = [(0, "?")] * len(cases)
    with tempfile.TemporaryDirectory() as d:
        names = []
        for i in range(0, len(cases), CHUNK):
            src = [".text"]
            for j, hw in enumerate(cases[i:i + CHUNK], i):
                src.append(f"t{j:08x}:")
                src.append(".short " + ", ".join(f"0x{h:04x}" for h in hw))
            n = f"c{i // CHUNK}"
            open(os.path.join(d, n + ".s"), "w").write("\n".join(src) + "\n")
            names.append(n)
        opts = (f"-mattr={MATTR} " if MATTR else "") + (f"-mcpu={MCPU}" if MCPU else "")
        script = " && ".join(
            f"/opt/jieli/common/bin/clang -target pi32v2 -c {n}.s -o {n}.o && "
            f"/opt/jieli/common/bin/objdump -d -print-imm-hex {opts} {n}.o > {n}.txt" for n in names)
        run(d, script)
        for n in names:
            cur = None
            for line in open(os.path.join(d, n + ".txt")):
                line = line.rstrip("\n")
                m = SYM.match(line)
                if m:
                    cur = int(m[1][1:], 16)
                    continue
                m = LINE.match(line)
                if m and cur is not None:
                    text = re.sub(r"\s*<t[0-9a-f]+[^>]*>", "", m[3]).strip()   # branch targets name our labels
                    out[cur] = (0, "?") if "<unknown" in text else (len(m[2].split()), text)
                    cur = None                      # only the first instruction after each label
    return out


def sweep(words, tail):
    res = decode([[w] + tail for w in words])
    return dict(zip(words, res))


def main():
    dst = sys.argv[1]
    tail = [int(x, 16) for x in sys.argv[2].split(",")] if len(sys.argv) > 2 else [0, 0, 0]
    res = sweep(list(range(0x10000)), tail)
    with open(dst, "w") as f:
        for w in range(0x10000):
            n, t = res.get(w, (0, "?"))
            f.write(f"{w:04x}\t{n}\t{t}\n")
    lens = {}
    for n, _ in res.values():
        lens[n] = lens.get(n, 0) + 1
    print("sweep:", ", ".join(f"{k} B: {v}" for k, v in sorted(lens.items())), "->", dst)


if __name__ == "__main__":
    main()
