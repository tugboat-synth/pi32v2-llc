//===-- PI32V2Subtarget.cpp - pi32v2 subtarget ----------------------------===//

#include "PI32V2Subtarget.h"
#include "PI32V2TargetMachine.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"

using namespace llvm;

#define DEBUG_TYPE "pi32v2-subtarget"
#define GET_SUBTARGETINFO_TARGET_DESC
#define GET_SUBTARGETINFO_CTOR
#include "PI32V2GenSubtargetInfo.inc"

PI32V2Subtarget &PI32V2Subtarget::initializeSubtargetDependencies(StringRef CPU,
                                                                  StringRef FS) {
  if (CPU.empty())
    CPU = "generic";
  ParseSubtargetFeatures(CPU, CPU, FS);
  return *this;
}

PI32V2Subtarget::PI32V2Subtarget(const Triple &TT, StringRef CPU, StringRef FS,
                                 const PI32V2TargetMachine &TM)
    : PI32V2GenSubtargetInfo(TT, CPU.empty() ? "generic" : CPU,
                             CPU.empty() ? "generic" : CPU, FS),
      InstrInfo(initializeSubtargetDependencies(CPU, FS)), FrameLowering(*this),
      TLInfo(TM, *this) {}
