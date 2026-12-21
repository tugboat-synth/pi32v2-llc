#!/usr/bin/env python3
"""pi32v2: LLVM TableGen and decoder tables from isa.tsv.

    python3 toolchain/pi32v2/llvm/gen_td.py toolchain/pi32v2/isa.tsv toolchain/pi32v2/llvm/PI32V2

Writes, into the target directory:
  PI32V2InstrInfo.td      one instruction per family: fixed bits, operand fields, the text it prints
  PI32V2GenOperands.inc   decoders for the operands that are not plain registers (C++)
  PI32V2GenLength.inc     the length of every first halfword, and the decoder layers to try in order

Families whose encodings overlap go into different decoder layers (DecoderNamespace L0, L1, ...): a
family is placed after every more specific family it overlaps, so the first layer that decodes a word
picks the same family as model.py does.
"""
import json, os, re, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from infer import XFORMS, mimm, render  # noqa: F401  (render documents the shape syntax)

PLACE = re.compile(r"\{L\}|rN\.bX|rN\.X|rP|§d|§|\b(?:r|sr|e|s|q)N\b")


def load(path):
    fams = []
    for line in open(path):
        if line.startswith("#"):
            continue
        n, mask, match, shape, kinds, ops = line.rstrip("\n").split("\t")
        fams.append({"len": int(n), "mask": int(mask, 16), "match": int(match, 16), "shape": shape,
                     "kinds": json.loads(kinds), "ops": json.loads(ops)})
    return fams


def bits_of(o):
    if o[0] == "lin":
        return [b for b, _ in o[2]]
    if o[0] == "tab":
        return o[1]
    return o[2]


def literal(kind, v):
    if kind in ("hex", "hexU", "hexN"):
        h = f"{abs(v):X}" if kind == "hexU" else f"{abs(v):x}"
        return ("-0x" if v < 0 else "0x") + h
    if kind == "dec":
        return str(v)
    if kind.startswith("reg:"):
        return kind[4:] + str(v)
    if kind == "pair":
        return f"r{v + 1}_r{v}"
    if kind == "lane":
        return f"r{v >> 1}.{'hl'[v & 1 ^ 1]}"
    raise ValueError(kind)


def esc(s):
    return s.replace("\\", "\\\\").replace("{", "\\\\{").replace("}", "\\\\}").replace("|", "\\\\|").replace("$", "$$").replace('"', '\\"')


