//===-- PI32V2CodeGen.td - pi32v2 instructions for the code generator -----===//
//
// The code generator does not pick encodings. Its instructions are templates of
// pi32v2 assembly ("$rd = $rs + $rt"); when one is emitted it is printed and the
// line goes through the assembler's own matcher (PI32V2AsmTable), which takes
// the shortest instruction that holds the values, as JieLi's assembler does.
// So these are all pseudos, and the generated families (PI32V2InstrInfo.td)
// are what ends up in the object.
//
//===----------------------------------------------------------------------===//

//===----------------------------------------------------------------------===//
// Target nodes
//===----------------------------------------------------------------------===//

def SDT_PICallSeqStart : SDCallSeqStart<[SDTCisVT<0, i32>, SDTCisVT<1, i32>]>;
def SDT_PICallSeqEnd   : SDCallSeqEnd<[SDTCisVT<0, i32>, SDTCisVT<1, i32>]>;
def SDT_PICall         : SDTypeProfile<0, -1, [SDTCisVT<0, i32>]>;
def SDT_PIBrCC         : SDTypeProfile<0, 4, [SDTCisVT<0, OtherVT>, SDTCisVT<1, i32>,
                                              SDTCisSameAs<1, 2>, SDTCisVT<3, i32>]>;
def SDT_PISelectCC     : SDTypeProfile<1, 5, [SDTCisSameAs<0, 4>, SDTCisSameAs<4, 5>,
                                              SDTCisVT<1, i32>, SDTCisSameAs<1, 2>,
                                              SDTCisVT<3, i32>]>;

def PIcallseq_start : SDNode<"ISD::CALLSEQ_START", SDT_PICallSeqStart,
                             [SDNPHasChain, SDNPOutGlue]>;
def PIcallseq_end   : SDNode<"ISD::CALLSEQ_END", SDT_PICallSeqEnd,
                             [SDNPHasChain, SDNPOptInGlue, SDNPOutGlue]>;
// (callee, argument registers..., regmask)
def PIcall    : SDNode<"PI32V2ISD::CALL", SDT_PICall,
                       [SDNPHasChain, SDNPOptInGlue, SDNPOutGlue, SDNPVariadic]>;
def PItail    : SDNode<"PI32V2ISD::TAIL", SDT_PICall,
                       [SDNPHasChain, SDNPOptInGlue, SDNPVariadic]>;
def PIret     : SDNode<"PI32V2ISD::RET_GLUE", SDTNone,
                       [SDNPHasChain, SDNPOptInGlue, SDNPVariadic]>;
// (dest, lhs, rhs, condition)
def PIbrcc    : SDNode<"PI32V2ISD::BR_CC", SDT_PIBrCC, [SDNPHasChain]>;
// (lhs, rhs, condition, true value, false value)
def PIselectcc : SDNode<"PI32V2ISD::SELECT_CC", SDT_PISelectCC>;
// A symbol's address as a value.
def PIwrapper : SDNode<"PI32V2ISD::WRAPPER", SDTIntUnaryOp>;

//===----------------------------------------------------------------------===//
// Operands
//===----------------------------------------------------------------------===//

def pimm : Operand<i32> { let PrintMethod = "printDec"; }
def psym : Operand<i32>;                      // a symbol (printOperand prints the expression)
def pbrtarget : Operand<OtherVT>;
def pcall : Operand<i32>;

// Register lists for push / pop: bit i = ri, bit 16 pc, bit 28 rets (as printList reads them).
def plist : Operand<i32> { let PrintMethod = "printList"; }

// A condition (PI32V2CC in PI32V2MCTargetDesc.h): ${cc:if} prints "if" or "ifs",
// ${cc:op} the operator.
def pcond : Operand<i32> { let PrintMethod = "printCond"; }

// base + offset; the base is a register, sp, or a frame index until frames are laid out.
def pmem : Operand<i32> {
  let PrintMethod = "printMem";
  let MIOperandInfo = (ops GPRSP, i32imm);
}
def addr : ComplexPattern<iPTR, 2, "selectAddr", [frameindex]> { let WantsParent = true; }
def faddr : ComplexPattern<iPTR, 2, "selectFrameAddr", [frameindex], []>;

//===----------------------------------------------------------------------===//
// Instruction classes
//===----------------------------------------------------------------------===//

