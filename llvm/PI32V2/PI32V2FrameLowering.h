//===-- PI32V2FrameLowering.h - pi32v2 frames -----------------------------===//

#ifndef LLVM_LIB_TARGET_PI32V2_PI32V2FRAMELOWERING_H
#define LLVM_LIB_TARGET_PI32V2_PI32V2FRAMELOWERING_H

#include "llvm/CodeGen/TargetFrameLowering.h"

namespace llvm {
class PI32V2Subtarget;

class PI32V2FrameLowering : public TargetFrameLowering {
  const PI32V2Subtarget &STI;

public:
  explicit PI32V2FrameLowering(const PI32V2Subtarget &STI)
      : TargetFrameLowering(StackGrowsDown, Align(4), 0), STI(STI) {}

  void emitPrologue(MachineFunction &MF, MachineBasicBlock &MBB) const override;
  void emitEpilogue(MachineFunction &MF, MachineBasicBlock &MBB) const override;
  void determineCalleeSaves(MachineFunction &MF, BitVector &SavedRegs,
                            RegScavenger *RS = nullptr) const override;
  void processFunctionBeforeFrameFinalized(MachineFunction &MF,
                                           RegScavenger *RS = nullptr) const override;
  bool assignCalleeSavedSpillSlots(MachineFunction &MF, const TargetRegisterInfo *TRI,
                                   std::vector<CalleeSavedInfo> &CSI) const override;
  bool spillCalleeSavedRegisters(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI,
                                 ArrayRef<CalleeSavedInfo> CSI,
                                 const TargetRegisterInfo *TRI) const override {
    return true;                              // one push in the prologue
  }
  bool restoreCalleeSavedRegisters(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI,
                                   MutableArrayRef<CalleeSavedInfo> CSI,
                                   const TargetRegisterInfo *TRI) const override {
    return true;                              // one pop in the epilogue
  }
  MachineBasicBlock::iterator
  eliminateCallFramePseudoInstr(MachineFunction &MF, MachineBasicBlock &MBB,
                                MachineBasicBlock::iterator MI) const override;

  // Bytes the prologue pushes: the variadic argument registers and the saved registers.
  unsigned pushedBytes(const MachineFunction &MF) const;

protected:
  bool hasFPImpl(const MachineFunction &MF) const override;
  // Frames are addressed from sp (from r7 only with alloca): keep the slot within reach.
  bool allocateScavengingFrameIndexesNearIncomingSP(const MachineFunction &MF) const override {
    return hasFP(MF);
  }
};

} // namespace llvm

#endif
