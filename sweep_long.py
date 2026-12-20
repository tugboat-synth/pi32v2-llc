#!/usr/bin/env python3
"""pi32v2: the halfwords after the first, swept by single bits.

For every first halfword that starts a 4- or 6-byte instruction in FIRST.tsv,
and every one not decoded there, the second halfword (and for 6-byte ones the
third) is set to 0, to each single bit and to 0xffff, and decoded again.

    python3 toolchain/pi32v2/sweep_long.py build/pi32v2/first.tsv build/pi32v2/long.tsv

LONG.tsv: first, second, third (hex), length, text.
"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from sweep import decode

TAILS = [0] + [1 << k for k in range(16)] + [0xffff]


def main():
    src, dst = sys.argv[1], sys.argv[2]
    firsts = []
    for line in open(src):
        w, n, _ = line.rstrip("\n").split("\t")
        if n in ("0", "4", "6"):
            firsts.append((int(w, 16), int(n)))
    cases = []
    for w, n in firsts:
        for t in TAILS:
            cases.append((w, t, 0))
        if n == 6:
            for t in TAILS[1:]:
                cases.append((w, 0, t))
    res = decode([[a, b, c, 0] for a, b, c in cases])
    found = {}
    with open(dst, "w") as f:
        for (a, b, c), (n, t) in zip(cases, res):
            f.write(f"{a:04x}\t{b:04x}\t{c:04x}\t{n}\t{t}\n")
            if n:
                found[a] = max(found.get(a, 0), n)
    was_unknown = {w for w, n in firsts if n == 0}
    newly = [w for w in was_unknown if w in found]
    print(f"long: {len(cases)} cases from {len(firsts)} first halfwords; "
          f"{len(newly)} of {len(was_unknown)} undecoded ones decode with some tail -> {dst}")


if __name__ == "__main__":
    main()
