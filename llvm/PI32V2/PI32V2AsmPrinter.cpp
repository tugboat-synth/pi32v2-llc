//===-- PI32V2AsmPrinter.cpp - pi32v2 instructions out --------------------===//
//
// The code generator's instructions are templates of pi32v2 assembly
// (PI32V2CodeGen.td). Each is printed, and the line goes through the
// assembler's matcher (PI32V2AsmTable), so it becomes the instruction JieLi's
// assembler would choose for the same text. Symbols travel as placeholders
// ("__pi32v2_cgN") and are put back as expressions before the match, because
// block labels have no names in object output.
//
//===----------------------------------------------------------------------===//

#include "MCTargetDesc/PI32V2AsmTable.h"
#include "MCTargetDesc/PI32V2InstPrinter.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "PI32V2TargetMachine.h"
#include "TargetInfo/PI32V2TargetInfo.h"
#include "llvm/ADT/DenseMap.h"
#include "llvm/CodeGen/AsmPrinter.h"
#include "llvm/CodeGen/MachineInstr.h"
#include "llvm/MC/MCAsmInfo.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCExpr.h"
#include "llvm/MC/MCInst.h"
#include "llvm/MC/MCStreamer.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"
#include "llvm/Support/Debug.h"
#include "llvm/Support/ErrorHandling.h"
#include "llvm/Support/Regex.h"
#include "llvm/Support/raw_ostream.h"

using namespace llvm;

#define DEBUG_TYPE "pi32v2-asm-printer"

namespace {

class PI32V2AsmPrinter : public AsmPrinter {
  std::unique_ptr<MCInstPrinter> Printer;

public:
  static char ID;
  PI32V2AsmPrinter(TargetMachine &TM, std::unique_ptr<MCStreamer> Streamer)
      : AsmPrinter(TM, std::move(Streamer), ID) {}

  StringRef getPassName() const override { return "pi32v2 assembly printer"; }
  void emitInstruction(const MachineInstr *MI) override;
  bool PrintAsmOperand(const MachineInstr *MI, unsigned OpNo, const char *ExtraCode,
                       raw_ostream &OS) override;

private:
  const MCExpr *symbolOf(const MachineOperand &MO);
};

} // namespace

char PI32V2AsmPrinter::ID = 0;

bool PI32V2AsmPrinter::PrintAsmOperand(const MachineInstr *MI, unsigned OpNo,
                                       const char *ExtraCode, raw_ostream &OS) {
  if (ExtraCode && ExtraCode[0])
    return AsmPrinter::PrintAsmOperand(MI, OpNo, ExtraCode, OS);
  const MachineOperand &MO = MI->getOperand(OpNo);
  if (MO.isReg()) {
    OS << PI32V2InstPrinter::getRegisterName(MO.getReg());
    return false;
  }
  if (MO.isImm()) {
    OS << MO.getImm();
    return false;
  }
  return AsmPrinter::PrintAsmOperand(MI, OpNo, ExtraCode, OS);
}

const MCExpr *PI32V2AsmPrinter::symbolOf(const MachineOperand &MO) {
  MCSymbol *S;
  int64_t Off = 0;
  switch (MO.getType()) {
  case MachineOperand::MO_MachineBasicBlock:
    S = MO.getMBB()->getSymbol();
    break;
  case MachineOperand::MO_GlobalAddress:
    S = getSymbol(MO.getGlobal());
    Off = MO.getOffset();
    break;
  case MachineOperand::MO_ExternalSymbol:
    S = GetExternalSymbolSymbol(MO.getSymbolName());
    Off = MO.getOffset();
    break;
  case MachineOperand::MO_BlockAddress:
    S = GetBlockAddressSymbol(MO.getBlockAddress());
    Off = MO.getOffset();
    break;
  case MachineOperand::MO_ConstantPoolIndex:
    S = GetCPISymbol(MO.getIndex());
    Off = MO.getOffset();
    break;
  case MachineOperand::MO_JumpTableIndex:
    S = GetJTISymbol(MO.getIndex());
    break;
  default:
    report_fatal_error("pi32v2: an operand the printer does not know");
  }
  const MCExpr *E = MCSymbolRefExpr::create(S, OutContext);
  if (Off)
    E = MCBinaryExpr::createAdd(E, MCConstantExpr::create(Off, OutContext), OutContext);
  return E;
}

void PI32V2AsmPrinter::emitInstruction(const MachineInstr *MI) {
  if (!Printer)
    Printer.reset(TM.getTarget().createMCInstPrinter(TM.getTargetTriple(), 0, MAI, *TM.getMCInstrInfo(),
                                                     TM.getMCRegisterInfo()));
  // The template, with placeholders for symbols.
  MCInst T;
  T.setOpcode(MI->getOpcode());
  DenseMap<const MCSymbol *, const MCExpr *> Subst;
  for (const MachineOperand &MO : MI->operands()) {
    if (MO.isReg()) {
      if (!MO.isImplicit())
        T.addOperand(MCOperand::createReg(MO.getReg()));
    } else if (MO.isImm()) {
      T.addOperand(MCOperand::createImm(MO.getImm()));
    } else if (MO.isRegMask()) {
      continue;
    } else {
      MCSymbol *P = OutContext.getOrCreateSymbol("__pi32v2_cg" + Twine(Subst.size()));
      Subst[P] = symbolOf(MO);
      T.addOperand(MCOperand::createExpr(MCSymbolRefExpr::create(P, OutContext)));
    }
  }
  std::string Text;
  raw_string_ostream OS(Text);
  Printer->printInst(&T, 0, "", TM.getMCSubtargetInfo(), OS);
  StringRef Line = StringRef(Text).trim();

  // As JieLi writes them: "rets" and "pc" alone, without braces; "r0 += 1".
  std::string L = Line.str();
  // "[--sp] = rets" has its own form; a pop of rets alone stays "{rets} = [sp++]".
  if (StringRef(L).starts_with("[--sp]") && L.find("{rets}") != std::string::npos)
    L.replace(L.find("{rets}"), 6, "rets");
  if (L.find("{pc}") != std::string::npos)
    L.replace(L.find("{pc}"), 4, "pc");
  static const Regex Same("^([a-z0-9_]+) = ([a-z0-9_]+) (\\+|-|\\*|&|\\||\\^|<<|>>>|>>) (.+)$");
  SmallVector<StringRef, 5> M;
  if (Same.match(L, &M) && M[1] == M[2])
    L = (M[1] + " " + M[3] + "= " + M[4]).str();

  LLVM_DEBUG(dbgs() << "pi32v2 emit: " << L << "\n");
  MCInst Inst;
  std::string Err;
  bool Ok = PI32V2::matchLine(L, OutContext, Inst, Err, nullptr,
                              [&](SmallVectorImpl<PI32V2::PValue> &Vals) {
                                for (PI32V2::PValue &V : Vals)
                                  if (auto *R = dyn_cast_or_null<MCSymbolRefExpr>(V.Expr)) {
                                    auto It = Subst.find(&R->getSymbol());
                                    if (It != Subst.end())
                                      V.Expr = It->second;
                                  }
                              });
  if (!Ok)
    report_fatal_error(Twine("pi32v2: cannot emit '") + L + "': " + Err);
  EmitToStreamer(*OutStreamer, Inst);
}

extern "C" LLVM_EXTERNAL_VISIBILITY void LLVMInitializePI32V2AsmPrinter() {
  RegisterAsmPrinter<PI32V2AsmPrinter> X(getThePI32V2Target());
}
