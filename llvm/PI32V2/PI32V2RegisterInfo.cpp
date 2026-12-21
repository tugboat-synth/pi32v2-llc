//===-- PI32V2RegisterInfo.cpp - pi32v2 registers -------------------------===//

#include "PI32V2RegisterInfo.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "PI32V2FrameLowering.h"
#include "PI32V2Subtarget.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/MachineFunction.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/CodeGen/TargetInstrInfo.h"
#include "llvm/Support/ErrorHandling.h"

#define GET_REGINFO_TARGET_DESC
#include "PI32V2GenRegisterInfo.inc"

using namespace llvm;

PI32V2RegisterInfo::PI32V2RegisterInfo() : PI32V2GenRegisterInfo(PI32V2::RETS) {}

const MCPhysReg *PI32V2RegisterInfo::getCalleeSavedRegs(const MachineFunction *) const {
  return CSR_PI32V2_SaveList;
}

const uint32_t *PI32V2RegisterInfo::getCallPreservedMask(const MachineFunction &,
                                                         CallingConv::ID) const {
  return CSR_PI32V2_RegMask;
}

BitVector PI32V2RegisterInfo::getReservedRegs(const MachineFunction &MF) const {
  BitVector R(getNumRegs());
  R.set(PI32V2::SP);
  R.set(PI32V2::RETS);
  if (getFrameLowering(MF)->hasFP(MF))
    R.set(PI32V2::R7);
  return R;
}

Register PI32V2RegisterInfo::getFrameRegister(const MachineFunction &MF) const {
  return getFrameLowering(MF)->hasFP(MF) ? PI32V2::R7 : PI32V2::SP;
}

// The offsets an instruction holds (docs/pi32v2-encodings.md): from sp 0 to 4095,
// in steps of the access size; from a register -1024..1020 for words, -512..510
// for halfwords, -256..255 for bytes. LEA (rN = sp + x / rN = r7 + x) as an add.
static bool fitsOffset(unsigned Opc, bool SP, int64_t Off) {
  unsigned Size = 4;
  switch (Opc) {
  case PI32V2::LDBu: case PI32V2::LDBs: case PI32V2::STB: Size = 1; break;
  case PI32V2::LDHu: case PI32V2::LDHs: case PI32V2::STH: Size = 2; break;
  case PI32V2::LEA:
    return SP ? Off >= 0 && Off <= 4095 : Off >= -8192 && Off <= 8191;
  default: break;
  }
  if (Off % Size)
    return false;
  if (SP)
    return Off >= 0 && Off <= int64_t(4096 - Size);
  return Off >= -256 * int64_t(Size) && Off <= 255 * int64_t(Size);
}

// A frame index becomes sp + offset, or r7 + offset in a frame of variable size.
// The operand after it is the offset already there.
bool PI32V2RegisterInfo::eliminateFrameIndex(MachineBasicBlock::iterator II, int SPAdj,
                                             unsigned FIOperandNum, RegScavenger *RS) const {
  MachineInstr &MI = *II;
  MachineFunction &MF = *MI.getParent()->getParent();
  const MachineFrameInfo &MFI = MF.getFrameInfo();
  const PI32V2FrameLowering *TFL =
      static_cast<const PI32V2FrameLowering *>(getFrameLowering(MF));
  int FI = MI.getOperand(FIOperandNum).getIndex();
  int64_t Off = MFI.getObjectOffset(FI) + MI.getOperand(FIOperandNum + 1).getImm();
  Register Base;
  if (TFL->hasFP(MF)) {
    Base = PI32V2::R7;                          // r7 = sp right after the push
    Off += TFL->pushedBytes(MF);
  } else {
    Base = PI32V2::SP;
    Off += MFI.getStackSize() + SPAdj;
  }
  if (!fitsOffset(MI.getOpcode(), Base == PI32V2::SP, Off)) {
    // Too far for the instruction: the address goes in a register first
    // (virtual registers here; the frame pass finds real ones for them).
    MachineBasicBlock &MBB = *MI.getParent();
    MachineRegisterInfo &MRI = MF.getRegInfo();
    const TargetInstrInfo &TII = *MF.getSubtarget().getInstrInfo();
    DebugLoc DL = MI.getDebugLoc();
    Register A = MRI.createVirtualRegister(&PI32V2::GPRRegClass);
    Register B = Base;
    BuildMI(MBB, II, DL, TII.get(PI32V2::MOVi), A).addImm(Off);
    if (Base == PI32V2::SP) {
      B = MRI.createVirtualRegister(&PI32V2::GPRRegClass);
      BuildMI(MBB, II, DL, TII.get(PI32V2::MOVfromSP), B);
    }
    BuildMI(MBB, II, DL, TII.get(PI32V2::ADDrr), A)
        .addReg(A, RegState::Kill)
        .addReg(B, getKillRegState(B != Base));
    MI.getOperand(FIOperandNum).ChangeToRegister(A, false, false, true);
    MI.getOperand(FIOperandNum + 1).ChangeToImmediate(0);
    return false;
  }
  MI.getOperand(FIOperandNum).ChangeToRegister(Base, false);
  MI.getOperand(FIOperandNum + 1).ChangeToImmediate(Off);
  return false;
}
