//===-- PI32V2InstrFormats.td - pi32v2 instruction formats ----------------===//
//
// Instructions are 2, 4 or 6 bytes: halfwords in memory order, each little-endian.
// Inst{15-0} is the first halfword, Inst{31-16} the second, Inst{47-32} the third.
// DecoderNamespace L0, L1, ... are tried in order (see PI32V2Disassembler.cpp).
//
//===----------------------------------------------------------------------===//

class PIInstBase<int size, string ns, dag outs, dag ins, string asm> : Instruction {
  let Namespace = "PI32V2";
  let Size = size;
  let OutOperandList = outs;
  let InOperandList = ins;
  let AsmString = asm;
  let DecoderNamespace = ns;
  let hasSideEffects = 1;
  let mayLoad = 0;
  let mayStore = 0;
}

class PIInst2<string ns, dag outs, dag ins, string asm> : PIInstBase<2, ns, outs, ins, asm> {
  field bits<16> Inst;
  field bits<16> SoftFail = 0;
}
class PIInst4<string ns, dag outs, dag ins, string asm> : PIInstBase<4, ns, outs, ins, asm> {
  field bits<32> Inst;
  field bits<32> SoftFail = 0;
}
class PIInst6<string ns, dag outs, dag ins, string asm> : PIInstBase<6, ns, outs, ins, asm> {
  field bits<48> Inst;
  field bits<48> SoftFail = 0;
}

// An immediate whose field is decoded by a generated function (PI32V2GenOperands.inc).
class PIImm<string dec, string print> : Operand<i32> {
  let DecoderMethod = dec;
  let PrintMethod = print;
  let OperandType = "OPERAND_IMMEDIATE";
}

// A register with a lane: r3.h (halfword), r3.b2 (byte).
class PISub<string dec, string print> : Operand<i32> {
  let MIOperandInfo = (ops GPR, i32imm);
  let DecoderMethod = dec;
  let PrintMethod = print;
}
def LaneOp : PISub<"decodeLane", "printLane"> { let EncoderMethod = "encLane"; }
def ByteOp : PISub<"decodeByte", "printByte"> { let EncoderMethod = "encByte"; }

// A register pair: its field holds the low register number / 2.
def PRop : RegisterOperand<PR> {
  let DecoderMethod = "DecodePRRegisterClass";
  let EncoderMethod = "encPR";
}