class PIC<dag outs, dag ins, string asm, list<dag> pat = []> : Instruction {
  let Namespace = "PI32V2";
  let OutOperandList = outs;
  let InOperandList = ins;
  let AsmString = asm;
  let Pattern = pat;
  let isPseudo = 1;
  let isCodeGenOnly = 1;
  let Size = 6;                               // the longest pi32v2 instruction
  let hasSideEffects = 0;
  let mayLoad = 0;
  let mayStore = 0;
}

// Fits(imm, "template with $imm") is checked by the selector against the assembler's
// table (PI32V2DAGToDAGISel::fits); the leaves name the template to try.
class PIImmLeaf<string tmpl> : PatLeaf<(imm), [{ return fits(N, "}] # tmpl # [{"); }]>;

def immAdd  : PIImmLeaf<"r8 = r9 + $">;
def immAnd  : PIImmLeaf<"r8 = r9 & $">;
def immOr   : PIImmLeaf<"r8 = r9 | $">;
def immXor  : PIImmLeaf<"r8 = r9 ^ $">;
def immRSub : PIImmLeaf<"r8 = $ - r9">;
def immMul  : PIImmLeaf<"r8 = r9 * $">;
def immSh   : PatLeaf<(imm), [{ int64_t V = cast<ConstantSDNode>(N)->getSExtValue(); return V >= 0 && V < 32; }]>;

//===----------------------------------------------------------------------===//
// Moves, constants, addresses
//===----------------------------------------------------------------------===//

let isMoveReg = 1 in
def MOVr : PIC<(outs GPR:$rd), (ins GPR:$rs), "$rd = $rs">;
let isReMaterializable = 1, isAsCheapAsAMove = 1, isMoveImm = 1 in
def MOVi : PIC<(outs GPR:$rd), (ins pimm:$imm), "$rd = $imm", [(set GPR:$rd, imm:$imm)]>;
let isReMaterializable = 1, isAsCheapAsAMove = 1 in
def MOVsym : PIC<(outs GPR:$rd), (ins psym:$sym), "$rd = $sym">;
def : Pat<(PIwrapper tglobaladdr:$g), (MOVsym tglobaladdr:$g)>;
def : Pat<(PIwrapper texternalsym:$g), (MOVsym texternalsym:$g)>;
def : Pat<(PIwrapper tblockaddress:$g), (MOVsym tblockaddress:$g)>;
def : Pat<(PIwrapper tjumptable:$g), (MOVsym tjumptable:$g)>;
def : Pat<(PIwrapper tconstpool:$g), (MOVsym tconstpool:$g)>;

// sp / r7 + offset (frame addresses).
let isReMaterializable = 1 in
def LEA : PIC<(outs GPR:$rd), (ins pmem:$a), "$rd = ${a:lea}", [(set GPR:$rd, faddr:$a)]>;

// Copies to and from sp (dynamic allocation, stack save / restore).
def MOVfromSP : PIC<(outs GPR:$rd), (ins), "$rd = sp"> { let Uses = [SP]; }
def MOVtoSP   : PIC<(outs), (ins GPR:$rs), "sp = $rs"> { let Defs = [SP]; }
def MOVfromRETS : PIC<(outs GPR:$rd), (ins), "$rd = rets"> { let Uses = [RETS]; }

//===----------------------------------------------------------------------===//
// Arithmetic and logic
//===----------------------------------------------------------------------===//

multiclass BinRR<string op, SDNode node, bit comm = 0> {
  let isCommutable = comm in
  def rr : PIC<(outs GPR:$rd), (ins GPR:$a, GPR:$b), "$rd = $a " # op # " $b",
               [(set GPR:$rd, (node GPR:$a, GPR:$b))]>;
}
multiclass BinRI<string op, SDNode node, PatLeaf leaf> {
  def ri : PIC<(outs GPR:$rd), (ins GPR:$a, pimm:$b), "$rd = $a " # op # " $b",
               [(set GPR:$rd, (node GPR:$a, (i32 leaf:$b)))]>;
}

defm ADD : BinRR<"+", add, 1>, BinRI<"+", add, immAdd>;
defm SUB : BinRR<"-", sub>;
defm AND : BinRR<"&", and, 1>, BinRI<"&", and, immAnd>;
defm OR  : BinRR<"|", or, 1>, BinRI<"|", or, immOr>;
defm XOR : BinRR<"^", xor, 1>, BinRI<"^", xor, immXor>;
defm MUL : BinRR<"*", mul, 1>, BinRI<"*", mul, immMul>;
defm SHL : BinRR<"<<", shl>, BinRI<"<<", shl, immSh>;
defm SRL : BinRR<">>", srl>, BinRI<">>", srl, immSh>;
defm SRA : BinRR<">>>", sra>, BinRI<">>>", sra, immSh>;

