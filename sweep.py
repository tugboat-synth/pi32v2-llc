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


def assemble(lines, mattr=None):
    """Assemble each line with JieLi's assembler -> [bytes or None (rejected)], in order.
    Each line goes under its own label. Lines the assembler rejects are dropped and the
    rest assembled again; an error that names no line splits the batch in two."""
    mattr = MATTR if mattr is None else mattr
    out = [None] * len(lines)
    parts = [list(range(k, min(k + CHUNK, len(lines)))) for k in range(0, len(lines), CHUNK)]
    with tempfile.TemporaryDirectory() as d:
        while parts:
            names = []
            for k, part in enumerate(parts):
                src = [".text"]
                at = {}                                # source line number -> index in part
                for j, i in enumerate(part):
                    src.append(f"t{i:08x}:")
                    for x in lines[i].split("\n"):   # an entry may span lines (a pair "a  #\nb")
                        src.append(x)
                        at[len(src)] = j
                src.append(f"t{0xffffffff:08x}:")
                src.append("nop")
                n = f"a{k}"
                open(os.path.join(d, n + ".s"), "w").write("\n".join(src) + "\n")
                names.append((n, part, at))
            # the assembler takes features as -m options (-Xclang -target-feature is ignored for .s)
            feats = "".join(f"-m{x[1:]} " for x in mattr.split(",") if x.startswith("+") and x != "+full-rep")
            dopts = f"-mattr={mattr} " if mattr else ""
            script = " ; ".join(
                f"rm -f {n}.o ; timeout 60 /opt/jieli/common/bin/clang -target pi32v2 {feats}-c {n}.s -o {n}.o 2> {n}.err "
                f"|| echo 'error: failed or hung (an unclosed block hangs it)' >> {n}.err ; "
                f"/opt/jieli/common/bin/objdump -d -print-imm-hex {dopts}{n}.o > {n}.txt 2>/dev/null" for n, _, _ in names)
            subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64", "-v", f"{d}:/w",
                            "-v", f"{TC}:/opt/jieli:ro", "-w", "/w", "debian:bookworm-slim", "sh", "-c", script],
                           capture_output=True, text=True)
            nxt = []
            for n, part, at in names:
                bad, unplaced = set(), False
                for line in open(os.path.join(d, n + ".err")):
                    m = re.match(rf"{n}\.s:(\d+):\d+: error", line)
                    if m:
                        ln = int(m[1])
                        if ln in at:
                            bad.add(at[ln])
                        else:
                            unplaced = True
                    elif "error" in line:
                        unplaced = True
                if bad:
                    nxt.append([i for j, i in enumerate(part) if j not in bad])
                    continue
                if unplaced:
                    if len(part) > 1:
                        nxt += [part[:len(part) // 2], part[len(part) // 2:]]
                    continue
                cur, buf = None, {}
                for line in open(os.path.join(d, n + ".txt")):
                    m = SYM.match(line.rstrip("\n"))
                    if m:
                        cur = int(m[1][1:], 16)
                        buf[cur] = b""
                        continue
                    m = LINE.match(line.rstrip("\n"))
                    if m and cur is not None:
                        buf[cur] += bytes(int(x, 16) for x in m[2].split())
                for i in part:
                    out[i] = buf.get(i)
            parts = [p for p in nxt if p]
    return out
