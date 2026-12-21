#!/usr/bin/env python3
"""pi32v2: does our llvm-mc assemble each line as JieLi's assembler does?

Each line of FILE goes under its own label, in one source for each assembler;
the bytes under each label are compared. Lines with branches to labels, and
the first of a pair ("...  #", issued with the next line), need their context: they
are left out (whole files: cmp_obj.py).

    python3 toolchain/pi32v2/llvm/asm_lines.py FILE
"""
import os, subprocess, sys, tempfile
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
from cmp_obj import Elf  # noqa: E402
from sweep import assemble  # noqa: E402

LLVM_MC = os.path.expanduser("~/src/llvm-build-pi32v2/bin/llvm-mc")


def ours(lines):
    """[bytes or None] per line, from our llvm-mc."""
    out = [None] * len(lines)
    with tempfile.TemporaryDirectory() as d:
        src = [".text"]
        for i, t in enumerate(lines):
            src += [f"t{i:08x}:", t]
        src += ["tffffffff:", "nop"]
        open(os.path.join(d, "a.s"), "w").write("\n".join(src) + "\n")
        r = subprocess.run([LLVM_MC, "-triple=pi32v2", "-filetype=obj", "a.s", "-o", "a.o"],
                           cwd=d, capture_output=True, text=True)
        bad = set()
        for line in r.stderr.splitlines():
            if ": error:" in line:
                n = int(line.split(":")[1])
                if n >= 3 and n % 2 == 1:
                    bad.add((n - 3) // 2)
        if bad:                                   # assemble the rest again
            good = [i for i in range(len(lines)) if i not in bad]
            sub = ours([lines[i] for i in good]) if good else []
            for i, b in zip(good, sub):
                out[i] = b
            return out
        e = Elf(os.path.join(d, "a.o"))
        text = e.sections()[".text"]
        labs = sorted((v, int(n[1:], 16)) for n, v, info, sh in e.syms if n.startswith("t") and len(n) == 9)
        for (a, i), (b, _) in zip(labs, labs[1:]):
            if i < len(lines):
                out[i] = text[a:b]
    return out


def main():
    # .L symbols must be defined in the file; elsewhere-defined ordinary symbols need not
    # a line ending in '#' pairs with the next one (dual issue): those need their partner
    lines = [l.rstrip("\n").replace(".L", "XL") for l in open(sys.argv[1])
             if l.strip() and not l.rstrip().endswith("#")]
    mine = ours(lines)
    theirs = assemble(lines)
    same = diff = 0
    kinds = Counter()
    shown = 0
    for t, a, b in zip(lines, mine, theirs):
        if a == b:
            same += 1
            continue
        diff += 1
        kinds["ours rejects" if a is None else "JieLi rejects" if b is None else
              f"{len(a)} vs {len(b)} bytes"] += 1
        if shown < 40:
            shown += 1
            print(f"   {t!r}: ours {a.hex() if a else None}  JieLi {b.hex() if b else None}")
    print(f"asm_lines: {same} / {len(lines)} lines the same; differences: {dict(kinds)}")
    sys.exit(1 if diff else 0)


if __name__ == "__main__":
    main()
