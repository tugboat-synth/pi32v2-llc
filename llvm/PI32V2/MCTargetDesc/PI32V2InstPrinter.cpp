//===-- PI32V2InstPrinter.cpp - pi32v2 instructions as text ---------------===//
//
// Prints what JieLi's disassembler prints, character for character.
//
//===----------------------------------------------------------------------===//

#include "MCTargetDesc/PI32V2InstPrinter.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "llvm/MC/MCAsmInfo.h"
#include "llvm/MC/MCInst.h"
#include "llvm/Support/Format.h"
#include "llvm/Support/raw_ostream.h"

using namespace llvm;

#include "PI32V2GenAsmWriter.inc"

void PI32V2InstPrinter::printInst(const MCInst *MI, uint64_t Address,
                                  StringRef Annot, const MCSubtargetInfo &STI,
                                  raw_ostream &O) {
  printInstruction(MI, Address, O);
  printAnnotation(O, Annot);
}

void PI32V2InstPrinter::printRegName(raw_ostream &O, MCRegister Reg) {
  O << getRegisterName(Reg);
}

void PI32V2InstPrinter::printOperand(const MCInst *MI, unsigned OpNo,
                                     raw_ostream &O) {
  const MCOperand &Op = MI->getOperand(OpNo);
  if (Op.isReg())
    O << getRegisterName(Op.getReg());
  else if (Op.isImm())
    printHex(MI, OpNo, O);
  else if (Op.isExpr())
    MAI.printExpr(O, *Op.getExpr());
}

static void hex(raw_ostream &O, int64_t V, bool Upper) {
  if (V < 0) {
    O << '-';
    V = -V;
  }
  O << "0x";
  O << format(Upper ? "%llX" : "%llx", (unsigned long long)V);
}

void PI32V2InstPrinter::printHex(const MCInst *MI, unsigned OpNo,
                                 raw_ostream &O) {
  if (MI->getOperand(OpNo).isExpr()) {      // a symbol (branch target, address)
    MAI.printExpr(O, *MI->getOperand(OpNo).getExpr());
    return;
  }
  hex(O, MI->getOperand(OpNo).getImm(), false);
}

void PI32V2InstPrinter::printHexU(const MCInst *MI, unsigned OpNo,
                                  raw_ostream &O) {
  if (MI->getOperand(OpNo).isExpr()) {      // a symbol (branch target, address)
    MAI.printExpr(O, *MI->getOperand(OpNo).getExpr());
    return;
  }
  hex(O, MI->getOperand(OpNo).getImm(), true);
}

void PI32V2InstPrinter::printDec(const MCInst *MI, unsigned OpNo,
                                 raw_ostream &O) {
  if (MI->getOperand(OpNo).isExpr()) {      // a symbol (branch target, address)
    MAI.printExpr(O, *MI->getOperand(OpNo).getExpr());
    return;
  }
  O << MI->getOperand(OpNo).getImm();
}

// Register lists: bit i = ri for i < 16, then the special registers. They print
// in a fixed order; three or more consecutive ri print as a range (r10-r6).
static const char *const ListSpecial[] = {
    "pc",  "sp",   "ssp",  "usp", "icfg", "icfgs", "icfgn", "sspn",
    "uspn", "cnum", "psr", "sr4", "rets", "retx",  "rete",  "reti"};
static const int ListOrder[] = {16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
                                15, 14, 13, 12, 11, 10, 9,  8,  7,  6,  5,  4,
                                3,  2,  1,  0,  29, 30, 31};

void PI32V2InstPrinter::printList(const MCInst *MI, unsigned OpNo,
                                  raw_ostream &O) {
  uint64_t V = MI->getOperand(OpNo).getImm();
  SmallVector<int, 32> Bits;
  for (int B : ListOrder)
    if (V >> B & 1)
      Bits.push_back(B);
  O << '{';
  for (size_t I = 0; I < Bits.size();) {
    if (I)
      O << ", ";
    int B = Bits[I];
    if (B >= 16) {
      O << ListSpecial[B - 16];
      ++I;
      continue;
    }
    size_t J = I;
    while (J + 1 < Bits.size() && Bits[J + 1] < 16 && Bits[J + 1] == Bits[J] - 1)
      ++J;
    if (J - I >= 2) {
      O << 'r' << Bits[I] << "-r" << Bits[J];
      I = J + 1;
    } else {
      O << 'r' << B;
      ++I;
    }
  }
  O << '}';
}

// Mode lists: a bit set over these names, printed in this order.
static const char *const Modes[] = {
    "rnd", "ssat", "usat", "sat", "msat", "savg", "uavg",  "stou",  "u",    "s",    "v",
    "vb",  "vh",   "c",    "f",   "m",    "x2",   "trunc", "floor", "even", "ceil", "brev"};

static void modes(raw_ostream &O, uint64_t V, const char *Sep) {
  bool First = true;
  for (unsigned I = 0; I < std::size(Modes); ++I)
    if (V >> I & 1) {
      if (!First)
        O << Sep;
      O << Modes[I];
      First = false;
    }
}

void PI32V2InstPrinter::printMode(const MCInst *MI, unsigned OpNo,
                                  raw_ostream &O) {
  modes(O, MI->getOperand(OpNo).getImm(), ",");
}

void PI32V2InstPrinter::printModeSp(const MCInst *MI, unsigned OpNo,
                                    raw_ostream &O) {
  modes(O, MI->getOperand(OpNo).getImm(), ", ");
}

void PI32V2InstPrinter::printLane(const MCInst *MI, unsigned OpNo,
                                  raw_ostream &O) {
  O << getRegisterName(MI->getOperand(OpNo).getReg())
    << (MI->getOperand(OpNo + 1).getImm() ? ".h" : ".l");
}

void PI32V2InstPrinter::printByte(const MCInst *MI, unsigned OpNo,
                                  raw_ostream &O) {
  O << getRegisterName(MI->getOperand(OpNo).getReg()) << ".b"
    << MI->getOperand(OpNo + 1).getImm();
}

// base+offset, as JieLi's compiler writes it: "r4+0", "r2+-1", "sp+12", "sp".
// With "lea": "sp + 12", for "rN = sp + 12".
void PI32V2InstPrinter::printMem(const MCInst *MI, unsigned OpNo, raw_ostream &O,
                                 const char *Mod) {
  const MCOperand &B = MI->getOperand(OpNo), &D = MI->getOperand(OpNo + 1);
  bool Lea = Mod && StringRef(Mod) == "lea";
  O << getRegisterName(B.getReg());
  if (!D.isImm()) {
    O << (Lea ? " + " : "+");
    MAI.printExpr(O, *D.getExpr());
    return;
  }
  if (Lea)
    O << " + " << D.getImm();
  else if (D.getImm() || B.getReg() != PI32V2::SP)
    O << '+' << D.getImm();
}

// PI32V2CC: "if" or "ifs" (signed), and the operator.
void PI32V2InstPrinter::printCond(const MCInst *MI, unsigned OpNo, raw_ostream &O,
                                  const char *Mod) {
  static const char *const Ops[] = {"==", "!=", "<", "<=", ">", ">=", "<", "<=", ">", ">="};
  unsigned CC = MI->getOperand(OpNo).getImm();
  if (Mod && StringRef(Mod) == "if")
    O << (PI32V2CC::isSigned(CC) ? "ifs" : "if");
  else
    O << Ops[CC];
}
