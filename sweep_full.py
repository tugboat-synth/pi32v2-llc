#!/usr/bin/env python3
"""pi32v2: every second halfword of the 4- and 6-byte instructions.

Prefixes that decode to the same shapes over the bit-walk tails (LONG.tsv) are
register variants of one another: one representative of each such group gets
all 65,536 second halfwords (third halfword 0); every other member is then
checked on 64 random tails against its representative (same shape expected),
and swept in full itself if it differs. Results are appended per prefix, so an
interrupted run resumes where it stopped.

    python3 toolchain/pi32v2/sweep_full.py build/pi32v2/first_all.tsv build/pi32v2/long_all.tsv build/pi32v2/full

FULL/xxxx.tsv per swept prefix: second halfword, length, text (decoded ones only).
FULL/members.tsv: prefix, representative, agreeing samples / 64.
Use PI32V2_MATTR for the feature set (as for the sweep it came from).
"""
import os, random, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(__file__))
from sweep import decode
from catalog import shape

BATCH = 6                                                  # prefixes per Docker run (6 x 65,536 cases)


def sweep_prefixes(prefixes, outdir):
    todo = [p for p in prefixes if not os.path.exists(os.path.join(outdir, f"{p:04x}.tsv"))]
    for i in range(0, len(todo), BATCH):
        part = todo[i:i + BATCH]
        res = decode([[p, t, 0, 0] for p in part for t in range(0x10000)])
        for j, p in enumerate(part):
            rows = res[j * 0x10000:(j + 1) * 0x10000]
            tmp = os.path.join(outdir, f"{p:04x}.tmp")
            with open(tmp, "w") as f:
                for t, (n, text) in enumerate(rows):
                    if n:
                        f.write(f"{t:04x}\t{n}\t{text}\n")
            os.replace(tmp, os.path.join(outdir, f"{p:04x}.tsv"))
        print(f"full: {min(i + BATCH, len(todo))} / {len(todo)} prefixes", flush=True)


def load(outdir, p):
    out = {}
    for line in open(os.path.join(outdir, f"{p:04x}.tsv")):
        t, n, text = line.rstrip("\n").split("\t")
        out[int(t, 16)] = (int(n), text)
    return out


def main():
    first, long_, outdir = sys.argv[1:4]
    os.makedirs(outdir, exist_ok=True)
    lens = {}
    for line in open(first):
        w, n, _ = line.rstrip("\n").split("\t")
        lens[int(w, 16)] = int(n)
    per = defaultdict(list)
    for line in open(long_):
        a, b, c, n, t = line.rstrip("\n").split("\t")
        if c == "0000":
            per[int(a, 16)].append(shape(t) if n != "0" else "?")
    groups = defaultdict(list)
    for p, sig in per.items():
        if lens.get(p) in (4, 6):
            groups[tuple(sig)].append(p)
    reps = {min(ws): ws for ws in groups.values()}
    print(f"full: {len(reps)} representatives for {sum(map(len, reps.values()))} long prefixes", flush=True)
    sweep_prefixes(sorted(reps), outdir)

    rnd = random.Random(0x32)
    checks, owner = [], []
    for r, ws in reps.items():
        for p in ws:
            if p != r:
                for t in (rnd.getrandbits(16) for _ in range(64)):
                    checks.append((p, t))
                    owner.append(r)
    res = decode([[p, t, 0, 0] for p, t in checks])
    cache, agree, total, differ = {}, defaultdict(int), defaultdict(int), set()
    for (p, t), r, (n, text) in zip(checks, owner, res):
        if r not in cache:
            cache[r] = load(outdir, r)
        rn, rtext = cache[r].get(t, (0, "?"))
        total[p] += 1
        if (n, shape(text) if n else "?") == (rn, shape(rtext) if rn else "?"):
            agree[p] += 1
        else:
            differ.add(p)
    with open(os.path.join(outdir, "members.tsv"), "w") as f:
        for r, ws in sorted(reps.items()):
            for p in ws:
                f.write(f"{p:04x}\t{r:04x}\t{agree[p] if p != r else 64}/64\n")
    print(f"full: members checked, {len(differ)} differ from their representative: swept in full", flush=True)
    sweep_prefixes(sorted(differ), outdir)
    print("full: done", flush=True)


if __name__ == "__main__":
    main()
