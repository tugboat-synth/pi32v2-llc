//===-- PI32V2MCTargetDesc.cpp - pi32v2 MC registration -------------------===//

#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "MCTargetDesc/PI32V2InstPrinter.h"
#include "TargetInfo/PI32V2TargetInfo.h"
#include "llvm/MC/MCAsmInfoELF.h"
#include "llvm/MC/MCInstrInfo.h"
#include "llvm/MC/MCObjectFileInfo.h"
#include "llvm/MC/MCRegisterInfo.h"
#include "llvm/MC/MCSubtargetInfo.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"

#define GET_INSTRINFO_MC_DESC
#include "PI32V2GenInstrInfo.inc"

#define GET_REGINFO_MC_DESC
#include "PI32V2GenRegisterInfo.inc"

#define GET_SUBTARGETINFO_MC_DESC
#include "PI32V2GenSubtargetInfo.inc"

using namespace llvm;

namespace {
class PI32V2MCAsmInfo : public MCAsmInfoELF {
public:
  explicit PI32V2MCAsmInfo(const Triple &TT, const MCTargetOptions &Options)
      : MCAsmInfoELF(Options) {
    CodePointerSize = 4;
    CalleeSaveStackSlotSize = 4;
    CommentString = ";";           // as JieLi's compiler writes them; '#' marks a paired slot
    SeparatorString = "\n";        // ';' starts a comment, so one statement per line
    SupportsDebugInformation = true;
    ExceptionsType = ExceptionHandling::DwarfCFI;   // what Triple says for pi32v2
  }
};
} // namespace

static MCAsmInfo *createPI32V2MCAsmInfo(const MCRegisterInfo &MRI,
                                        const Triple &TT,
                                        const MCTargetOptions &Options) {
  return new PI32V2MCAsmInfo(TT, Options);
}

// Code is halfwords: .text is 2-aligned, as in JieLi's objects (LLVM's default is 4).
namespace {
class PI32V2MCObjectFileInfo : public MCObjectFileInfo {
public:
  unsigned getTextSectionAlignment() const override { return 2; }
};
} // namespace

static MCObjectFileInfo *createPI32V2MCObjectFileInfo(MCContext &Ctx, bool PIC,
                                                      bool LargeCodeModel = false) {
  MCObjectFileInfo *MOFI = new PI32V2MCObjectFileInfo();
  MOFI->initMCObjectFileInfo(Ctx, PIC, LargeCodeModel);
  return MOFI;
}

static MCInstrInfo *createPI32V2MCInstrInfo() {
  MCInstrInfo *X = new MCInstrInfo();
  InitPI32V2MCInstrInfo(X);
  return X;
}

static MCRegisterInfo *createPI32V2MCRegisterInfo(const Triple &TT) {
  MCRegisterInfo *X = new MCRegisterInfo();
  InitPI32V2MCRegisterInfo(X, PI32V2::R15);
  return X;
}

static MCSubtargetInfo *createPI32V2MCSubtargetInfo(const Triple &TT,
                                                    StringRef CPU,
                                                    StringRef FS) {
  if (CPU.empty())
    CPU = "generic";
  return createPI32V2MCSubtargetInfoImpl(TT, CPU, /*TuneCPU=*/CPU, FS);
}

static MCInstPrinter *createPI32V2MCInstPrinter(const Triple &T,
                                                unsigned SyntaxVariant,
                                                const MCAsmInfo &MAI,
                                                const MCInstrInfo &MII,
                                                const MCRegisterInfo &MRI) {
  return new PI32V2InstPrinter(MAI, MII, MRI);
}

extern "C" LLVM_EXTERNAL_VISIBILITY void LLVMInitializePI32V2TargetMC() {
  Target &T = getThePI32V2Target();
  RegisterMCAsmInfoFn X(T, createPI32V2MCAsmInfo);
  TargetRegistry::RegisterMCObjectFileInfo(T, createPI32V2MCObjectFileInfo);
  TargetRegistry::RegisterMCInstrInfo(T, createPI32V2MCInstrInfo);
  TargetRegistry::RegisterMCRegInfo(T, createPI32V2MCRegisterInfo);
  TargetRegistry::RegisterMCSubtargetInfo(T, createPI32V2MCSubtargetInfo);
  TargetRegistry::RegisterMCInstPrinter(T, createPI32V2MCInstPrinter);
  TargetRegistry::RegisterMCCodeEmitter(T, createPI32V2MCCodeEmitter);
  TargetRegistry::RegisterMCAsmBackend(T, createPI32V2AsmBackend);
}
