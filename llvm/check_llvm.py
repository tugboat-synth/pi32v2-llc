#!/usr/bin/env python3
"""pi32v2: does our LLVM disassembler print what JieLi's does?

Words go into a small ELF object, each under its own label (so decoding starts
afresh at each, as in sweep.py); our llvm-objdump decodes it; the text is
compared with model.py (which agrees with JieLi's disassembler on every swept
word). No Docker needed.

    python3 toolchain/pi32v2/llvm/check_llvm.py [--objdump PATH] [--random N] [--all]
    python3 toolchain/pi32v2/llvm/check_llvm.py --encode [N]

Always: every first halfword (zero tail). --all: also every second halfword of
every 4- and 6-byte first halfword (5,243 x 65,536 = 343 million words, ~15 min).

--encode checks the encoder instead: llvm-mc decodes each instruction word and
encodes it again; the new bytes must be the same instruction (the same text by
model.py; bits the instruction ignores may differ). Words: every instruction
first halfword, and N random long instructions (default 1 million).
"""
import os, random, re, struct, subprocess, sys, tempfile
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from model import Model  # noqa: E402

OBJDUMP = os.path.expanduser("~/src/llvm-build-pi32v2/bin/llvm-objdump")
LINE = re.compile(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)\s*(.*)$")
SYM = re.compile(r"^[0-9a-f]+ <(t[0-9a-f]{8})>:$")


def elf(words):
    """ELF32 little-endian relocatable: .text holds each word (6 bytes) under label tNNNNNNNN."""
    text = b"".join(struct.pack("<Q", w)[:6] for w in words)
    strtab = b"\0" + b"".join(f"t{i:08x}\0".encode() for i in range(len(words)))
    syms = [b"\0" * 16]
    for i in range(len(words)):
        syms.append(struct.pack("<IIIBBH", 1 + 10 * i, 6 * i, 0, 0x02, 0, 1))   # local func in section 1
    symtab = b"".join(syms)
    shstr = b"\0.text\0.symtab\0.strtab\0.shstrtab\0"
    off = 52
    parts, offs = [text, symtab, strtab, shstr], []
    for p in parts:
        offs.append(off)
        off += len(p)
        off += -off % 4
    shoff = off
    def sh(name, typ, flags, o, size, link=0, info=0, align=1, ent=0):
        return struct.pack("<IIIIIIIIII", name, typ, flags, 0, o, size, link, info, align, ent)
    shdrs = [b"\0" * 40,
             sh(1, 1, 6, offs[0], len(text), align=2),                          # .text PROGBITS AX
             sh(7, 2, 0, offs[1], len(symtab), link=3, info=len(syms), align=4, ent=16),
             sh(15, 3, 0, offs[2], len(strtab)),
             sh(23, 3, 0, offs[3], len(shstr))]
    hdr = b"\x7fELF" + bytes([1, 1, 1, 0]) + b"\0" * 8 + struct.pack(
        "<HHIIIIIHHHHHH", 1, 0, 1, 0, 0, shoff, 0, 52, 0, 0, 40, len(shdrs), 4)
    out = bytearray(hdr)
    for p, o in zip(parts, offs):
        out += b"\0" * (o - len(out)) + p
    out += b"\0" * (shoff - len(out)) + b"".join(shdrs)
    return bytes(out)


def llvm_decode(words, objdump=OBJDUMP):
    out = [(0, "?")] * len(words)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "w.o")
        open(path, "wb").write(elf(words))
        res = subprocess.run([objdump, "-d", "--triple=pi32v2", path],
                             capture_output=True, text=True)
        if res.returncode:
            raise SystemExit(res.stderr)
        cur = None
        for line in res.stdout.splitlines():
            m = SYM.match(line)
            if m:
                cur = int(m[1][1:], 16)
                continue
            m = LINE.match(line)
            if m and cur is not None:
                text = m[3].strip()
                out[cur] = (0, "?") if text.startswith("<unknown>") else (len(m[2].split()), text)
                cur = None
    return out


