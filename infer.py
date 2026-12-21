#!/usr/bin/env python3
"""pi32v2: bit fields of every instruction, inferred from the sweeps.

A word is up to three halfwords: a | b << 16 | c << 32. Words whose text has the
same shape (operands abstracted) and that are connected by single-bit flips form
a family. Bits that never change over it are its opcode. For each operand we fit
a value from the bits that change it: linear (value = offset + sum of bit
weights) or one field run through a small transform (sign, 0 = 32 or 64, one-hot, modified immediates).

  stage A  2-byte words: every first halfword (FIRST.tsv).
           4/6-byte words: every second halfword of each swept prefix (FULL/).
  stage B  the prefix bits: every member prefix of a group (FULL/members.tsv) at
           each family's base tail, and every third-halfword bit (6-byte), decoded
           with JieLi's disassembler. Cached in FULL/../stage_b.tsv.

    python3 toolchain/pi32v2/infer.py build/pi32v2/first_all.tsv build/pi32v2/long_all.tsv build/pi32v2/full build/pi32v2/isa.json

A prefix counts as long if it decodes as 4 or 6 bytes with any tail of the long
sweep (some decode only when the tail is not zero).

ISA.json: one entry per family (length, shape, mask, match, members, operands).
model.py decodes words from it; model.py --check compares it with the oracle.
"""
import json, os, re, sys
from collections import defaultdict
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(__file__))

LIST_ORDER = ["pc", "sp", "ssp", "usp", "icfg", "icfgs", "icfgn", "sspn", "uspn", "cnum", "psr", "sr4", "rets"] + \
    [f"r{i}" for i in range(15, -1, -1)] + ["retx", "rete", "reti"]       # the order lists print in
LIST_BIT = {n: i for i, n in enumerate(f"r{i}" for i in range(16))}
LIST_BIT.update({n: 16 + i for i, n in enumerate(x for x in LIST_ORDER if not re.fullmatch(r"r\d+", x))})
LIST_NAME = {b: n for n, b in LIST_BIT.items()}

MODES = ["rnd", "ssat", "usat", "sat", "msat", "savg", "uavg", "stou", "u", "s", "v", "vb", "vh", "c", "f", "m",
         "x2", "trunc", "floor", "even", "ceil", "brev"]                       # the order modes print in
MODE_LIST = re.compile(r"\((?:(?:%s),\s?)*(?:%s)\)(?=\s*#?\s*$)" % ("|".join(MODES), "|".join(MODES)))

TOK = re.compile(
    r"\{([a-z0-9, -]*)\}"                       # 0    register list
    r"|\br(\d+)_r(\d+)\b"                          # 1,2  register pair (hi_lo)
    r"|\br(\d+)\.(l|h)\b"                         # 3,4  halfword lane
    r"|\br(\d+)\.b([0-3])\b"                      # 5,6  byte lane
    r"|\b(r|sr|e|s|q)(\d+)\b"                     # 7,8  register
    r"|(-?0x[0-9a-fA-F]+)"                        # 9    hex number
    r"|(-?\b\d+\b)")                              # 10   decimal number


def norm(text):
    """JieLi's disassembler adds " {" after a rep only when the loop body follows in the
    same listing: context, not encoding. Drop it."""
    return text[:-2] if text.startswith("rep ") and text.endswith(" {") else text


def parse(text):
    """-> (shape, ops): ops are (kind, value); kind says how the value prints."""
    text = norm(text)
    ops = []

    def sub(m):
        if m[0].startswith("{"):
            mask = 0
            for x in filter(None, (y.strip() for y in m[0][1:-1].split(","))):
                r = re.fullmatch(r"r(\d+)-r(\d+)", x)
                for n in ([f"r{i}" for i in range(int(r[2]), int(r[1]) + 1)] if r else [x]):
                    mask |= 1 << LIST_BIT[n]
            ops.append(("list", mask))
            return "{L}"
        if m[2]:
            hi, lo = int(m[2]), int(m[3])
            if hi != lo + 1:
                ops.append(("reg:r", hi))
                ops.append(("reg:r", lo))
                return "rN_rN"
            ops.append(("pair", lo))
            return "rP"
        if m[4]:
            ops.append(("lane", int(m[4]) * 2 + (m[5] == "h")))
            return "rN.X"
        if m[6]:
            ops.append(("byte", int(m[6]) * 4 + int(m[7])))
            return "rN.bX"
        if m[8]:
            ops.append(("reg:" + m[8], int(m[9])))
            return m[8] + "N"
        if m[10]:
            t = m[10]
            ops.append(("hexU" if re.search("[A-F]", t) else "hex" if re.search("[a-f]", t) else "hexN", int(t, 16)))
            return "§"
        ops.append(("dec", int(m[11])))
        return "§d"
    mode = MODE_LIST.search(text)                 # a trailing mode list is one operand (a bit set)
    tail = ""
    if mode:
        words = re.split(r",\s?", mode[0][1:-1])
        sep = ", " if ", " in mode[0] else ","
        text, tail = text[:mode.start()], ("(M, )" if sep == ", " else "(M)") + text[mode.end():]
    shape = TOK.sub(sub, text) + tail
    if mode:
        ops.append(("mode", sum(1 << MODES.index(x) for x in words)))
    return shape, ops


