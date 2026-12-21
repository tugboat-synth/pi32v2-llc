//===-- PI32V2Subtarget.h - pi32v2 subtarget ------------------------------===//

#ifndef LLVM_LIB_TARGET_PI32V2_PI32V2SUBTARGET_H
#define LLVM_LIB_TARGET_PI32V2_PI32V2SUBTARGET_H

#include "PI32V2FrameLowering.h"
#include "PI32V2ISelLowering.h"
#include "PI32V2InstrInfo.h"
#include "PI32V2SelectionDAGInfo.h"
#include "llvm/CodeGen/TargetSubtargetInfo.h"

#define GET_SUBTARGETINFO_HEADER
#include "PI32V2GenSubtargetInfo.inc"

namespace llvm {
class PI32V2TargetMachine;

class PI32V2Subtarget : public PI32V2GenSubtargetInfo {
  bool HasFPRev1 = false, HasFPRev2 = false, HasCordic = false;
  bool HasInstRev1 = false, HasInstRev2 = false, HasFullRep = false;

  PI32V2InstrInfo InstrInfo;
  PI32V2FrameLowering FrameLowering;
  PI32V2TargetLowering TLInfo;
  PI32V2SelectionDAGInfo TSInfo;

  PI32V2Subtarget &initializeSubtargetDependencies(StringRef CPU, StringRef FS);

public:
  PI32V2Subtarget(const Triple &TT, StringRef CPU, StringRef FS,
                  const PI32V2TargetMachine &TM);

  void ParseSubtargetFeatures(StringRef CPU, StringRef TuneCPU, StringRef FS);

  const PI32V2InstrInfo *getInstrInfo() const override { return &InstrInfo; }
  const PI32V2FrameLowering *getFrameLowering() const override { return &FrameLowering; }
  const PI32V2RegisterInfo *getRegisterInfo() const override { return &InstrInfo.getRegisterInfo(); }
  const PI32V2TargetLowering *getTargetLowering() const override { return &TLInfo; }
  const PI32V2SelectionDAGInfo *getSelectionDAGInfo() const override { return &TSInfo; }
};
} // namespace llvm

#endif