MODEL = None
LLVM_MC = os.path.expanduser("~/src/llvm-build-pi32v2/bin/llvm-mc")
ENC = re.compile(r"[;/]+\s*encoding: \[([^\]]*)\]")


def reencode(words):
    """[(len, word) or None] for WORDS (valid instructions): llvm-mc's decode then encode."""
    data = b"".join(struct.pack("<Q", w)[:n] for n, w in words)
    res = subprocess.run([LLVM_MC, "--disassemble", "--show-encoding", "-triple=pi32v2"],
                         input=" ".join(f"0x{b:02x}" for b in data), capture_output=True, text=True)
    out = []
    for line in res.stdout.splitlines():
        m = ENC.search(line)
        if m:
            bs = bytes(int(x, 16) for x in m[1].split(","))
            out.append((len(bs), int.from_bytes(bs, "little")))
    if len(out) != len(words):
        raise RuntimeError(f"check_llvm: {len(words)} words in, {len(out)} encodings out\n{res.stderr[:2000]}")   # not SystemExit: that hangs the Pool
    return out


def check_encode(words):
    bad = []
    for (n, w), (k, x) in zip(words, reencode(words)):
        exp = MODEL.decode(w)
        got = MODEL.decode(x) if k == n else (k, "?")
        if got != exp and "??" not in exp[1]:   # ??: a condition with no name; the text cannot say which
            bad.append((w, exp, got, x))
    return len(words), bad


def main_encode(args, isa):
    model = Model(isa)
    n = int(args[args.index("--encode") + 1]) if len(args) > args.index("--encode") + 1 else 1000000
    words = []
    for a in range(0x10000):
        k = model.decode(a)[0]
        if k:
            words.append((k, a))
    rnd = random.Random(0xe1c)
    longs = [a for a in range(0x10000) if model.length(a) in (4, 6)]
    while len(words) < 60000 + n:
        w = rnd.choice(longs) | rnd.getrandbits(32) << 16
        k = model.decode(w)[0]
        if k:
            words.append((k, w & ((1 << 8 * k) - 1)))
    chunks = [words[i:i + 20000] for i in range(0, len(words), 20000)]
    total, bad = 0, []
    with Pool(initializer=init, initargs=(isa,)) as pool:
        for k, b in pool.imap_unordered(check_encode, chunks):
            total += k
            bad += b
    for w, exp, got, x in bad[:25]:
        print(f"   {w:012x} {exp[1]!r}  ->  {x:012x} {got[1]!r}")
    print(f"check_llvm --encode: {total - len(bad)} / {total} instructions encode back to themselves")
    sys.exit(1 if bad else 0)


def init(path):
    global MODEL
    MODEL = Model(path)


def check_chunk(words):
    if isinstance(words, tuple):
        words = [words[1] | t << 16 for t in range(0x10000)]
    got = llvm_decode(words)
    bad = []
    for w, g in zip(words, got):
        exp = MODEL.decode(w)
        if g != exp:
            bad.append((w, exp, g))
    return len(words), bad


def main():
    args = sys.argv[1:]
    isa = os.path.join(HERE, "..", "isa.tsv")
    global OBJDUMP
    if "--objdump" in args:
        OBJDUMP = args[args.index("--objdump") + 1]
    if "--encode" in args:
        return main_encode(args, isa)
    model = Model(isa)

    def gen():
        yield list(range(0x10000))
        if "--all" in args:
            for a in range(0x10000):
                if model.length(a) in (4, 6):
                    yield ("prefix", a)
        if "--random" in args:
            rnd = random.Random(0x11f)
            n = int(args[args.index("--random") + 1])
            words = [rnd.getrandbits(48) for _ in range(n)]
            for i in range(0, n, 50000):
                yield words[i:i + 50000]
    total, bad = 0, []
    with Pool(initializer=init, initargs=(isa,)) as pool:
        for n, b in pool.imap_unordered(check_chunk, gen()):
            total += n
            bad += b
    for w, exp, got in bad[:25]:
        print(f"   {w:012x}: model {exp[0]} {exp[1]!r}   llvm {got[0]} {got[1]!r}")
    print(f"check_llvm: {total - len(bad)} / {total} words agree")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
