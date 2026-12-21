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
        self.opdefs = {}      # key -> (name, printer)
        self.fixups = []      # (operand name, bits, instruction length, pc-relative)

    def operand(self, kind, o, sep, role=None, ilen=0):
        """TableGen operand type for one operand; plain registers use register classes."""
        n = len(bits_of(o))
        if kind == "reg:r" and o[0] == "x" and o[1] == "u" and o[3] == 1 and o[4] == 0 and n == 4:
            return "GPR"
        if kind == "pair" and o[0] == "x" and o[1] == "u" and o[3] == 2 and o[4] == 0 and n == 3:
            return "PRop"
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
        if role:                                  # symbols allowed: a fixup per bit layout
            key = key + (role, tuple(bits_of(o)), ilen)
        if key not in self.opdefs:
            i = len(self.opdefs)
            name = f"Op{i}"
            self.opdefs[key] = (name, printer)
            if role:
                self.fixups.append((name, bits_of(o), ilen, role == "pcrel"))
        return self.opdefs[key][0]

    def fixup_index(self, name):
        return next(i for i, f in enumerate(self.fixups) if f[0] == name)

    def inverse(self):
        """C++: field value F from operand value V, per operand type (false: not encodable)."""
        out = []
        for key, (name, _) in self.opdefs.items():
            body = []
            if key[0] == "tab":
                n, cases = key[2], key[3]
                if key[1] in ("hex", "hexU", "dec"):     # a number (not a list or modes)
                    body.append("  if (V >= (1LL << 31) && V < (1LL << 32)) V -= 1LL << 32;   // 0xffffffff is -1")
                body.append("  switch (V) {")
                done = set()
                for k, v in cases:
                    if v not in done:
                        done.add(v)
                        body.append(f"  case {v}LL: F = {k}; return true;")
                body.append("  default: return false;\n  }")
            elif key[0] == "lin":
                n, off, ws = key[2], key[3], key[4]
                body.append(f"  static const int64_t W[] = {{{', '.join(f'{d}LL' for d in ws)}}};")
                body.append(f"  for (uint64_t K = 0; K < (1ULL << {n}); ++K) {{")
                body.append(f"    int64_t X = {off}LL;")
                body.append(f"    for (unsigned J = 0; J < {n}; ++J) if (K >> J & 1) X += W[J];")
                body.append("    if (X == V) { F = K; return true; }\n  }\n  return false;")
            else:
                n, xf, scale, off = key[2], key[3], key[4], key[5]
                if xf in ("bit", "nbit", "mimm", "mimml", "nmimm") or (xf == "u" and n == 32):
                    body.append("  if (V < 0 && V >= -(1LL << 32)) V += 1LL << 32;   // 32-bit values: -1 is 0xffffffff")
                elif xf == "s":
                    body.append("  if (V >= (1LL << 31) && V < (1LL << 32)) V -= 1LL << 32;   // 0xffffffff is -1")
                body.append(f"  int64_t X = V - ({off}LL);")
                body.append(f"  if (X % {scale}) return false;")
                body.append(f"  X /= {scale};")
                body.append({
                    "u": f"  if (X < 0 || X >= (1LL << {n})) return false;\n  F = X; return true;",
                    "s": f"  if (X < -(1LL << {n - 1}) || X >= (1LL << {n - 1})) return false;\n"
                         f"  F = uint64_t(X) & ((1ULL << {n}) - 1); return true;",
                    "z": f"  if (X == (1LL << {n})) {{ F = 0; return true; }}\n"
                         f"  if (X < 1 || X >= (1LL << {n})) return false;\n  F = X; return true;",
                    "p1": f"  X -= 1;\n  if (X < 0 || X >= (1LL << {n})) return false;\n  F = X; return true;",
                    "p2": f"  X -= 2;\n  if (X < 0 || X >= (1LL << {n})) return false;\n  F = X; return true;",
                    "bit": f"  if (X <= 0 || (X & (X - 1))) return false;\n  F = Log2_64(X);\n  return F < (1ULL << {n});",
                    "nbit": f"  X ^= 0xffffffffLL;\n  if (X <= 0 || (X & (X - 1))) return false;\n"
                            f"  F = Log2_64(X);\n  return F < (1ULL << {n});",
                    "mimm": "  return invModImm(uint32_t(X), F);",
                    "mimml": "  return invModImm(uint32_t(X), F);",
                    "nmimm": "  return invModImm(uint32_t(X) ^ 0xffffffffu, F);",
                }[xf])
            out.append(f"[[maybe_unused]] static bool inv{name}(int64_t V, uint64_t &F) {{\n" + "\n".join(body) + "\n}\n")
        return "\n".join(out)

    def encoders(self):
        """C++ member functions of the code emitter, one per operand type."""
        out = []
        for key, (name, _) in self.opdefs.items():
            kind = key[1]
            val = {"reg:r": "int64_t V = Ctx.getRegisterInfo()->getEncodingValue(MO.getReg());",
                   "pair": "int64_t V = Ctx.getRegisterInfo()->getEncodingValue(MO.getReg());",
                   "lane": "int64_t V = Ctx.getRegisterInfo()->getEncodingValue(MO.getReg()) * 2 + MI.getOperand(OpNo + 1).getImm();",
                   "byte": "int64_t V = Ctx.getRegisterInfo()->getEncodingValue(MO.getReg()) * 4 + MI.getOperand(OpNo + 1).getImm();",
                   }.get(kind, "int64_t V = MO.getImm();")
            fix = ""
            if any(f[0] == name for f in self.fixups):
                k = self.fixup_index(name)
                pc = "true" if self.fixups[k][3] else "false"
                fix = (f"  if (MO.isExpr()) {{\n"
                       f"    Fixups.push_back(MCFixup::create(0, MO.getExpr(), MCFixupKind(FirstTargetFixupKind + {k}), {pc}));\n"
                       f"    return 0;\n  }}\n")
            out.append(f"uint64_t enc{name}(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &Fixups,\n"
                       f"                  const MCSubtargetInfo &STI) const {{\n"
                       f"  const MCOperand &MO = MI.getOperand(OpNo);\n{fix}  {val}\n"
                       f"  uint64_t F = 0;\n  if (!inv{name}(V, F))\n"
                       f"    Ctx.reportError(SMLoc(), \"pi32v2: value \" + Twine(V) + \" does not fit {name}\");\n"
                       f"  return F;\n}}\n")
        return "\n".join(out)

    def forward(self):
        """C++: operand value V from field F, per operand type (false: no such value)."""
        out = ["[[maybe_unused]] static bool valGPR(uint64_t F, int64_t &V) { V = F; return true; }",
               "[[maybe_unused]] static bool valPR(uint64_t F, int64_t &V) { V = 2 * F; return true; }",
               "[[maybe_unused]] static bool valPlain(uint64_t F, int64_t &V) { V = F; return true; }"]
        for key, (name, _) in self.opdefs.items():
            body = []
            if key[0] == "tab":
                body.append("  switch (F) {")
                for k, v in key[3]:
                    body.append(f"  case {k}: V = {v}LL; return true;")
                body.append("  default: return false;\n  }")
            elif key[0] == "lin":
                body.append(f"  V = {key[3]}LL;")
                for j, d in enumerate(key[4]):
                    body.append(f"  if (F >> {j} & 1) V += {d}LL;")
                body.append("  return true;")
            else:
                n, xf, scale, off = key[2], key[3], key[4], key[5]
                expr = {"u": "(int64_t)F", "s": f"(int64_t)SignExtend64(F, {n})",
                        "z": f"(int64_t)(F ? F : (1ULL << {n}))", "bit": "(int64_t)(1ULL << F)",
                        "nbit": "(int64_t)(0xffffffffULL ^ (1ULL << F))", "p1": "(int64_t)F + 1",
                        "p2": "(int64_t)F + 2", "mimm": "(int64_t)modImm(F)", "mimml": "(int64_t)modImm(F)",
                        "nmimm": "(int64_t)(modImm(F) ^ 0xffffffffULL)"}[xf]
                body.append(f"  V = ({expr}) * {scale}LL + {off}LL;\n  return true;")
            out.append(f"[[maybe_unused]] static bool val{name}(uint64_t F, int64_t &V) {{\n" + "\n".join(body) + "\n}")
        return "\n".join(out) + "\n"

    def fixup_table(self):
        out = ["struct PIFixup { const char *Name; uint8_t Len; bool PCRel; bool (*Inv)(int64_t, uint64_t &);",
               "                 uint8_t NBits; uint8_t Bits[48]; };",
               f"static constexpr unsigned NumPIFixups = {len(self.fixups)};",
               "[[maybe_unused]] static const PIFixup PIFixups[] = {"]
        for i, (name, bits, ilen, pc) in enumerate(self.fixups):
            out.append(f'  {{"fixup_pi32v2_{i}", {ilen}, {"true" if pc else "false"}, inv{name}, {len(bits)}, '
                       f'{{{", ".join(map(str, bits))}}}}},')
        out.append("};")
        return "\n".join(out)

    def cpp(self):
        out = []
        for key, (name, _) in self.opdefs.items():
            body = []
            if key[0] == "tab":
                _, kind, n, cases = key[:4]
                body.append("  switch (F) {")
                for k, v in cases:
                    body.append(f"  case {k}: V = {v}LL; break;")
                body.append("  default: GapHit = true; return MCDisassembler::Fail;   // not an instruction")
                body.append("  }")
            elif key[0] == "lin":
                _, kind, n, off, ws = key[:5]
                body.append(f"  V = {off}LL;")
                for j, d in enumerate(ws):
                    body.append(f"  if (F >> {j} & 1) V += {d}LL;")
            else:
                _, kind, n, xf, scale, off = key[:6]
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
        dec = {"GPR": "DecodeGPRRegisterClass", "PRop": "DecodePRRegisterClass", "LaneOp": "decodeLane",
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
            enc = f'let EncoderMethod = "enc{name}";'
            if kind == "reg:r":
                out.append(f'def {name} : RegisterOperand<GPR> {{ let DecoderMethod = "decode{name}"; {enc} }}')
            elif kind == "pair":
                out.append(f'def {name} : RegisterOperand<PR> {{ let DecoderMethod = "decode{name}"; {enc} }}')
            elif kind in ("lane", "byte"):
                out.append(f'def {name} : PISub<"decode{name}", "{printer}"> {{ {enc} }}')
            else:
                out.append(f'def {name} : PIImm<"decode{name}", "{printer}"> {{ {enc} }}')
        return "\n".join(out)


def asm_key(shape):
    """The assembler's lookup key: the shape without spaces, every number one placeholder (\\x01)."""
    return re.sub(r"\s+", "", shape.replace("§d", "§").replace("(M, )", "(M)")).replace("§", "\x01")


def c_str(s):
    return '"' + "".join(c if 32 <= ord(c) < 127 and c not in '"\\?' else f"\\x{ord(c):02x}\"\"" for c in s) + '"'


def asm_table(asm):
    """C++: what the assembler needs per instruction, sorted by key, then length, then
    the order JieLi's assembler prefers among families of one shape (prefer.tsv), then match.
    Act kinds: 0 a constant the value must equal; 1 GPR; 2 pair; 3 lane; 4 byte;
    5 immediate; 6 the same value as parsed value Ref."""
    asm = sorted(asm, key=lambda a: (a[0].encode(), a[1], a[2]))
    acts_out, ents = [], []
    for key, n, match, opc, acts, it in asm:
        first = len(acts_out)
        for a in acts:
            if a[0] == "C":
                acts_out.append(f"{{0, {a[1]}LL, nullptr, -1, 0}}")
            elif a[0] == "D":
                acts_out.append(f"{{6, 0, nullptr, -1, {a[1]}}}")
            else:
                _, t, kind, fix = a
                k = {"reg:r": 1, "pair": 2, "lane": 3, "byte": 4}.get(kind, 5)
                inv = "nullptr" if t in ("GPR", "PRop", "LaneOp", "ByteOp") else f"inv{t}"
                acts_out.append(f"{{{k}, 0, {inv}, {fix}, 0}}")
        ents.append(f"  {{{c_str(key)}, PI32V2::{opc}, {n}, {'true' if it else 'false'}, {first}, {len(acts)}}},")
    return ("struct PIAct { uint8_t K; int64_t Const; bool (*Inv)(int64_t, uint64_t &); int8_t Fix; int16_t Ref; };\n"
            ""
            "[[maybe_unused]] static const PIAct PIActs[] = {\n  " + ",\n  ".join(acts_out) + "\n};\n"
            f"[[maybe_unused]] static constexpr unsigned NumPIEntries = {len(ents)};\n"
            "[[maybe_unused]] static const PIEntry PIEntries[] = {\n" + "\n".join(ents) + "\n};\n")


def shared_encoder(items):
    """C++: the operands TableGen skipped (their bits feed an earlier operand too) are
    written here, over the shared bits; each operand that owned those bits must still
    read back as its value (a table may hold a value twice, and the other key may be
    the one whose shared bit fits)."""
    enc = {"GPR": "reg(MI, {i})", "PRop": "encPR(MI, {i}, Fixups, STI)",
           "LaneOp": "encLane(MI, {i}, Fixups, STI)", "ByteOp": "encByte(MI, {i}, Fixups, STI)"}
    val = {"reg:r": "reg(MI, {i})", "pair": "reg(MI, {i})",
           "lane": "reg(MI, {i}) * 2 + MI.getOperand({j}).getImm()",
           "byte": "reg(MI, {i}) * 4 + MI.getOperand({j}).getImm()"}
    fwd = {"GPR": "valGPR", "PRop": "valPR", "LaneOp": "valPlain", "ByteOp": "valPlain"}
    out = ["void encodeShared(const MCInst &MI, uint64_t &Bits, SmallVectorImpl<MCFixup> &Fixups,",
           "                  const MCSubtargetInfo &STI) const {",
           "  uint64_t F;",
           "  int64_t V;",
           "  switch (MI.getOpcode()) {",
           "  default: return;"]
    for name, skipped in items:
        out.append(f"  case PI32V2::{name}:")
        for idx, t, bits, owners in skipped:
            call = enc.get(t, f"enc{t}(MI, {idx}, Fixups, STI)").format(i=idx)
            out.append(f"    F = {call};")
            for j, b in enumerate(bits):
                out.append(f"    Bits = (Bits & ~(1ULL << {b})) | (F >> {j} & 1) << {b};")
            for oi, ot, obits, okind in owners:
                get = " | ".join(f"(Bits >> {b} & 1) << {j}" for j, b in enumerate(obits))
                v = val.get(okind, "MI.getOperand({i}).isImm() ? MI.getOperand({i}).getImm() : V").format(i=oi, j=oi + 1)
                out.append(f"    if (!{fwd.get(ot, 'val' + ot)}({get}, V) || !sameValue(V, {v})) mismatch(MI);")
        out.append("    return;")
    out += ["  }", "}"]
    return "\n".join(out) + "\n"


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
    from model import fills, preferences
    fill = fills(fams)
    prefer = preferences()
    defs, whole, sharedenc, asm = [], [], [], []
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
        skipped, mi = [], [0]                     # operands TableGen cannot place: (MI index, type, bits, owners)
        placed = []                               # operands it places: (MI index, type, bits, kind)
        acts, seen_at = [], {}                    # how the assembler builds operands, per parsed value

        def operand(kind, o, sep=",", role=None):
            nonlocal opn
            if o[0] == "const":
                acts.append(("C", o[1]))
                return esc(literal(kind, o[1])) if kind != "mode" else None
            key = json.dumps([kind, o])
            if key in seen:                       # the same field printed twice: one operand
                acts.append(("D", seen_at[key]))
                return seen[key]
            seen_at[key] = len(acts)
            name = f"op{opn}"
            seen[key] = "${" + name + "}"
            opn += 1
            t = g.operand(kind, o, sep, role, f["len"])
            acts.append(("N", t, kind, g.fixup_index(t) if role else -1))
            ins.append(f"{t}:${name}")
            plan.append((t, bits_of(o)))
            decls.append(f"bits<{len(bits_of(o))}> {name};")
            idx = mi[0]
            mi[0] += 2 if kind in ("lane", "byte") else 1
            if used & set(bits_of(o)):            # these bits already feed another operand
                shared[0] = True
                owners = [p for p in placed if set(p[2]) & set(bits_of(o))]
                skipped.append((idx, t, bits_of(o), owners))
            else:
                placed.append((idx, t, bits_of(o), kind))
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
            before = shape[:m.start()]
            role = None
            if m[0] == "§" and re.search(r"\b(goto|call)\s*$", before):
                role = "pcrel"                    # a branch target: label + fixup
            elif m[0] == "§" and o[0] == "x" and o[1] in ("u", "s") and len(o[2]) == 32:
                role = "abs32"                    # a 32-bit immediate: symbol + fixup
            text.append(operand(kind, o, role=role))
            pos = m.end()
        rest = shape[pos:]
        if mode_m:
            k, o = mode_ops[0]
            mstart = mode_m.start() - pos
            if o[0] == "const":
                acts.append(("C", o[1]))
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
            sharedenc.append((f"P{f['len']}_{i}", skipped))
        asm.append((asm_key(f["shape"]), f["len"], (prefer.get((f["len"], f["match"]), 0), f["match"]),
                    f"P{f['len']}_{i}", acts,
                    f["shape"].rstrip().endswith("{")))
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
    hdr = "// Generated by toolchain/pi32v2/llvm/gen_td.py from isa.tsv. Do not edit.\n\n"
    with open(os.path.join(dst, "MCTargetDesc", "PI32V2GenInverse.inc"), "w") as out:
        out.write(hdr + g.inverse() + "\n" + g.forward() + "\n" + g.fixup_table() + "\n")
    with open(os.path.join(dst, "MCTargetDesc", "PI32V2GenEncoders.inc"), "w") as out:
        out.write(hdr + g.encoders() + "\n" + shared_encoder(sharedenc))
        out.write("\n// Don't-care bits set so the word is not taken for a more specific instruction.\n"
                  "static uint64_t fillBits(unsigned Opc) {\n  switch (Opc) {\n")
        for i, f in enumerate(fams):
            if fill[i]:
                out.write(f"  case PI32V2::P{f['len']}_{i}: return 0x{fill[i]:x}ULL;\n")
        out.write("  default: return 0;\n  }\n}\n")
    with open(os.path.join(dst, "MCTargetDesc", "PI32V2GenAsmTable.inc"), "w") as out:
        out.write(hdr + asm_table(asm))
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
    print(f"gen_td: {len(fams)} instructions, {nops} operand types, {len(g.fixups)} fixup kinds, "
          f"{nl} decoder layers -> {dst}")


if __name__ == "__main__":
    main()
