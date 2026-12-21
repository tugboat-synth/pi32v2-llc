#!/usr/bin/env python3
"""pi32v2: which family does JieLi's assembler take when two of the same length fit?

For each shape with more than one family of a length, texts that two or more of them
can encode are made from random words; JieLi's assembler assembles them; the family
of its bytes wins over the others that could have encoded the text. Writes
toolchain/pi32v2/prefer.tsv: shape key, length, families (match, hex) best first.
model.py and gen_td.py order families by it.

    PI32V2_MATTR=+fprev2,+cordic,+instrev2 python3 toolchain/pi32v2/prefer.py
"""
import os, random, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from model import Model, encode_family, fills, aliases  # noqa: E402
from infer import parse  # noqa: E402
from sweep import assemble  # noqa: E402


def key(shape):
    import re
    return re.sub(r"\s+", "", shape.replace("§d", "§").replace("(M, )", "(M)"))


def main():
    m = Model(os.path.join(HERE, "isa.tsv"))
    for g, x in zip(m.fams, fills(m.fams)):
        g["fill"] = x
    groups = defaultdict(list)
    for f in m.fams:
        groups[(key(f["shape"]), f["len"])].append(f)
    groups = {k: v for k, v in groups.items() if len(v) > 1 and not k[0].endswith("{")}
    rnd = random.Random(7)
    tests = []                                    # (text, group key, {word: family})
    for gk, fams in groups.items():
        got = 0
        for _ in range(3000):
            f = rnd.choice(fams)
            w = f["match"] | (rnd.getrandbits(8 * f["len"]) & ~f["mask"] & ((1 << 8 * f["len"]) - 1))
            n, t = m.decode(w)
            if n != f["len"] or "??" in t:
                continue
            shape, ops = parse(t)
            vals = [v & 0xffffffff for _, v in ops]          # -1 and 0xFFFFFFFF are one value
            cands = {}
            for g in fams:
                for v2 in ({tuple(ops)} | {tuple((k, v - (1 << 32) if v >> 31 & 1 else v) for k, v in ops)}):
                    for x in encode_family(g, list(v2)):
                        x |= g["fill"]
                        if m.decode(x)[0] == g["len"] and \
                                [v & 0xffffffff for _, v in parse(m.decode(x)[1])[1]] == vals:
                            cands.setdefault(x, id(g))
            if len({v for v in cands.values()}) > 1:
                tests.append((t, gk, cands))
                got += 1
                if got >= 12:
                    break
    print(f"prefer: {len(groups)} groups, {len(tests)} texts", flush=True)
    # the first of a pair ("...  #") needs a second: a load, as the compiler pairs them
    res = assemble([t + "\nr15 = [sp+4]" if t.rstrip().endswith("#") else t for t, _, _ in tests])
    print(f"prefer: JieLi rejects {sum(r is None for r in res)}:",
          [t for (t, _, _), r in zip(tests, res) if r is None][:30], flush=True)
    byid = {id(f): f for f in m.fams}
    wins = defaultdict(lambda: defaultdict(int))  # group -> (winner, loser) -> count
    other = 0
    for (t, gk, cands), r in zip(tests, res):
        if r is None:
            continue
        r = r[:gk[1]]                             # a pair: the first instruction
        w = int.from_bytes(r, "little")
        win = next((byid[cands[x]] for x in cands if x == w), None)
        if win is None:                           # JieLi's word is another of the same family?
            win = next((byid[i] for i in set(cands.values())
                        if w & byid[i]["mask"] == byid[i]["match"] and len(r) == byid[i]["len"]), None)
        if win is None:
            other += 1
            continue
        for i in set(cands.values()):
            if i != id(win):
                wins[gk][(win["match"], byid[i]["match"])] += 1
    out = []
    for gk, fams in sorted(groups.items()):
        w = wins.get(gk, {})
        def beats(a, b):
            return w.get((a["match"], b["match"]), 0) - w.get((b["match"], a["match"]), 0)
        import functools
        order = sorted(fams, key=functools.cmp_to_key(lambda a, b: -beats(a, b) or (a["match"] - b["match"])))
        conflicts = sum(1 for (a, b), c in w.items() if w.get((b, a)))
        out.append(f"{gk[0]}\t{gk[1]}\t{' '.join(f'{f['match']:x}' for f in order)}\t{conflicts}")
    open(os.path.join(HERE, "prefer.tsv"), "w").write(
        "# key\tlength\tfamilies (match) as JieLi's assembler prefers them\tcontradictions\n" + "\n".join(out) + "\n")
    print(f"prefer: {sum(len(v) for v in wins.values())} pairs seen, {other} words of no candidate; "
          f"{sum(1 for l in out if not l.endswith(chr(9) + '0'))} groups with contradictions")


if __name__ == "__main__":
    main()
