#!/usr/bin/env python3
"""pi32v2: decode words from the inferred table (ISA.json) alone, and check it.

    python3 toolchain/pi32v2/model.py toolchain/pi32v2/isa.tsv --check build/pi32v2
    python3 toolchain/pi32v2/model.py toolchain/pi32v2/isa.tsv --random 200000
    python3 toolchain/pi32v2/model.py toolchain/pi32v2/isa.tsv 0004e040     (one word, hex)

--check compares the model with every word the sweeps decoded or refused:
all first halfwords (2-byte), every swept prefix with all 65,536 second
halfwords, and the stage-B words. --random decodes fresh random words with
JieLi's disassembler and compares. A mismatch is printed with both texts.
"""
import json, os, random, re, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from infer import render, op_value, op_kind, parse, norm, XFORMS, mimm


class Model:
    def __init__(self, path):
        self.path = path
        if path.endswith(".tsv"):                  # the committed table (encodings.py)
            self.fams = []
            for line in open(path):
                if line.startswith("#"):
                    continue
                n, mask, match, shape, kinds, ops = line.rstrip("\n").split("\t")
                self.fams.append({"len": int(n), "mask": int(mask, 16), "match": int(match, 16),
                                  "shape": shape, "kinds": json.loads(kinds), "ops": json.loads(ops)})
        else:
            self.fams = json.load(open(path))
        for f in self.fams:
            f["spec"] = sum(1 for b in range(48) if f["mask"] >> b & 1)
        self.byprefix = defaultdict(list)          # first halfword -> families that can match it
        for f in self.fams:
            am, ab = f["mask"] & 0xffff, f["match"] & 0xffff
            free = [b for b in range(16) if not am >> b & 1]
            for k in range(1 << len(free)):
                a = ab | sum((k >> j & 1) << b for j, b in enumerate(free))
                self.byprefix[a].append(f)
        for fs in self.byprefix.values():
            fs.sort(key=lambda f: -f["spec"])

    def by_shape(self):
        if not hasattr(self, "_shapes"):
            self._shapes = defaultdict(list)
            for f in self.fams:
                self._shapes[f["shape"].replace("§d", "§")].append(f)
        return self._shapes

    def encode(self, text):
        """Every encoding of TEXT the table allows, as JieLi's assembler ranks them: [(len, word)].
        Shortest first; then see below.
        An encoding counts if it decodes back to TEXT or to an alias of it: JieLi reads
        "a op= b" also as "a = a op b", and on equal length takes that form."""
        out = {}
        for rank, alt in enumerate(aliases(text)):
            shape, ops = parse(alt)
            want = normtext(alt)
            for f in self.by_shape().get(shape.replace("§d", "§"), []):
                if "fill" not in f:
                    for g, x in zip(self.fams, fills(self.fams)):
                        g["fill"] = x
                for w in encode_family(f, ops):
                    w |= f["fill"]
                    n, t = self.decode(w)
                    if n == f["len"] and normtext(t) == want:
                        out.setdefault((n, w), (rank, PREFER.get((f["len"], f["match"]), 0)))
        # at equal length: the "a = a op b" reading, then the family JieLi prefers (prefer.tsv)
        return sorted(out, key=lambda k: (k[0], out[k], k[1]))

    def length(self, a):
        fs = self.byprefix.get(a)
        return fs[0]["len"] if fs else 0

    def decode(self, w):
        """w = a | b << 16 | c << 32 -> (len, text); (0, '?') if no family matches."""
        for f in self.byprefix.get(w & 0xffff, ()):
            m = f["mask"] & ((1 << 8 * f["len"]) - 1)
            if w & m == f["match"] & m:
                if any(o is None or o[0] == "split" for o in f["ops"]):
                    return f["len"], "<unfitted>"
                try:
                    ops = [(op_kind(o, w, k), op_value(o, w)) for k, o in zip(f["kinds"], f["ops"])]
                except KeyError:                    # a value the table lacks: no instruction (sweeps are exhaustive there)
                    return 0, "?"
                return f["len"], render(f["shape"], ops)
        return 0, "?"


COMPOUND = re.compile(r"^(\s*)(r\d+(?:\.[lh])?|r\d+_r\d+) (\+|-|\*|&|\||\^|<<|>>|>>>)= (.+?)(\s*#)?$")


def aliases(text):
    """TEXT and the forms JieLi's assembler treats as the same instruction, preferred first."""
    m = COMPOUND.match(text)
    if m and not m[4].startswith("["):
        return [f"{m[1]}{m[2]} = {m[2]} {m[3]} {m[4]}{m[5] or ''}", text]
    return [text]


