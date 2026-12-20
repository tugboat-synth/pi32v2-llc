#!/usr/bin/env python3
"""pi32v2: is the undecoded first-halfword space really empty?

Every first halfword that decoded with neither a zero tail nor single-bit tails
is tried again with N random second and third halfwords (seeded, repeatable).
Anything that decodes is reported: such a word starts an instruction that needs
particular bits after it.

    python3 toolchain/pi32v2/probe_unknown.py build/pi32v2/first.tsv build/pi32v2/long.tsv build/pi32v2/unknown.tsv [N]
"""
import os, random, sys
sys.path.insert(0, os.path.dirname(__file__))
from sweep import decode


def main():
    first, long_, dst = sys.argv[1:4]
    n = int(sys.argv[4]) if len(sys.argv) > 4 else 256
    found = set()
    for line in open(long_):
        a, b, c, ln, t = line.rstrip("\n").split("\t")
        if ln != "0":
            found.add(int(a, 16))
    words = []
    for line in open(first):
        w, ln, _ = line.rstrip("\n").split("\t")
        if ln == "0" and int(w, 16) not in found:
            words.append(int(w, 16))
    rnd = random.Random(0x9132)
    cases = [(w, rnd.getrandbits(16), rnd.getrandbits(16)) for w in words for _ in range(n)]
    res = decode([[a, b, c, 0] for a, b, c in cases])
    hits = [(c, r) for c, r in zip(cases, res) if r[0]]
    with open(dst, "w") as f:
        for (a, b, c), (ln, t) in hits:
            f.write(f"{a:04x}\t{b:04x}\t{c:04x}\t{ln}\t{t}\n")
    print(f"unknown: {len(words)} first halfwords x {n} random tails = {len(cases)} cases; "
          f"{len(hits)} decode, from {len({c[0] for c, _ in hits})} first halfwords -> {dst}")


if __name__ == "__main__":
    main()