class Gen:
    def __init__(self):
        self.opdefs = {}      # key -> (name, td, c++)

    def operand(self, kind, o, sep):
        """TableGen operand type for one operand; plain registers use register classes."""
        n = len(bits_of(o))
        if kind == "reg:r" and o[0] == "x" and o[1] == "u" and o[3] == 1 and o[4] == 0 and n == 4:
            return "GPR"
        if kind == "pair" and o[0] == "x" and o[1] == "u" and o[3] == 2 and o[4] == 0 and n == 3:
            return "PR"
        if kind == "lane" and o[0] == "x" and o[1] == "u" and o[3] == 1 and o[4] == 0 and n == 5:
            return "LaneOp"
        if kind == "byte" and o[0] == "x" and o[1] == "u" and o[3] == 1 and o[4] == 0 and n == 6:
            return "ByteOp"
        printer = {"hex": "printHex", "hexU": "printHexU", "dec": "printDec", "list": "printList",
                   "mode": "printMode" + ("Sp" if sep == ", " else ""), "reg:r": "",
                   "pair": "", "lane": "printLane", "byte": "printByte"}[kind]
        if o[0] == "tab":
            cases = sorted((int(k), v, c) for k, (c, v) in o[2].items())
            if kind == "hex" and any(c == "hexU" for _, _, c in cases):
                raise SystemExit(f"gen_td: a table mixes upper and lower case: {o}")
            key = ("tab", kind, n, tuple((k, v) for k, v, _ in cases), printer)
        elif o[0] == "lin":
            key = ("lin", kind, n, o[1], tuple(d for _, d in o[2]), printer)
        else:
            key = ("x", kind, n, o[1], o[3], o[4], printer)
        if key not in self.opdefs:
            i = len(self.opdefs)
            name = f"Op{i}"
            self.opdefs[key] = (name, printer)
        return self.opdefs[key][0]

    def cpp(self):
        out = []
        for key, (name, _) in self.opdefs.items():
            body = []
            if key[0] == "tab":
                _, kind, n, cases, _ = key
                body.append("  switch (F) {")
                for k, v in cases:
                    body.append(f"  case {k}: V = {v}LL; break;")
                body.append("  default: GapHit = true; return MCDisassembler::Fail;   // not an instruction")
                body.append("  }")
            elif key[0] == "lin":
                _, kind, n, off, ws, _ = key
                body.append(f"  V = {off}LL;")
                for j, d in enumerate(ws):
                    body.append(f"  if (F >> {j} & 1) V += {d}LL;")
            else:
                _, kind, n, xf, scale, off, _ = key
                expr = {
                    "u": "(int64_t)F",
                    "s": f"(int64_t)SignExtend64(F, {n})",
                    "z": f"(int64_t)(F ? F : (1ULL << {n}))",
                    "bit": "(int64_t)(1ULL << F)",
                    "nbit": "(int64_t)(0xffffffffULL ^ (1ULL << F))",
                    "p1": "(int64_t)F + 1",
                    "p2": "(int64_t)F + 2",
                    "mimm": "(int64_t)modImm(F)",
                    "mimml": "(int64_t)modImm(F)",
                    "nmimm": "(int64_t)(modImm(F) ^ 0xffffffffULL)",
                }[xf]
                body.append(f"  V = ({expr}) * {scale}LL + {off}LL;")
            add = {"reg:r": "  if (V < 0 || V > 15) return MCDisassembler::Fail;\n"
                             "  MI.addOperand(MCOperand::createReg(GPRRegs[V]));",
                   "pair": "  if (V < 0 || V > 14 || V & 1) return MCDisassembler::Fail;\n"
                           "  MI.addOperand(MCOperand::createReg(PRRegs[V / 2]));",
                   "lane": "  MI.addOperand(MCOperand::createReg(GPRRegs[V >> 1 & 15]));\n"
                           "  MI.addOperand(MCOperand::createImm(V & 1));",
                   "byte": "  MI.addOperand(MCOperand::createReg(GPRRegs[V >> 2 & 15]));\n"
                           "  MI.addOperand(MCOperand::createImm(V & 3));"}.get(
                key[1], "  MI.addOperand(MCOperand::createImm(V));")
            out.append(f"static DecodeStatus decode{name}(MCInst &MI, uint64_t F, uint64_t, const MCDisassembler *) {{\n"
                       f"  int64_t V = 0;\n" + "\n".join(body) + "\n" + add + "\n  return MCDisassembler::Success;\n}\n")
        return "\n".join(out)

    def whole(self, i, plan):
        dec = {"GPR": "DecodeGPRRegisterClass", "PR": "DecodePRRegisterClass", "LaneOp": "decodeLane",
               "ByteOp": "decodeByte"}
        lines = [f"static DecodeStatus decodeInst{i}(MCInst &MI, uint64_t W, uint64_t A, const MCDisassembler *D) {{"]
        for t, bits in plan:
            f = " | ".join(f"(W >> {b} & 1) << {j}" for j, b in enumerate(bits))
            lines.append(f"  if ({dec.get(t, 'decode' + t)}(MI, {f}, A, D) == MCDisassembler::Fail) return MCDisassembler::Fail;")
        lines.append("  return MCDisassembler::Success;\n}\n")
        return "\n".join(lines)

    def td_operands(self):
        out = []
        for key, (name, printer) in self.opdefs.items():
            kind = key[1]
            if kind == "reg:r":
                out.append(f'def {name} : RegisterOperand<GPR> {{ let DecoderMethod = "decode{name}"; }}')
            elif kind == "pair":
                out.append(f'def {name} : RegisterOperand<PR> {{ let DecoderMethod = "decode{name}"; }}')
            elif kind in ("lane", "byte"):
                out.append(f'def {name} : PISub<"decode{name}", "{printer}">;')
            else:
                out.append(f'def {name} : PIImm<"decode{name}", "{printer}">;')
        return "\n".join(out)


def layers(fams):
    """Decoder layer of each family: after every more specific family it overlaps."""
    order = sorted(range(len(fams)), key=lambda i: -bin(fams[i]["mask"]).count("1"))   # stable, as model.py
    layer = {}
    placed = {}
    for i in order:
        f = fams[i]
        full = (1 << 8 * f["len"]) - 1
        lv = 0
        for j in placed.get(f["len"], []):
            g = fams[j]
            m = f["mask"] & g["mask"] & full
            if (f["match"] ^ g["match"]) & m == 0:
                lv = max(lv, layer[j] + 1)
        layer[i] = lv
        placed.setdefault(f["len"], []).append(i)
    return layer


def length_table(fams):
    """First halfword -> length of its most specific family (0: none), as ranges."""
    best = {}
    for f in sorted(fams, key=lambda f: -bin(f["mask"]).count("1")):
        am, ab = f["mask"] & 0xffff, f["match"] & 0xffff
        free = [b for b in range(16) if not am >> b & 1]
        for k in range(1 << len(free)):
            a = ab | sum((k >> j & 1) << b for j, b in enumerate(free))
            best.setdefault(a, f["len"])
    lens = [best.get(a, 0) for a in range(0x10000)]
    ranges, start = [], 0
    for a in range(1, 0x10001):
        if a == 0x10000 or lens[a] != lens[start]:
            ranges.append((start, a - 1, lens[start]))
            start = a
    return ranges


