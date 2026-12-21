#!/usr/bin/env python3
"""pi32v2: give the prefixes infer.py could not place a representative of their own.

Each prefix in UNCOVERED.txt is decoded on 64 random tails. Its signature is the
shape at each tail plus how every operand moves from the first tail: register
variants of one another (a register number in the prefix) share it. One prefix
per signature is swept in full (as sweep_full.py does) and the others become its
members in FULL/members.tsv. Run infer.py again afterwards.

    python3 toolchain/pi32v2/sweep_more.py build/pi32v2/uncovered.txt build/pi32v2/full
"""
import os, random, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(__file__))
from sweep import decode
from sweep_full import sweep_prefixes
from infer import parse


def main():
    unc_path, outdir = sys.argv[1:3]
    unc = [int(x, 16) for x in open(unc_path).read().split()]
    if not unc:
        print("more: nothing to do")
        return
    rnd = random.Random(0x5eed)
    tails = [(0, 0)] + [(rnd.getrandbits(16), rnd.getrandbits(16)) for _ in range(63)]
    res = decode([[p, b, c] for p in unc for b, c in tails])
    groups = defaultdict(list)
    for i, p in enumerate(unc):
        rows = res[i * len(tails):(i + 1) * len(tails)]
        parsed = [parse(t) if n else ("?", []) for n, t in rows]
        n0, (s0, ops0) = rows[0][0], parsed[0]
        sig = []
        for (n, _), (s, ops) in zip(rows, parsed):
            moves = tuple(o[1] - q[1] for o, q in zip(ops, ops0)) if s == s0 else ()
            sig.append((n, s, moves))
        groups[tuple(sig)].append(p)
    reps = {min(ps): ps for ps in groups.values()}
    print(f"more: {len(unc)} prefixes, {len(reps)} new representatives", flush=True)
    sweep_prefixes(sorted(reps), outdir)
    mpath = os.path.join(outdir, "members.tsv")
    rows = {}
    for line in open(mpath):
        p, r, n = line.rstrip("\n").split("\t")
        rows[p] = (r, n)
    for r, ps in reps.items():
        for p in ps:
            rows[f"{p:04x}"] = (f"{r:04x}", "new")
    with open(mpath, "w") as f:
        for p in sorted(rows):
            f.write(f"{p}\t{rows[p][0]}\t{rows[p][1]}\n")
    print("more: done", flush=True)


if __name__ == "__main__":
    main()
