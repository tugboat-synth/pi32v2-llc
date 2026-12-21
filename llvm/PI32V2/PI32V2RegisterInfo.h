//===-- PI32V2RegisterInfo.h - pi32v2 registers ---------------------------===//

#ifndef LLVM_LIB_TARGET_PI32V2_PI32V2REGISTERINFO_H
#define LLVM_LIB_TARGET_PI32V2_PI32V2REGISTERINFO_H

#include "llvm/CodeGen/TargetRegisterInfo.h"

#define GET_REGINFO_HEADER
#include "PI32V2GenRegisterInfo.inc"

namespace llvm {

struct PI32V2RegisterInfo : public PI32V2GenRegisterInfo {
  PI32V2RegisterInfo();

  const MCPhysReg *getCalleeSavedRegs(const MachineFunction *MF) const override;
  const uint32_t *getCallPreservedMask(const MachineFunction &MF,
                                       CallingConv::ID) const override;
  BitVector getReservedRegs(const MachineFunction &MF) const override;
  bool eliminateFrameIndex(MachineBasicBlock::iterator II, int SPAdj, unsigned FIOperandNum,
                           RegScavenger *RS = nullptr) const override;
  Register getFrameRegister(const MachineFunction &MF) const override;
  bool requiresRegisterScavenging(const MachineFunction &) const override { return true; }
  bool requiresFrameIndexScavenging(const MachineFunction &) const override { return true; }
};

} // namespace llvm

#endif