def RSUBri : PIC<(outs GPR:$rd), (ins pimm:$a, GPR:$b), "$rd = $a - $b",
                 [(set GPR:$rd, (sub immRSub:$a, GPR:$b))]>;
def NOT : PIC<(outs GPRL:$rd), (ins GPRL:$a), "$rd = ~$a", [(set GPRL:$rd, (not GPRL:$a))]>;   // r0..r7 only
def CLZ : PIC<(outs GPR:$rd), (ins GPR:$a), "$rd = clz($a)", [(set GPR:$rd, (ctlz GPR:$a))]>;
def REV8 : PIC<(outs GPR:$rd), (ins GPR:$a), "$rd = rev8($a)", [(set GPR:$rd, (bswap GPR:$a))]>;

def SDIV : PIC<(outs GPR:$rd), (ins GPR:$a, GPR:$b), "$rd = $a / $b (s)",
               [(set GPR:$rd, (sdiv GPR:$a, GPR:$b))]>;
def UDIV : PIC<(outs GPR:$rd), (ins GPR:$a, GPR:$b), "$rd = $a / $b (u)",
               [(set GPR:$rd, (udiv GPR:$a, GPR:$b))]>;

// Extensions within a register: 2-byte forms, r0-r7 only.
def SEXTB : PIC<(outs GPRL:$rd), (ins GPRL:$a), "$rd = $a.b0 (s)",
                [(set GPRL:$rd, (sext_inreg GPRL:$a, i8))]>;
def ZEXTB : PIC<(outs GPRL:$rd), (ins GPRL:$a), "$rd = $a.b0 (u)",
                [(set GPRL:$rd, (and GPRL:$a, 255))]>;
def SEXTH : PIC<(outs GPRL:$rd), (ins GPRL:$a), "$rd = $a.l (s)",
                [(set GPRL:$rd, (sext_inreg GPRL:$a, i16))]>;
def ZEXTH : PIC<(outs GPRL:$rd), (ins GPRL:$a), "$rd = $a.l (u)",
                [(set GPRL:$rd, (and GPRL:$a, 65535))]>;

//===----------------------------------------------------------------------===//
// Loads and stores
//===----------------------------------------------------------------------===//

let mayLoad = 1 in {
def LDW  : PIC<(outs GPR:$rd), (ins pmem:$a), "$rd = [$a]", [(set GPR:$rd, (load addr:$a))]>;
def LDBu : PIC<(outs GPR:$rd), (ins pmem:$a), "$rd = b[$a] (u)", [(set GPR:$rd, (zextloadi8 addr:$a))]>;
def LDBs : PIC<(outs GPR:$rd), (ins pmem:$a), "$rd = b[$a] (s)", [(set GPR:$rd, (sextloadi8 addr:$a))]>;
def LDHu : PIC<(outs GPR:$rd), (ins pmem:$a), "$rd = h[$a] (u)", [(set GPR:$rd, (zextloadi16 addr:$a))]>;
def LDHs : PIC<(outs GPR:$rd), (ins pmem:$a), "$rd = h[$a] (s)", [(set GPR:$rd, (sextloadi16 addr:$a))]>;
}
def : Pat<(extloadi8 addr:$a), (LDBu addr:$a)>;
// Aligned loads and stores are atomic on one core; read-modify-write goes to __sync_*_4.
def : Pat<(i32 (atomic_load_32 addr:$a)), (LDW addr:$a)>;
def : Pat<(i32 (atomic_load_zext_8 addr:$a)), (LDBu addr:$a)>;
def : Pat<(i32 (atomic_load_zext_16 addr:$a)), (LDHu addr:$a)>;
def : Pat<(i32 (atomic_load_8 addr:$a)), (LDBu addr:$a)>;
def : Pat<(i32 (atomic_load_16 addr:$a)), (LDHu addr:$a)>;
def : Pat<(extloadi16 addr:$a), (LDHu addr:$a)>;

let mayStore = 1 in {
def STW : PIC<(outs), (ins GPR:$rs, pmem:$a), "[$a] = $rs", [(store GPR:$rs, addr:$a)]>;
def STB : PIC<(outs), (ins GPR:$rs, pmem:$a), "b[$a] = $rs", [(truncstorei8 GPR:$rs, addr:$a)]>;
def STH : PIC<(outs), (ins GPR:$rs, pmem:$a), "h[$a] = $rs", [(truncstorei16 GPR:$rs, addr:$a)]>;
}