def preferences(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "prefer.tsv")):
    """(len, match) -> rank among the families of one shape and length, as JieLi's
    assembler prefers them (prefer.py measured it)."""
    out = {}
    if os.path.exists(path):
        for line in open(path):
            if line.startswith("#"):
                continue
            _, n, order, _ = line.rstrip("\n").split("\t")
            for r, x in enumerate(order.split()):
                out[(int(n), int(x, 16))] = r
    return out


PREFER = preferences()


def op_bits(o):
    if o[0] == "const":
        return []
    if o[0] == "lin":
        return [b for b, _ in o[2]]
    return o[1] if o[0] == "tab" else o[2]


def fills(fams):
    """For each family, the don't-care bits to set when encoding it (an int): with all
    of them 0 a word may fall into a more specific family that shares its bits, as
    'iff (rN != rN) {' does into 'if ((rN & rN) != 0) {'. The lowest bits that keep
    the word out of every such family are set."""
    out = []
    for f in fams:
        full = (1 << 8 * f["len"]) - 1
        opb = sum(1 << b for o in f["ops"] for b in op_bits(o))
        free = full & ~f["mask"] & ~opb
        spec = bin(f["mask"]).count("1")
        rivals = [g for g in fams if g is not f and g["len"] == f["len"]
                  and bin(g["mask"]).count("1") > spec
                  and not (f["match"] ^ g["match"]) & f["mask"] & g["mask"]
                  and g["mask"] & free]
        fill = 0
        for _ in range(8):
            changed = False
            for g in rivals:
                cand = g["mask"] & free
                w = (f["match"] | fill) & cand
                if w == g["match"] & cand:           # this fill alone does not keep the word out of g
                    diff = [b for b in range(48) if cand >> b & 1 and not fill >> b & 1 and not g["match"] >> b & 1]
                    if not diff:
                        continue
                    fill |= 1 << diff[0]
                    changed = True
            if not changed:
                break
        out.append(fill)
    return out


def normtext(t):
    """Text as an assembler reads it: numbers by value, case of hex digits ignored."""
    _, ops = parse(t)
    shape = parse(t)[0].replace("§d", "§")
    return shape, tuple(v for _, v in ops)


_MIMM = None


