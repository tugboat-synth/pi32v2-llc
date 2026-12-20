#!/usr/bin/env python3
"""pi32v2: bit fields of the 2-byte instructions, inferred from the sweep.

Words whose text has the same shape (registers and numbers abstracted) form a
family. Bits constant over a family are its opcode; for every other bit, flipping
it from a family member and decoding again (from the sweep) shows which operand
it feeds and by how much. An operand whose bits add up (value = base + sum of
weights) is a plain field; anything else is reported for a closer look.

    python3 toolchain/pi32v2/infer16.py build/pi32v2/first.tsv build/pi32v2/isa16.tsv

ISA16.tsv: shape, mask, match, members, then per operand: kind and the bit weights.
"""
import re, sys
from collections import defaultdict

TOK = re.compile(r"\b(r|rr|e|s|q)(\d+)\b|(-?0x[0-9a-f]+|-?\b\d+\b)")


def parse(text):
    ops = []
    def sub(m):
        if m[1]:
            ops.append(("reg", int(m[2])))
            return m[1] + "N"
        v = m[3]
        ops.append(("imm", int(v, 16) if "0x" in v else int(v)))
        return "#"
    return TOK.sub(sub, text), ops


def linear_ok(ws, base, var, bops, weights, table):
    for w in ws:
        diff = (w ^ base) & var
        for i, (kind, v0) in enumerate(bops):
            pred = v0 + sum(d if (w >> b & 1) else -d for b, d in weights[i].items() if diff >> b & 1)
            if table[w][1][i][1] != pred:
                return False
    return True


XFORMS = {                                              # printed value from the raw field value f (n bits)
    "u":      lambda f, n: f,
    "s":      lambda f, n: f - (1 << n) if f >> (n - 1) & 1 else f,
    "z32":    lambda f, n: f or 32,                     # shift: 0 means 32
    "bit":    lambda f, n: 1 << f,                      # one-hot mask
    "nbit":   lambda f, n: 0xffffffff ^ (1 << f),       # inverted one-hot
    "p1":     lambda f, n: f + 1,
    "p2":     lambda f, n: f + 2,
}


def fit_fields(ws, var, bops, table):
    """Each operand = XFORM(bits of var it depends on, as one field) * scale + offset."""
    out = []
    for i, (kind, _) in enumerate(bops):
        dep = 0
        for b in range(16):                             # bits this operand depends on
            vals = {}
            for w in ws:
                if var >> b & 1:
                    vals.setdefault(w & ~(1 << b), set()).add((w >> b & 1, table[w][1][i][1]))
            if any(len({v for _, v in s}) > 1 for s in vals.values()):
                dep |= 1 << b
        bits = [b for b in range(16) if dep >> b & 1]
        if not bits:
            out.append(f"{kind}:const={table[ws[0]][1][i][1]}")
            continue
        def field(w):
            return sum((w >> b & 1) << j for j, b in enumerate(bits))
        pairs = [(field(w), table[w][1][i][1]) for w in ws]
        found = None
        for name, fx in XFORMS.items():
            for scale in (1, 2, 4, 8):
                for off in sorted({v - fx(f, len(bits)) * scale for f, v in pairs[:3]}):
                    if all((fx(f, len(bits)) * scale + off) & 0xffffffff == v & 0xffffffff for f, v in pairs):
                        found = f"{kind}:{name}*{scale}{off:+d}@" + ",".join(map(str, bits))
                        break
                if found: break
            if found: break
        if not found:
            return None
        out.append(found)
    return out


def main():
    src, dst = sys.argv[1], sys.argv[2]
    table = {}
    for line in open(src):
        w, n, t = line.rstrip("\n").split("\t")
        if n == "2":
            table[int(w, 16)] = parse(t)
    byshape = defaultdict(set)
    for w, (shape, ops) in table.items():
        byshape[shape].add(w)
    fams = {}
    for shape, ws in byshape.items():                    # one family per set connected by single-bit flips
        seen, k = set(), 0
        for w0 in sorted(ws):
            if w0 in seen:
                continue
            comp, todo = [], [w0]
            seen.add(w0)
            while todo:
                w = todo.pop()
                comp.append(w)
                for b in range(16):
                    w2 = w ^ (1 << b)
                    if w2 in ws and w2 not in seen:
                        seen.add(w2)
                        todo.append(w2)
            fams[(shape, k)] = comp
            k += 1
    rows, clean, odd = [], 0, []
    for (shape, _k), ws in fams.items():
        andv = orv = ws[0]
        for w in ws:
            andv &= w
            orv |= w
        var = andv ^ orv                                  # bits that vary over the family
        mask = 0xffff & ~var
        members = set(ws)
        base = ws[0] if len(ws) == 1 else min(ws, key=lambda w: bin(w & var).count("1"))
        bops = table[base][1]
        weights = [dict() for _ in bops]                  # operand -> {bit: delta}
        ok = True
        for b in range(16):
            if not var >> b & 1:
                continue
            w2 = base ^ (1 << b)
            if w2 not in members:
                ok = False
                continue
            ops2 = table[w2][1]
            changed = [i for i, (a, c) in enumerate(zip(bops, ops2)) if a != c]
            for i in changed:
                weights[i][b] = ops2[i][1] - bops[i][1]
        ok = ok and linear_ok(ws, base, var, bops, weights, table)
        fields_override = None
        if not ok:
            fields_override = fit_fields(ws, var, bops, table)
            ok = fields_override is not None
        if fields_override:
            fields = fields_override
        else:
            fields = [kind + ":" + ",".join(f"{b}:{d:+d}" for b, d in sorted(weights[i].items()))
                      for i, (kind, v0) in enumerate(bops)]
        rows.append((shape, mask, base & mask, len(ws), ok, fields))
        if ok:
            clean += 1
        else:
            odd.append((len(ws), shape))
    rows.sort(key=lambda r: (r[2], r[0]))
    with open(dst, "w") as f:
        for shape, mask, match, n, ok, fields in rows:
            f.write(f"{shape}\t{mask:04x}\t{match:04x}\t{n}\t{'ok' if ok else 'CHECK'}\t" + "\t".join(fields) + "\n")
    print(f"infer16: {len(rows)} families, {clean} decode as plain fields, {len(odd)} need a closer look -> {dst}")
    for n, s in sorted(odd, reverse=True)[:15]:
        print(f"   {n:5d}  {s}")


if __name__ == "__main__":
    main()
