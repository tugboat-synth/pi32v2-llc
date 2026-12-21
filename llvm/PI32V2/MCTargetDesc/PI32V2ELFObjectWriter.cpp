//===-- PI32V2ELFObjectWriter.cpp - pi32v2 ELF relocations ----------------===//
//
// Machine 0xf1, RELA. The relocations JieLi's tools use (numbers read from
// their objects):
//   2  R_PI32V2_LONG_JUMP_23M2  4-byte call / goto, at the instruction
//   5  R_PI32V2_MOV_ABS32       rN = imm32 (6 bytes), at the instruction
//   8  R_PI32V2_ABS32           a 32-bit word of data
//
//===----------------------------------------------------------------------===//

#include "MCTargetDesc/PI32V2Fixups.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "llvm/ADT/Twine.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCELFObjectWriter.h"
#include "llvm/MC/MCFixup.h"
#include "llvm/MC/MCObjectWriter.h"
#include "llvm/MC/MCValue.h"

using namespace llvm;
using namespace llvm::PI32V2;

namespace {
class PI32V2ELFObjectWriter : public MCELFObjectTargetWriter {
public:
  PI32V2ELFObjectWriter()
      : MCELFObjectTargetWriter(/*Is64Bit=*/false, /*OSABI=*/0, /*EMachine=*/0xf1,
                                /*HasRelocationAddend=*/true) {}

  unsigned getRelocType(const MCFixup &Fixup, const MCValue &Target,
                        bool IsPCRel) const override {
    unsigned Kind = Fixup.getKind();
    if (Kind == FK_Data_4)
      return 8;
    if (Kind >= FirstTargetFixupKind) {
      const PIFixup &F = PIFixups[Kind - FirstTargetFixupKind];
      if (F.PCRel && F.Len == 4 && F.NBits == 22)
        return 2;
      if (!F.PCRel && F.Len == 6 && F.NBits == 32)
        return 5;
    }
    getContext().reportError(Fixup.getLoc(),
                             "pi32v2: no relocation for this fixup (" +
                                 Twine(Kind) + "): its target must be in this section");
    return 0;
  }

  bool needsRelocateWithSymbol(const MCValue &, unsigned) const override {
    return true;                            // as JieLi's objects: symbol + 0
  }
};
} // namespace

std::unique_ptr<MCObjectTargetWriter> llvm::createPI32V2ELFObjectWriter() {
  return std::make_unique<PI32V2ELFObjectWriter>();
}