def render(shape, ops):
    """Inverse of parse."""
    vals = iter(ops)

    def one(tag):
        kind, v = next(vals)
        if tag == "rP":
            return f"r{v + 1}_r{v}"
        if tag == "rN_rN":
            return f"r{v}_r{next(vals)[1]}"
        if tag == "rN.X":
            return f"r{v >> 1}.{'hl'[v & 1 ^ 1]}"
        if tag == "rN.bX":
            return f"r{v >> 2}.b{v & 3}"
        if tag == "§":
            h = f"{abs(v):X}" if kind == "hexU" else f"{abs(v):x}"
            return ("-0x" if v < 0 else "0x") + h
        if tag == "{L}":
            names = [n for n in LIST_ORDER if v >> LIST_BIT[n] & 1]
            out, i = [], 0
            while i < len(names):                 # three or more consecutive registers: a range
                j = i
                while (j + 1 < len(names) and re.fullmatch(r"r\d+", names[j + 1]) and re.fullmatch(r"r\d+", names[j])
                       and int(names[j][1:]) == int(names[j + 1][1:]) + 1):
                    j += 1
                if j - i >= 2:
                    out.append(f"{names[i]}-{names[j]}")
                    i = j + 1
                else:
                    out.append(names[i])
                    i += 1
            return "{" + ", ".join(out) + "}"
        if tag == "§d":
            return str(v)
        return tag[:-1] + str(v)
    shape = re.sub(r"\(M(, )?\)", lambda m: "(" + (m[1] or ",").join(
        x for i, x in enumerate(MODES) if ops[-1][1] >> i & 1) + ")", shape)
    return re.sub(r"\{L\}|rN_rN|rN\.bX|rN\.X|rP|§d|§|\b(?:r|sr|e|s|q)N\b", lambda m: one(m[0]), shape)


XFORMS = {                                        # printed value from the raw field f (n bits)
    "u":    lambda f, n: f,
    "s":    lambda f, n: f - (1 << n) if f >> (n - 1) & 1 else f,
    "z":    lambda f, n: f or 1 << n,             # shift count: 0 means 32 (5 bits) or 64 (6 bits)
    "bit":  lambda f, n: 1 << f,                  # one-hot mask
    "nbit": lambda f, n: 0xffffffff ^ (1 << f),   # inverted one-hot
    "p1":   lambda f, n: f + 1,
    "p2":   lambda f, n: f + 2,
    "mimm": lambda f, n: mimm(f) if n == 12 else None,   # modified immediate (as Thumb-2): prints in upper case
    "nmimm": lambda f, n: mimm(f) ^ 0xffffffff if n == 12 else None,   # its complement (and = bit clear)
    "mimml": lambda f, n: mimm(f) if n == 12 else None,  # the same, printed in lower case (compares)
}


def mimm(f):
    top = f >> 8
    if top < 4:
        x = f & 0xff
        return [x, x << 16 | x, x << 24 | x << 8, x * 0x01010101][top]
    v, r = 0x80 | f & 0x7f, f >> 7
    return (v >> r | v << (32 - r)) & 0xffffffff


def field(w, bits):
    return sum((w >> b & 1) << j for j, b in enumerate(bits))


def op_value(spec, w):
    """Value of one operand of word w; spec as fit() makes it."""
    if spec[0] == "const":
        return spec[1]
    if spec[0] == "tab":
        return spec[2][str(field(w, spec[1]))][1]
    if spec[0] == "lin":
        return spec[1] + sum(d for b, d in spec[2] if w >> b & 1)
    _, name, bits, scale, off = spec
    return XFORMS[name](field(w, bits), len(bits)) * scale + off