def inverse(spec, v, n):
    """Field values (raw, n bits) that give value V under SPEC, smallest first."""
    global _MIMM
    if spec[0] == "lin":
        off, ws = spec[1], spec[2]
        if len(ws) > 20:
            return []
        return [k for k in range(1 << len(ws)) if off + sum(d for j, (_, d) in enumerate(ws) if k >> j & 1) == v]
    if spec[0] == "tab":
        if (1 << 31) <= v < (1 << 32) and all(k not in ("list", "mode") for k, _ in spec[2].values()):
            v -= 1 << 32                                  # a number: 0xffffffff is -1
        return sorted(int(k) for k, (_, x) in spec[2].items() if x == v)
    _, name, bits, scale, off = spec
    if name in ("mimm", "mimml", "nmimm"):
        if _MIMM is None:
            _MIMM = defaultdict(list)
            for f in range(4096):
                _MIMM[mimm(f)].append(f)
        x = (v - off)
        if x % scale:
            return []
        x = (x // scale) & 0xffffffff
        return _MIMM.get(x ^ 0xffffffff if name == "nmimm" else x, [])
    if name in ("bit", "nbit") and -(1 << 32) <= v < 0:
        v += 1 << 32                                      # 32-bit values: -1 is 0xffffffff
    if name == "s" and (1 << 31) <= v < (1 << 32):
        v -= 1 << 32                                      # and 0xffffffff is -1
    x = v - off
    if x % scale:
        return []
    x //= scale
    out = []
    if name == "u":
        out = [x + (1 << 32) if n == 32 and -(1 << 32) <= x < 0 else x]      # -1 is 0xffffffff
    elif name == "s":
        out = [x & ((1 << n) - 1)] if -(1 << (n - 1)) <= x < (1 << (n - 1)) else []
    elif name == "z":
        out = [0] if x == 1 << n else [x]
    elif name == "p1":
        out = [x - 1]
    elif name == "p2":
        out = [x - 2]
    elif name == "bit":
        out = [x.bit_length() - 1] if x > 0 and x & (x - 1) == 0 else []
    elif name == "nbit":
        y = x ^ 0xffffffff
        out = [y.bit_length() - 1] if y > 0 and y & (y - 1) == 0 else []
    return [f for f in out if 0 <= f < 1 << n and (XFORMS[name](f, n) * scale + off - v) % (1 << 32) == 0]


def encode_family(f, ops):
    """Words of family F whose operands are OPS (values from parse), or nothing."""
    if len(ops) != len(f["ops"]):
        return []
    words = [f["match"]]
    for (kind, v), spec in zip(ops, f["ops"]):
        if spec[0] == "const":
            if v != spec[1]:
                return []
            continue
        bits = spec[1] if spec[0] == "tab" else ([b for b, _ in spec[2]] if spec[0] == "lin" else spec[2])
        fields = inverse(spec, v, len(bits))
        if not fields:
            return []
        nxt = []
        for w in words:
            for fv in fields[:4]:
                w2, ok = w, True
                for j, b in enumerate(bits):
                    bit = fv >> j & 1
                    if f["mask"] >> b & 1 and (f["match"] >> b & 1) != bit:
                        ok = False
                        break
                    w2 = w2 & ~(1 << b) | bit << b
                if ok:
                    nxt.append(w2)
        words = nxt
    return words


def compare(model, items, show=12):
    bad = 0
    for w, n, text in items:
        got = model.decode(w)
        exp = (n, norm(text)) if n else (0, "?")
        if got[0] != exp[0] or got[1] != exp[1]:
            bad += 1
            if bad <= show:
                print(f"   {w:012x}: oracle {exp[0]} {exp[1]!r}   model {got[0]} {got[1]!r}")
    return bad


MODEL = None


def load_model(path):
    global MODEL
    MODEL = Model(path)


def check_prefix(path):
    a = int(os.path.basename(path)[:4], 16)
    seen = {}
    for line in open(path):
        t, n, text = line.rstrip("\n").split("\t")
        seen[int(t, 16)] = (int(n), text)
    bad, msgs = 0, []
    for t in range(0x10000):
        w = a | t << 16
        n, text = seen.get(t, (0, "?"))
        exp = (n, norm(text))
        got = MODEL.decode(w)
        if got != exp:
            bad += 1
            if len(msgs) < 2:
                msgs.append(f"   {w:012x}: oracle {exp[0]} {exp[1]!r}   model {got[0]} {got[1]!r}")
    return bad, msgs


def check(model, d):
    total = bad = 0
    first = []
    for line in open(os.path.join(d, "first_all.tsv")):
        w, n, text = line.rstrip("\n").split("\t")
        if n in ("0", "2"):                    # 2-byte words, and words that start nothing (zero tail)
            first.append((int(w, 16), int(n), text))
    b = compare(model, first)
    print(f"model: first halfwords (2-byte or nothing): {len(first) - b} / {len(first)} match")
    total, bad = total + len(first), bad + b
    fd = os.path.join(d, "full")
    files = [os.path.join(fd, x) for x in sorted(os.listdir(fd)) if re.fullmatch(r"[0-9a-f]{4}\.tsv", x)]
    from multiprocessing import Pool
    with Pool(initializer=load_model, initargs=(model.path,)) as pool:
        res = pool.map(check_prefix, files)
    nb = sum(b for b, _ in res)
    nw = 0x10000 * len(files)
    shown = 0
    for _, msgs in res:
        for m in msgs:
            if shown < 30:
                print(m)
                shown += 1
    print(f"model: swept prefixes: {nw - nb} / {nw} match")
    total, bad = total + nw, bad + nb
    sb = os.path.join(d, "stage_b.tsv")
    if os.path.exists(sb):
        items = []
        for line in open(sb):
            w, n, text = line.rstrip("\n").split("\t")
            items.append((int(w, 16), int(n), text))
        b = compare(model, items)
        print(f"model: stage-B words: {len(items) - b} / {len(items)} match")
        total, bad = total + len(items), bad + b
    print(f"model: {total - bad} / {total} words match")
    return bad == 0


def random_check(model, count, seed=0x7b0a7):
    from sweep import decode
    rnd = random.Random(seed)
    words = []
    longs = [a for a in range(0x10000) if model.length(a) in (4, 6)]
    for i in range(count):                         # half anywhere, half among the long prefixes
        a = rnd.getrandbits(16) if i % 2 else rnd.choice(longs)
        words.append(a | rnd.getrandbits(32) << 16)
    res = decode([[w & 0xffff, w >> 16 & 0xffff, w >> 32 & 0xffff] for w in words])
    bad = compare(model, [(w, n, t) for w, (n, t) in zip(words, res)], show=20)
    print(f"model: random words: {count - bad} / {count} match")
    return bad == 0


def main():
    model = Model(sys.argv[1])
    ok = True
    args = sys.argv[2:]
    while args:
        opt = args.pop(0)
        if opt == "--check":
            ok &= check(model, args.pop(0))
        elif opt == "--random":
            ok &= random_check(model, int(args.pop(0)))
        else:
            n, t = model.decode(int(opt, 16))
            print(f"{opt}: {n} {t}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
