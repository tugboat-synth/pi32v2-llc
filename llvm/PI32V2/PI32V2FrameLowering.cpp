//===-- PI32V2FrameLowering.cpp - pi32v2 frames ---------------------------===//
//
// As JieLi's compiler lays frames out (docs/pi32v2-abi.md):
//
//   [--sp] = {r3-r1}          variadic functions: the argument registers left free
//   [--sp] = {rets, r8-r4}    the saved registers (rets when the function calls)
//   r7 = sp                   frames of variable size
//   sp += -N                  locals and outgoing stack arguments
//   ...
//   sp += N                   (sp = r7)
//   {pc, r8-r4} = [sp++]      restore and return; "rts" when rets was not saved
//
//===----------------------------------------------------------------------===//

#include "PI32V2FrameLowering.h"
#include <algorithm>
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "PI32V2InstrInfo.h"
#include "PI32V2MachineFunctionInfo.h"
#include "PI32V2Subtarget.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/CodeGen/RegisterScavenging.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

static constexpr unsigned ListPC = 1u << 16, ListRets = 1u << 28;

static unsigned listBit(MCRegister R) {
  if (R == PI32V2::RETS)
    return ListRets;
  return 1u << (R - PI32V2::R0);
}

bool PI32V2FrameLowering::hasFPImpl(const MachineFunction &MF) const {
  const MachineFrameInfo &MFI = MF.getFrameInfo();
  return MFI.hasVarSizedObjects() || MFI.isFrameAddressTaken();
}

unsigned PI32V2FrameLowering::pushedBytes(const MachineFunction &MF) const {
  return MF.getInfo<PI32V2MachineFunctionInfo>()->getVarArgsSaveSize() +
         4 * MF.getFrameInfo().getCalleeSavedInfo().size();
}

void PI32V2FrameLowering::determineCalleeSaves(MachineFunction &MF, BitVector &SavedRegs,
                                               RegScavenger *RS) const {
  TargetFrameLowering::determineCalleeSaves(MF, SavedRegs, RS);
  if (MF.getFrameInfo().hasCalls())
    SavedRegs.set(PI32V2::RETS);
  if (hasFP(MF))
    SavedRegs.set(PI32V2::R7);
  // A frame too big for four "sp += imm" is moved through r4 and r5, as JieLi does.
  if (MF.getFrameInfo().estimateStackSize(MF) > 4 * 4092 - 64) {
    SavedRegs.set(PI32V2::R4);
    SavedRegs.set(PI32V2::R5);
  }
}

void PI32V2FrameLowering::processFunctionBeforeFrameFinalized(MachineFunction &MF,
                                                              RegScavenger *RS) const {
  // Far frame offsets are computed in two scavenged registers (N, then sp); keep slots
  // to spill both when none is free.
  MachineFrameInfo &MFI = MF.getFrameInfo();
  if (RS && MFI.estimateStackSize(MF) > 1000)
    for (int K = 0; K < 2; ++K)
      RS->addScavengingFrameIndex(MFI.CreateSpillStackObject(4, Align(4)));
}

// rets at the top, then r15 .. r4 downwards: the order one push stores them in.
bool PI32V2FrameLowering::assignCalleeSavedSpillSlots(MachineFunction &MF,
                                                      const TargetRegisterInfo *TRI,
                                                      std::vector<CalleeSavedInfo> &CSI) const {
  auto Rank = [](MCRegister R) { return R == PI32V2::RETS ? 100 : int(R - PI32V2::R0); };
  llvm::sort(CSI, [&](const CalleeSavedInfo &A, const CalleeSavedInfo &B) {
    return Rank(A.getReg()) > Rank(B.getReg());
  });
  MachineFrameInfo &MFI = MF.getFrameInfo();
  int Off = -int(MF.getInfo<PI32V2MachineFunctionInfo>()->getVarArgsSaveSize());
  for (CalleeSavedInfo &I : CSI) {
    Off -= 4;
    I.setFrameIdx(MFI.CreateFixedSpillStackObject(4, Off));
  }
  return true;
}