def op_kind(spec, w, kind):
    """Printed kind of one operand (a table entry may print in upper case)."""
    if spec[0] == "tab":
        return spec[2][str(field(w, spec[1]))][0]
    if spec[0] == "x" and spec[1] in ("mimm", "nmimm"):
        return "hexU"
    return kind


def kind_ok(got, want):
    return got == want or "hexN" in (got, want) and {got, want} <= {"hex", "hexU", "hexN"}


def same(spec, w, ops, i):
    return op_value(spec, w) == ops[i][1] and kind_ok(op_kind(spec, w, ops[i][0]), ops[i][0])


def fit(samples, base, var, i):
    """Operand i over samples {w: ops}: the simplest spec that predicts every value, or None."""
    v0 = samples[base][i][1]
    dep = []
    weights = {}
    for b in range(48):
        if not var >> b & 1:
            continue
        hit = None
        for w, ops in samples.items():            # a pair (w, w ^ bit) that differs in this operand
            w2 = w ^ (1 << b)
            if w2 in samples and samples[w2][i][1] != ops[i][1]:
                hit = (w, w2)
                if w == base or w2 == base:
                    break
        if hit:
            dep.append(b)
            if base ^ (1 << b) in samples:
                weights[b] = samples[base ^ (1 << b)][i][1] - v0
    if not dep:
        vals = {ops[i][1] for ops in samples.values()}
        return ("const", v0) if len(vals) == 1 else None
    if len(weights) == len(dep):                  # linear, about the base
        off = v0 - sum(d for b, d in weights.items() if base >> b & 1)
        spec = ("lin", off, sorted(weights.items()))
        if all(same(spec, w, ops, i) for w, ops in samples.items()):
            return pow2_field(spec)
    orders = [dep, sorted(dep, key=lambda b: (abs(weights.get(b, 0)), b))]
    orders += [sorted(dep, key=lambda b: ((b // 16 - k) % 3, b)) for k in (1, 2)]   # field split across halfwords
    pairs = [(w, ops[i][1]) for w, ops in samples.items()]
    for bits in orders:
        n = len(bits)
        for name, fx in XFORMS.items():
            for scale in (1, 2, 4, 8, -1):
                if fx(0, n) is None:
                    continue
                for off in sorted({v - fx(field(w, bits), n) * scale for w, v in pairs[:3]}):
                    spec = ("x", name, bits, scale, off)
                    if all(same(spec, w, samples[w], i) for w, v in pairs):
                        return spec
    if len(dep) <= 14:                            # anything else: a table over the field (pattern immediates)
        tab = {}
        for w, ops in samples.items():
            f = str(field(w, dep))
            e = tab.setdefault(f, list(ops[i]))
            if e[1] != ops[i][1] or not kind_ok(e[0], ops[i][0]):
                return None
            if e[0] == "hexN":
                e[0] = ops[i][0]
        return ("tab", dep, tab)
    return None


def pow2_field(spec):
    """A linear spec whose weights are scale * 2^j (j = 0..n-1) is a plain field; say so."""
    _, off, ws = spec
    if not ws:
        return spec
    for sign in (1, -1):
        mags = sorted(ws, key=lambda t: abs(t[1]))
        scale = abs(mags[0][1])
        if scale == 0:
            return spec
        ok_u = all(d == scale * (1 << j) for j, (b, d) in enumerate(mags))
        if ok_u:
            return ("x", "u", [b for b, _ in mags], scale, off)
        top = mags[-1]                            # signed: top bit weighs -2^(n-1)
        if all(d == scale * (1 << j) for j, (b, d) in enumerate(mags[:-1])) and top[1] == -scale * (1 << (len(mags) - 1)):
            return ("x", "s", [b for b, _ in mags], scale, off)
    return spec


def families(samples, flipbits):
    """samples {w: (n, shape, ops)} -> [(n, shape, [w...])], connected by single-bit flips."""
    byshape = defaultdict(set)
    for w, (n, s, _) in samples.items():
        byshape[(n, s)].add(w)
    out = []
    for key, ws in byshape.items():
        seen = set()
        for w0 in sorted(ws):
            if w0 in seen:
                continue
            comp, todo = [], [w0]
            seen.add(w0)
            while todo:
                w = todo.pop()
                comp.append(w)
                for b in flipbits:
                    w2 = w ^ (1 << b)
                    if w2 in ws and w2 not in seen:
                        seen.add(w2)
                        todo.append(w2)
            out.append((key[0], key[1], comp))
    return out


def describe(n, shape, ws, samples, nbits):
    andv = orv = ws[0]
    for w in ws:
        andv &= w
        orv |= w
    var = andv ^ orv
    base = min(ws, key=lambda w: (bin(w & var).count("1"), w))
    srt = sorted(ws, key=lambda w: (bin(w & var).count("1"), w))
    probes = sorted({srt[-1], srt[len(srt) // 2], srt[len(srt) // 3]} - {base})
    sub = {w: samples[w][2] for w in ws}
    ops = [fit(sub, base, var, i) for i in range(len(sub[base]))]
    full = (1 << nbits) - 1
    return {"len": n, "shape": shape, "mask": full & ~var, "match": base & ~var, "var": var,
            "members": len(ws), "cube": len(ws) == 1 << bin(var).count("1"), "base": base,
            "kinds": [next((ops[i][0] for ops in sub.values() if ops[i][0] != "hexN"), sub[base][i][0]).replace("hexN", "hex")
                      for i in range(len(sub[base]))], "ops": ops, "base_ops": sub[base],
            "probes": [(w, sub[w]) for w in probes]}


def stage_a_prefix(args):
    path, a = args
    samples = {}
    for line in open(path):
        t, n, text = line.rstrip("\n").split("\t")
        s, ops = parse(text)
        samples[a | int(t, 16) << 16] = (int(n), s, ops)
    fams = families(samples, range(16, 32))
    return a, [describe(n, s, ws, samples, 48) for n, s, ws in fams]


def stage_a_first(path):
    samples = {}
    for line in open(path):
        w, n, text = line.rstrip("\n").split("\t")
        if n == "2":
            s, ops = parse(text)
            samples[int(w, 16)] = (2, s, ops)
    return [describe(n, s, ws, samples, 16) for n, s, ws in families(samples, range(16))]


def stage_b(fulldir, fams_by_prefix, cache):
    """Decode, for each family of each representative: every member prefix at its base, and each
    third-halfword bit (6-byte). Returns {word: (len, text)}; cached in CACHE."""
    groups = defaultdict(list)
    for line in open(os.path.join(fulldir, "members.tsv")):
        p, r, _ = line.split("\t")
        p, r = int(p, 16), int(r, 16)
        if p not in fams_by_prefix:              # members swept in full are their own representatives
            groups[r].append(p)
    want = set()
    for r, fams in fams_by_prefix.items():
        for f in fams:
            b = f["base"] >> 16 & 0xffff
            for p in groups.get(r, []) + [r]:
                want.add(p | b << 16)
                for w, _ in f["probes"]:
                    want.add(p | (w & ~0xffff))
            if f["len"] == 6:
                for j in list(range(16)) + [None]:
                    want.add(r | b << 16 | (0xffff if j is None else 1 << j) << 32)
    return groups, oracle(want, cache, "B")


def oracle(want, cache, stage):
    """JieLi's decode of WORDS, cached in CACHE (word, length, text)."""
    have = {}
    if os.path.exists(cache):
        for line in open(cache):
            w, n, text = line.rstrip("\n").split("\t")
            have[int(w, 16)] = (int(n), text)
    todo = sorted(want - have.keys())
    if todo:
        from sweep import decode
        print(f"infer: stage {stage} decodes {len(todo)} words", flush=True)
        res = decode([[w & 0xffff, w >> 16 & 0xffff, w >> 32 & 0xffff] for w in todo])
        with open(cache, "a") as f:
            for w, (n, text) in zip(todo, res):
                have[w] = (n, text)
                f.write(f"{w:012x}\t{n}\t{text}\n")
    return have


def merge(f, r, members, extra):
    """Widen family F of representative R with the prefix bits and third-halfword bits."""
    b = f["base"] >> 16 & 0xffff
    shape_n = (f["len"], f["shape"])
    sub, outsiders = {}, []
    base_r = [tuple(o) for o in f["base_ops"]]
    for p in members + [r]:
        n, text = extra.get(p | b << 16, (0, "?"))
        s, ops = parse(text) if n else ("?", [])
        ok = (n, s) == shape_n
        for w, pops in f["probes"]:                # the tail bits must act the same as in the representative
            if not ok:
                break
            n2, t2 = extra.get(p | (w & ~0xffff), (0, "?"))
            s2, ops2 = parse(t2) if n2 else ("?", [])
            ok = (n2, s2) == shape_n and all(
                o2[1] - o[1] == q[1] - q0[1] and kind_ok(o2[0], q[0])
                for o, o2, q, q0 in zip(ops, ops2, pops, base_r))
        if ok:
            sub[p | b << 16] = ops
        else:
            outsiders.append(p)
    if f["len"] == 6:
        for j in list(range(16)) + [None]:
            w = r | b << 16 | (0xffff if j is None else 1 << j) << 32
            n, text = extra.get(w, (0, "?"))
            s, ops = parse(text) if n else ("?", [])
            if (n, s) == shape_n:
                sub[w] = ops
    if f["base"] not in sub:                      # stage B disagrees with the full sweep: keep the sweep's
        print(f"infer: {f['base']:012x} decodes differently in stage B", flush=True)
        sub[f["base"]] = [tuple(o) for o in f["base_ops"]]
    # connect over prefix and third-halfword flips, from the representative
    keep, todo = {f["base"]}, [f["base"]]
    while todo:
        w = todo.pop()
        for bit in list(range(16)) + list(range(32, 48)):
            w2 = w ^ (1 << bit)
            if w2 in sub and w2 not in keep:
                keep.add(w2)
                todo.append(w2)
    sub = {w: sub[w] for w in keep}
    andv = orv = f["base"]
    for w in sub:
        andv &= w
        orv |= w
    var_pc = andv ^ orv                          # prefix / third-halfword bits that vary
    ops = []
    for i, spec_b in enumerate(f["ops"]):
        spec_p = fit(sub, f["base"], var_pc, i) if var_pc else ("const", sub[f["base"]][i][1])
        ops.append(combine(spec_b, spec_p, f["base"]))
    var = f["var"] | var_pc
    nprefix = len({w & 0xffff for w in sub})
    f.pop("probes", None)
    return dict(f, mask=0xffffffffffff & ~var, covered=sorted({w & 0xffff for w in sub}), match=f["base"] & ~var, var=var,
                prefixes=nprefix, outsiders=len(outsiders), ops=ops,
                cube=f["cube"] and len(sub) == 1 << bin(var_pc).count("1"))


def as_lin(spec, base):
    """A spec as linear weights about BASE, or None."""
    if spec is None:
        return None
    if spec[0] == "const":
        return (spec[1], [])
    if spec[0] == "lin":
        return (spec[1], spec[2])
    if spec[0] == "tab":
        return None
    _, name, bits, scale, off = spec
    if name == "u" or name == "p1" or name == "p2":
        extra = {"u": 0, "p1": 1, "p2": 2}[name]
        return (off + extra * scale, [(b, scale << j) for j, b in enumerate(bits)])
    if name == "s":
        n = len(bits)
        return (off, [(b, (scale << j) if j < n - 1 else -(scale << j)) for j, b in enumerate(bits)])
    return None


def combine(spec_b, spec_p, base):
    """One operand from its tail fit (SPEC_B) and its prefix / third-halfword fit (SPEC_P)."""
    if spec_b is None or spec_p is None:
        return None
    if spec_p[0] == "const":
        return spec_b
    if spec_b[0] == "const":
        return spec_p
    lb, lp = as_lin(spec_b, base), as_lin(spec_p, base)
    if lb is None or lp is None:
        return ["split", spec_b, spec_p]          # both halves feed a non-linear field: look closer
    # value = v0 + (tail part - its value at the base) + (prefix part - its value at the base)
    off = lb[0] + lp[0] - op_value(spec_b, base)
    spec = ("lin", off, sorted(lb[1] + lp[1]))
    return pow2_field(spec)


def spec_bits(spec, var):
    if spec is None:
        return [b for b in range(48) if var >> b & 1]
    if spec[0] == "const":
        return []
    if spec[0] == "lin":
        return [b for b, _ in spec[2]]
    if spec[0] in ("tab", "x"):
        return list(spec[1] if spec[0] == "tab" else spec[2])
    return sorted(set(spec_bits(spec[1], var) + spec_bits(spec[2], var)))


def stage_c_words(f):
    """Every combination of the bits feeding an operand that did not fit one half at a time."""
    import random
    out = {}
    for i, o in enumerate(f["ops"]):
        if o is not None and o[0] != "split":
            continue
        bits = spec_bits(o, f["var"])
        if len(bits) <= 12:
            combos = range(1 << len(bits))
        else:
            rnd = random.Random(f["base"])
            combos = [rnd.getrandbits(len(bits)) for _ in range(4096)] + [0]
        ws = []
        for k in combos:
            w = f["base"] & ~sum(1 << b for b in bits)
            ws.append(w | sum((k >> j & 1) << b for j, b in enumerate(bits)))
        out[i] = (bits, ws)
    return out


def stage_c(out, cache):
    todo = {}
    for f in out:
        if f["len"] > 2:
            todo[id(f)] = stage_c_words(f)
    want = {w for t in todo.values() for _, ws in t.values() for w in ws}
    if not want:
        return
    have = oracle(want, cache, "C")
    for f in out:
        for i, (bits, ws) in todo.get(id(f), {}).items():
            sub = {}
            for w in ws:
                n, text = have[w]
                if n:
                    sh, ops = parse(text)
                    if (n, sh) == (f["len"], f["shape"]):
                        sub[w] = ops
            if f["base"] not in sub:
                continue
            spec = fit(sub, f["base"], sum(1 << b for b in bits), i)
            if spec is not None:
                f["ops"][i] = spec
                f["cube"] = f["cube"] and len(sub) == len(set(ws))


def main():
    first, long_, fulldir, dst = sys.argv[1:5]
    out = []
    for f in stage_a_first(first):
        out.append(f)
    files = sorted(x for x in os.listdir(fulldir) if re.fullmatch(r"[0-9a-f]{4}\.tsv", x))
    cache_a = os.path.join(os.path.dirname(fulldir.rstrip("/")), "stage_a.pickle")
    if "--reuse-a" in sys.argv and os.path.exists(cache_a):      # while working on the later stages
        import pickle
        fams_by_prefix = pickle.load(open(cache_a, "rb"))
    else:
        with Pool() as pool:
            res = pool.map(stage_a_prefix, [(os.path.join(fulldir, x), int(x[:4], 16)) for x in files], chunksize=4)
        fams_by_prefix = dict(res)
        import pickle
        pickle.dump(fams_by_prefix, open(cache_a, "wb"))
    print(f"infer: stage A: {len(out)} 2-byte families, "
          f"{sum(map(len, fams_by_prefix.values()))} long families over {len(files)} prefixes", flush=True)
    groups, extra = stage_b(fulldir, fams_by_prefix, os.path.join(os.path.dirname(fulldir.rstrip('/')), "stage_b.tsv"))
    for r, fams in sorted(fams_by_prefix.items()):
        for k, f in enumerate(fams):
            out.append(dict(merge(f, r, groups.get(r, []), extra), rep=k))
    stage_c(out, os.path.join(os.path.dirname(fulldir.rstrip('/')), "stage_b.tsv"))
    lens = {}
    for line in open(first):
        w, n, _ = line.rstrip("\n").split("\t")
        lens[int(w, 16)] = int(n)
    for line in open(long_):
        a, _, _, n, _ = line.split("\t", 4)
        if n in ("4", "6") and lens.get(int(a, 16)) == 0:
            lens[int(a, 16)] = int(n)
    fams_of = defaultdict(set)                    # prefix -> families of its representative that cover it
    rep_of = {}
    for r in fams_by_prefix:
        rep_of[r] = r
        for p in groups.get(r, []):
            rep_of[p] = r
    for i, f in enumerate(out):
        for p in f.pop("covered", []):
            fams_of[p].add(f["rep"])
    missing = sorted(p for p, n in lens.items() if n in (4, 6) and
                     (p not in rep_of or fams_of[p] != set(range(len(fams_by_prefix[rep_of[p]])))))
    open(os.path.join(os.path.dirname(dst), "uncovered.txt"), "w").write("".join(f"{p:04x}\n" for p in missing))
    print(f"infer: {len(missing)} long prefixes not fully covered (uncovered.txt)")
    bad = [f for f in out if any(o is None or o[0] == "split" for o in f["ops"])]
    print(f"infer: {len(out)} families, {len(out) - len(bad)} fully fitted, {len(bad)} need a closer look -> {dst}")
    for f in sorted(bad, key=lambda f: -f["members"])[:20]:
        print(f"   {f['len']}  {f['members']:6d}  {f['shape']}")
    json.dump(out, open(dst, "w"), separators=(",", ":"))


if __name__ == "__main__":
    main()
