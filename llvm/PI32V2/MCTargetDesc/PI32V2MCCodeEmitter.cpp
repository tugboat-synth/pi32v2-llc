//===-- PI32V2MCCodeEmitter.cpp - pi32v2 instruction encoder --------------===//
//
// Instructions are 2, 4 or 6 bytes, stored as little-endian halfwords, the
// first halfword in the low bits. Operand fields come from generated encoders
// (PI32V2GenEncoders.inc): each turns an operand value back into its field.
//
//===----------------------------------------------------------------------===//

#include "MCTargetDesc/PI32V2AsmTable.h"
#include "MCTargetDesc/PI32V2Fixups.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "llvm/ADT/Twine.h"
#include "llvm/MC/MCCodeEmitter.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCExpr.h"
#include "llvm/MC/MCFixup.h"
#include "llvm/MC/MCInst.h"
#include "llvm/MC/MCInstrInfo.h"
#include "llvm/MC/MCRegisterInfo.h"
#include "llvm/MC/MCSubtargetInfo.h"

using namespace llvm;
using namespace llvm::PI32V2;

namespace {
class PI32V2MCCodeEmitter : public MCCodeEmitter {
  const MCInstrInfo &MCII;
  MCContext &Ctx;

public:
  PI32V2MCCodeEmitter(const MCInstrInfo &MCII, MCContext &Ctx)
      : MCII(MCII), Ctx(Ctx) {}

  void encodeInstruction(const MCInst &MI, SmallVectorImpl<char> &CB,
                         SmallVectorImpl<MCFixup> &Fixups,
                         const MCSubtargetInfo &STI) const override {
    uint64_t Bits = getBinaryCodeForInstr(MI, Fixups, STI);
    encodeShared(MI, Bits, Fixups, STI);
    Bits |= fillBits(MI.getOpcode());
    // An "if (...) {" block: the assembler counts its instructions into the flags,
    // (then - 1) << 2 | else; they go in bits 28-31.
    if (const PIEntry *E = entryOf(MI.getOpcode()); E && entryIsITHead(*E))
      Bits |= uint64_t(MI.getFlags() & 15) << 28;
    unsigned Size = MCII.get(MI.getOpcode()).getSize();
    for (unsigned I = 0; I != Size; ++I)
      CB.push_back(char(Bits >> (8 * I)));
  }

  uint64_t getBinaryCodeForInstr(const MCInst &MI,
                                 SmallVectorImpl<MCFixup> &Fixups,
                                 const MCSubtargetInfo &STI) const;

  uint64_t getMachineOpValue(const MCInst &MI, const MCOperand &MO,
                             SmallVectorImpl<MCFixup> &Fixups,
                             const MCSubtargetInfo &STI) const {
    if (MO.isReg())
      return Ctx.getRegisterInfo()->getEncodingValue(MO.getReg());
    if (MO.isImm())
      return MO.getImm();
    Ctx.reportError(SMLoc(), "pi32v2: a symbol where this operand takes none");
    return 0;
  }

  void mismatch(const MCInst &MI) const {
    Ctx.reportError(SMLoc(), "pi32v2: operands that share an encoding field disagree");
  }

  uint64_t reg(const MCInst &MI, unsigned OpNo) const {
    return Ctx.getRegisterInfo()->getEncodingValue(MI.getOperand(OpNo).getReg());
  }
  uint64_t encPR(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &,
                 const MCSubtargetInfo &) const {
    return reg(MI, OpNo) / 2;
  }
  uint64_t encLane(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &,
                   const MCSubtargetInfo &) const {
    return reg(MI, OpNo) * 2 + MI.getOperand(OpNo + 1).getImm();
  }
  uint64_t encByte(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &,
                   const MCSubtargetInfo &) const {
    return reg(MI, OpNo) * 4 + MI.getOperand(OpNo + 1).getImm();
  }

#include "PI32V2GenEncoders.inc"
};
} // namespace

#include "PI32V2GenMCCodeEmitter.inc"

MCCodeEmitter *llvm::createPI32V2MCCodeEmitter(const MCInstrInfo &MCII,
                                               MCContext &Ctx) {
  return new PI32V2MCCodeEmitter(MCII, Ctx);
}