// sp += N, as JieLi does it: up to four "sp += imm" (-4096..4092 each); beyond that
// r4 = N; r5 = sp; r4 += r5; sp = r4 (r4 and r5 are saved for this in such frames).
static void adjustSP(MachineBasicBlock &MBB, MachineBasicBlock::iterator I, const DebugLoc &DL,
                     const TargetInstrInfo &TII, int64_t N, MachineInstr::MIFlag Flag) {
  if (!N)
    return;
  if (N >= -4 * 4096 && N <= 4 * 4092) {
    while (N) {
      int64_t Step = std::clamp<int64_t>(N, -4096, 4092);
      BuildMI(MBB, I, DL, TII.get(PI32V2::ADDSP)).addImm(Step).setMIFlag(Flag);
      N -= Step;
    }
    return;
  }
  BuildMI(MBB, I, DL, TII.get(PI32V2::MOVi), PI32V2::R4).addImm(N).setMIFlag(Flag);
  BuildMI(MBB, I, DL, TII.get(PI32V2::MOVfromSP), PI32V2::R5).setMIFlag(Flag);
  BuildMI(MBB, I, DL, TII.get(PI32V2::ADDrr), PI32V2::R4)
      .addReg(PI32V2::R4)
      .addReg(PI32V2::R5)
      .setMIFlag(Flag);
  BuildMI(MBB, I, DL, TII.get(PI32V2::MOVtoSP)).addReg(PI32V2::R4).setMIFlag(Flag);
}

void PI32V2FrameLowering::emitPrologue(MachineFunction &MF, MachineBasicBlock &MBB) const {
  const TargetInstrInfo &TII = *STI.getInstrInfo();
  MachineFrameInfo &MFI = MF.getFrameInfo();
  auto *FI = MF.getInfo<PI32V2MachineFunctionInfo>();
  MachineBasicBlock::iterator I = MBB.begin();
  DebugLoc DL;

  if (unsigned VA = FI->getVarArgsSaveSize()) {
    unsigned L = 0;
    for (unsigned R = 4 - VA / 4; R != 4; ++R)
      L |= 1u << R;
    BuildMI(MBB, I, DL, TII.get(PI32V2::PUSH)).addImm(L).setMIFlag(MachineInstr::FrameSetup);
  }
  unsigned L = 0;
  for (const CalleeSavedInfo &C : MFI.getCalleeSavedInfo())
    L |= listBit(C.getReg());
  if (L)
    BuildMI(MBB, I, DL, TII.get(PI32V2::PUSH)).addImm(L).setMIFlag(MachineInstr::FrameSetup);
  if (hasFP(MF))
    BuildMI(MBB, I, DL, TII.get(PI32V2::MOVfromSP), PI32V2::R7)
        .setMIFlag(MachineInstr::FrameSetup);
  adjustSP(MBB, I, DL, TII, -int64_t(MFI.getStackSize() - pushedBytes(MF)),
           MachineInstr::FrameSetup);
}

void PI32V2FrameLowering::emitEpilogue(MachineFunction &MF, MachineBasicBlock &MBB) const {
  const TargetInstrInfo &TII = *STI.getInstrInfo();
  MachineFrameInfo &MFI = MF.getFrameInfo();
  auto *FI = MF.getInfo<PI32V2MachineFunctionInfo>();
  MachineBasicBlock::iterator I = MBB.getFirstTerminator();
  DebugLoc DL = I != MBB.end() ? I->getDebugLoc() : DebugLoc();
  bool IsRTS = I != MBB.end() && I->getOpcode() == PI32V2::RTS;

  if (hasFP(MF))
    BuildMI(MBB, I, DL, TII.get(PI32V2::MOVtoSP)).addReg(PI32V2::R7)
        .setMIFlag(MachineInstr::FrameDestroy);
  else
    adjustSP(MBB, I, DL, TII, MFI.getStackSize() - pushedBytes(MF), MachineInstr::FrameDestroy);

  unsigned L = 0;
  for (const CalleeSavedInfo &C : MFI.getCalleeSavedInfo())
    L |= listBit(C.getReg());
  unsigned VA = FI->getVarArgsSaveSize();
  if ((L & ListRets) && !VA && IsRTS) {
    // Restore and return in one: rets' slot goes straight to pc.
    BuildMI(MBB, I, DL, TII.get(PI32V2::POPRET)).addImm((L & ~ListRets) | ListPC)
        .setMIFlag(MachineInstr::FrameDestroy);
    MBB.erase(I);
    return;
  }
  if (L)
    BuildMI(MBB, I, DL, TII.get(PI32V2::POP)).addImm(L).setMIFlag(MachineInstr::FrameDestroy);
  adjustSP(MBB, I, DL, TII, VA, MachineInstr::FrameDestroy);
}

MachineBasicBlock::iterator
PI32V2FrameLowering::eliminateCallFramePseudoInstr(MachineFunction &MF, MachineBasicBlock &MBB,
                                                   MachineBasicBlock::iterator I) const {
  if (!hasReservedCallFrame(MF)) {
    int64_t Amt = I->getOperand(0).getImm();
    if (Amt) {
      if (I->getOpcode() == PI32V2::ADJCALLSTACKDOWN)
        Amt = -Amt;
      adjustSP(MBB, I, I->getDebugLoc(), *STI.getInstrInfo(), Amt, MachineInstr::NoFlags);
    }
  }
  return MBB.erase(I);
}
