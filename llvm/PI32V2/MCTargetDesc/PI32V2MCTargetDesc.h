#ifndef LLVM_LIB_TARGET_PI32V2_MCTARGETDESC_PI32V2MCTARGETDESC_H
#define LLVM_LIB_TARGET_PI32V2_MCTARGETDESC_PI32V2MCTARGETDESC_H

#include <memory>

namespace llvm {
class MCAsmBackend;
class MCCodeEmitter;
class MCContext;
class MCInstrInfo;
class MCObjectTargetWriter;
class MCRegisterInfo;
class MCSubtargetInfo;
class MCTargetOptions;
class Target;

MCCodeEmitter *createPI32V2MCCodeEmitter(const MCInstrInfo &MCII, MCContext &Ctx);
MCAsmBackend *createPI32V2AsmBackend(const Target &T, const MCSubtargetInfo &STI,
                                     const MCRegisterInfo &MRI,
                                     const MCTargetOptions &Options);
std::unique_ptr<MCObjectTargetWriter> createPI32V2ELFObjectWriter();
} // namespace llvm

#define GET_REGINFO_ENUM
#include "PI32V2GenRegisterInfo.inc"

#define GET_INSTRINFO_ENUM
#include "PI32V2GenInstrInfo.inc"

#define GET_SUBTARGETINFO_ENUM
#include "PI32V2GenSubtargetInfo.inc"

#endif