def main():
    src, dst = sys.argv[1:3]
    fams = load(src)
    g = Gen()
    layer = layers(fams)
    defs, whole = [], []
    for i, f in enumerate(fams):
        nbits = 8 * f["len"]
        decls, lets, ins = [], [], []
        shape_ops = [(k, o) for k, o in zip(f["kinds"], f["ops"]) if k != "mode"]
        mode_ops = [(k, o) for k, o in zip(f["kinds"], f["ops"]) if k == "mode"]
        it = iter(shape_ops)
        text = []
        pos = 0
        opn = 0

        seen = {}
        plan, used, shared = [], set(), [False]

        def operand(kind, o, sep=","):
            nonlocal opn
            if o[0] == "const":
                return esc(literal(kind, o[1])) if kind != "mode" else None
            key = json.dumps([kind, o])
            if key in seen:                       # the same field printed twice: one operand
                return seen[key]
            name = f"op{opn}"
            seen[key] = "${" + name + "}"
            opn += 1
            t = g.operand(kind, o, sep)
            ins.append(f"{t}:${name}")
            plan.append((t, bits_of(o)))
            decls.append(f"bits<{len(bits_of(o))}> {name};")
            if used & set(bits_of(o)):            # these bits already feed another operand
                shared[0] = True
            else:
                for j, b in enumerate(bits_of(o)):
                    lets.append(f"let Inst{{{b}}} = {name}{{{j}}};")
            used.update(bits_of(o))
            return "${" + name + "}"

        shape = f["shape"]
        mode_m = re.search(r"\(M(, )?\)", shape)
        for m in PLACE.finditer(shape):
            if mode_m and m.start() >= mode_m.start() and m.start() < mode_m.end():
                continue
            text.append(esc(shape[pos:m.start()]))
            kind, o = next(it)
            text.append(operand(kind, o))
            pos = m.end()
        rest = shape[pos:]
        if mode_m:
            k, o = mode_ops[0]
            mstart = mode_m.start() - pos
            if o[0] == "const":
                from infer import MODES
                sep = mode_m[1] or ","
                lit = "(" + sep.join(x for j, x in enumerate(MODES) if o[1] >> j & 1) + ")"
                rest = rest[:mstart] + "\x00" + rest[mstart + len(mode_m[0]):]
                text.append(esc(rest).replace("\x00", esc(lit)))
            else:
                ref = operand(k, o, mode_m[1] or ",")
                text.append(esc(rest[:mstart]) + "(" + ref + ")" + esc(rest[mstart + len(mode_m[0]):]))
        else:
            text.append(esc(rest))
        fixed = [f"let Inst{{{b}}} = {f['match'] >> b & 1};" for b in range(nbits) if f["mask"] >> b & 1]
        if shared[0]:                             # one field, two operands: decode the whole instruction
            fixed.append(f'let DecoderMethod = "decodeInst{i}";')
            whole.append(g.whole(i, plan))
        defs.append(
            f"// {f['shape']}\n"
            f"def P{f["len"]}_{i} : PIInst{f["len"]}<\"L{layer[i]}\", (outs), (ins {', '.join(ins)}), \"{''.join(text)}\"> {{\n  "
            + "\n  ".join(decls + lets + fixed) + "\n}\n")
    os.makedirs(dst, exist_ok=True)
    nl = max(layer.values()) + 1
    with open(os.path.join(dst, "PI32V2InstrInfo.td"), "w") as out:
        out.write("// Generated by toolchain/pi32v2/llvm/gen_td.py from isa.tsv. Do not edit.\n\n")
        out.write(g.td_operands() + "\n\n")
        out.write("\n".join(defs))
    with open(os.path.join(dst, "PI32V2GenOperands.inc"), "w") as out:
        out.write("// Generated by toolchain/pi32v2/llvm/gen_td.py from isa.tsv. Do not edit.\n\n")
        out.write(g.cpp())
        out.write("\n" + "\n".join(whole))
    sizes = sorted({f["len"] for f in fams})
    present = {(f["len"], layer[i]) for i, f in enumerate(fams)}
    with open(os.path.join(dst, "PI32V2GenLength.inc"), "w") as out:
        out.write("// Generated by toolchain/pi32v2/llvm/gen_td.py from isa.tsv. Do not edit.\n\n")
        out.write("static const struct { uint16_t Lo, Hi; uint8_t Len; } LengthRanges[] = {\n")
        for lo, hi, n in length_table(fams):
            out.write(f"  {{0x{lo:04x}, 0x{hi:04x}, {n}}},\n")
        out.write("};\n\n")
        for n in sizes:
            tabs = [f"DecoderTableL{k}{8 * n}" for k in range(nl) if (n, k) in present]
            out.write(f"static const uint8_t *const Tables{n}[] = {{{', '.join(tabs)}}};\n")
    nops = len(g.opdefs)
    print(f"gen_td: {len(fams)} instructions, {nops} operand types, {nl} decoder layers -> {dst}")


if __name__ == "__main__":
    main()
