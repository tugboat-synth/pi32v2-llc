//===-- PI32V2AsmBackend.cpp - pi32v2 fixups ------------------------------===//
//
// A fixup writes an operand value into the bits of its field. Pc-relative
// values count from the end of the instruction. What is not known here (a
// symbol in another section or file) becomes a relocation, as JieLi's tools
// make them (PI32V2ELFObjectWriter.cpp).
//
//===----------------------------------------------------------------------===//

#include "MCTargetDesc/PI32V2AsmTable.h"
#include "MCTargetDesc/PI32V2Fixups.h"
#include "llvm/MC/MCInst.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "llvm/ADT/Twine.h"
#include "llvm/MC/MCAsmBackend.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCELFObjectWriter.h"
#include "llvm/MC/MCFixup.h"
#include "llvm/MC/MCObjectWriter.h"
#include "llvm/MC/MCSubtargetInfo.h"
#include "llvm/MC/MCValue.h"
#include "llvm/Support/raw_ostream.h"

using namespace llvm;
using namespace llvm::PI32V2;

namespace {
class PI32V2AsmBackend : public MCAsmBackend {
public:
  PI32V2AsmBackend() : MCAsmBackend(llvm::endianness::little) {}

  MCFixupKindInfo getFixupKindInfo(MCFixupKind Kind) const override {
    if (Kind < FirstTargetFixupKind)
      return MCAsmBackend::getFixupKindInfo(Kind);
    const PIFixup &F = PIFixups[Kind - FirstTargetFixupKind];
    return {F.Name, 0, uint8_t(8 * F.Len), 0};
  }

  void applyFixup(const MCFragment &Frag, const MCFixup &Fixup,
                  const MCValue &Target, uint8_t *Data, uint64_t Value,
                  bool IsResolved) override {
    maybeAddReloc(Frag, Fixup, Target, Value, IsResolved);
    unsigned Kind = Fixup.getKind();
    if (Kind < FirstTargetFixupKind) {
      unsigned N = getFixupKindInfo(Fixup.getKind()).TargetSize / 8;
      for (unsigned I = 0; I != N; ++I)
        Data[I] |= uint8_t(Value >> (8 * I));
      return;
    }
    if (!IsResolved)
      return;                              // the relocation carries it; field stays 0
    const PIFixup &F = PIFixups[Kind - FirstTargetFixupKind];
    int64_t V = int64_t(Value);
    if (F.PCRel)
      V -= F.Len;
    uint64_t Field = 0;
    if (!F.Inv(V, Field)) {
      getContext().reportError(Fixup.getLoc(), "pi32v2: target out of range ("
                                                   + Twine(V) + ")");
      return;
    }
    uint64_t W = 0;
    for (unsigned J = 0; J != F.NBits; ++J)
      W |= (Field >> J & 1) << F.Bits[J];
    for (unsigned I = 0; I != F.Len; ++I)
      Data[I] |= uint8_t(W >> (8 * I));
  }

  // A branch to a label starts in its shortest form and grows until the target
  // is in range; one to another section, until a form with a relocation.
  bool mayNeedRelaxation(unsigned Opcode, ArrayRef<MCOperand> Operands,
                         const MCSubtargetInfo &STI) const override {
    const PIEntry *E = entryOf(Opcode);
    if (!E)
      return false;
    for (const MCOperand &MO : Operands)
      if (MO.isExpr())
        return true;
    return false;
  }

  bool fixupNeedsRelaxationAdvanced(const MCFragment &, const MCFixup &Fixup,
                                    const MCValue &, uint64_t Value,
                                    bool Resolved) const override {
    unsigned Kind = Fixup.getKind();
    if (Kind < FirstTargetFixupKind)
      return false;
    unsigned K = Kind - FirstTargetFixupKind;
    if (!Resolved)
      return !fixupHasReloc(K);
    const PIFixup &F = PIFixups[K];
    int64_t V = int64_t(Value);
    if (F.PCRel)
      V -= F.Len;
    uint64_t Field;
    return !F.Inv(V, Field);
  }

  void relaxInstruction(MCInst &Inst, const MCSubtargetInfo &STI) const override {
    const PIEntry *E = entryOf(Inst.getOpcode());
    SmallVector<PValue, 8> Vals;
    valuesOf(*E, Inst, Vals);
    for (const PIEntry &C : entriesFor(E->Key)) {
      if (entryLen(C) <= entryLen(*E))
        continue;
      MCInst N;
      if (buildInst(C, Vals, N)) {
        N.setFlags(Inst.getFlags());
        N.setLoc(Inst.getLoc());
        Inst = N;
        return;
      }
    }
    // No longer form: the fixup reports the target as out of range.
  }

  bool writeNopData(raw_ostream &OS, uint64_t Count,
                    const MCSubtargetInfo *STI) const override {
    OS.write_zeros(Count);                  // 0000 is nop (an odd byte: data before code)
    return true;
  }

  std::unique_ptr<MCObjectTargetWriter> createObjectTargetWriter() const override {
    return createPI32V2ELFObjectWriter();
  }
};
} // namespace

MCAsmBackend *llvm::createPI32V2AsmBackend(const Target &T,
                                           const MCSubtargetInfo &STI,
                                           const MCRegisterInfo &MRI,
                                           const MCTargetOptions &Options) {
  return new PI32V2AsmBackend();
}