def : Pat<(atomic_store_32 GPR:$v, addr:$a), (STW GPR:$v, addr:$a)>;
def : Pat<(atomic_store_16 GPR:$v, addr:$a), (STH GPR:$v, addr:$a)>;
def : Pat<(atomic_store_8 GPR:$v, addr:$a), (STB GPR:$v, addr:$a)>;

//===----------------------------------------------------------------------===//
// Branches, calls, returns
//===----------------------------------------------------------------------===//

let isBranch = 1, isTerminator = 1 in {
let isBarrier = 1 in
def GOTO : PIC<(outs), (ins pbrtarget:$dst), "goto $dst", [(br bb:$dst)]>;
def BCC  : PIC<(outs), (ins pcond:$cc, GPR:$a, GPR:$b, pbrtarget:$dst),
               "${cc:if} ($a ${cc:op} $b) goto $dst",
               [(PIbrcc bb:$dst, GPR:$a, GPR:$b, timm:$cc)]>;
def BCCi : PIC<(outs), (ins pcond:$cc, GPR:$a, pimm:$b, pbrtarget:$dst),
               "${cc:if} ($a ${cc:op} $b) goto $dst",
               [(PIbrcc bb:$dst, GPR:$a, (i32 timm:$b), timm:$cc)]>;
}
let isBranch = 1, isTerminator = 1, isBarrier = 1, isIndirectBranch = 1 in
def GOTOr : PIC<(outs), (ins GPR:$rs), "goto $rs", [(brind GPR:$rs)]>;

// A select: a branch around a move, made by the custom inserter.
let usesCustomInserter = 1 in
def SELECT : PIC<(outs GPR:$rd), (ins GPR:$a, GPR:$b, pcond:$cc, GPR:$t, GPR:$f), "",
                 [(set GPR:$rd, (PIselectcc GPR:$a, GPR:$b, timm:$cc, GPR:$t, GPR:$f))]>;

let isCall = 1, Defs = [R0, R1, R2, R3, RETS], Uses = [SP] in {
def CALL  : PIC<(outs), (ins pcall:$dst, variable_ops), "call $dst">;
def CALLr : PIC<(outs), (ins GPR:$rs, variable_ops), "call $rs", [(PIcall GPR:$rs)]>;
}
def : Pat<(PIcall tglobaladdr:$f), (CALL tglobaladdr:$f)>;
def : Pat<(PIcall texternalsym:$f), (CALL texternalsym:$f)>;

// A tail call: the epilogue goes before it ("{rets, r5, r4} = [sp++]", then "goto f").
let isCall = 1, isTerminator = 1, isReturn = 1, isBarrier = 1, Uses = [SP] in
def TAILCALL : PIC<(outs), (ins pcall:$dst, variable_ops), "goto $dst">;
def : Pat<(PItail tglobaladdr:$f), (TAILCALL tglobaladdr:$f)>;
def : Pat<(PItail texternalsym:$f), (TAILCALL texternalsym:$f)>;

// Return; the epilogue may turn it into a pop of pc.
let isReturn = 1, isTerminator = 1, isBarrier = 1 in {
def RTS : PIC<(outs), (ins), "rts", [(PIret)]>;
// {pc, saved registers} = [sp++]
def POPRET : PIC<(outs), (ins plist:$l), "$l = [sp++]"> { let mayLoad = 1; let Defs = [SP]; let Uses = [SP]; }
}

//===----------------------------------------------------------------------===//
// Frames
//===----------------------------------------------------------------------===//

let Defs = [SP], Uses = [SP] in {
def PUSH : PIC<(outs), (ins plist:$l), "[--sp] = $l"> { let mayStore = 1; }
def POP  : PIC<(outs), (ins plist:$l), "$l = [sp++]"> { let mayLoad = 1; }
def ADDSP : PIC<(outs), (ins pimm:$n), "sp += $n">;
def ADJCALLSTACKDOWN : PIC<(outs), (ins i32imm:$a, i32imm:$b), "",
                           [(PIcallseq_start timm:$a, timm:$b)]>;
def ADJCALLSTACKUP   : PIC<(outs), (ins i32imm:$a, i32imm:$b), "",
                           [(PIcallseq_end timm:$a, timm:$b)]>;
}
