//===-- PI32V2InstrInfo.cpp - pi32v2 instructions -------------------------===//

#include "PI32V2InstrInfo.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "PI32V2Subtarget.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/Support/ErrorHandling.h"

#define GET_INSTRINFO_CTOR_DTOR
#include "PI32V2GenInstrInfo.inc"

using namespace llvm;

PI32V2InstrInfo::PI32V2InstrInfo(const PI32V2Subtarget &STI)
    : PI32V2GenInstrInfo(STI, RI, PI32V2::ADJCALLSTACKDOWN, PI32V2::ADJCALLSTACKUP), RI() {}

void PI32V2InstrInfo::copyPhysReg(MachineBasicBlock &MBB, MachineBasicBlock::iterator I,
                                  const DebugLoc &DL, Register Dst, Register Src, bool KillSrc,
                                  bool, bool) const {
  if (Src == PI32V2::SP) {
    BuildMI(MBB, I, DL, get(PI32V2::MOVfromSP), Dst);
    return;
  }
  if (Src == PI32V2::RETS) {
    BuildMI(MBB, I, DL, get(PI32V2::MOVfromRETS), Dst);
    return;
  }
  if (Dst == PI32V2::SP) {
    BuildMI(MBB, I, DL, get(PI32V2::MOVtoSP)).addReg(Src, getKillRegState(KillSrc));
    return;
  }
  if (!PI32V2::GPRRegClass.contains(Dst, Src))
    report_fatal_error("pi32v2: no copy between these registers yet");
  BuildMI(MBB, I, DL, get(PI32V2::MOVr), Dst).addReg(Src, getKillRegState(KillSrc));
}

void PI32V2InstrInfo::storeRegToStackSlot(MachineBasicBlock &MBB, MachineBasicBlock::iterator I,
                                          Register Src, bool IsKill, int FI,
                                          const TargetRegisterClass *RC, Register,
                                          MachineInstr::MIFlag Flags) const {
  BuildMI(MBB, I, DebugLoc(), get(PI32V2::STW))
      .addReg(Src, getKillRegState(IsKill))
      .addFrameIndex(FI)
      .addImm(0)
      .setMIFlag(Flags);
}

void PI32V2InstrInfo::loadRegFromStackSlot(MachineBasicBlock &MBB, MachineBasicBlock::iterator I,
                                           Register Dst, int FI, const TargetRegisterClass *RC,
                                           Register, unsigned, MachineInstr::MIFlag Flags) const {
  BuildMI(MBB, I, DebugLoc(), get(PI32V2::LDW), Dst).addFrameIndex(FI).addImm(0).setMIFlag(Flags);
}

// Branches: GOTO dst; BCC / BCCi cc, a, b, dst. Cond is {opcode, cc, a, b}.
static void condOf(const MachineInstr &MI, SmallVectorImpl<MachineOperand> &Cond) {
  Cond.push_back(MachineOperand::CreateImm(MI.getOpcode()));
  Cond.push_back(MI.getOperand(0));
  Cond.push_back(MI.getOperand(1));
  Cond.push_back(MI.getOperand(2));
}

bool PI32V2InstrInfo::analyzeBranch(MachineBasicBlock &MBB, MachineBasicBlock *&TBB,
                                    MachineBasicBlock *&FBB,
                                    SmallVectorImpl<MachineOperand> &Cond,
                                    bool AllowModify) const {
  MachineBasicBlock::iterator I = MBB.getLastNonDebugInstr();
  if (I == MBB.end())
    return false;
  if (!isUnpredicatedTerminator(*I))
    return false;
  MachineInstr *Last = &*I;
  MachineInstr *Prev = nullptr;
  if (I != MBB.begin()) {
    MachineBasicBlock::iterator J = std::prev(I);
    while (J != MBB.begin() && J->isDebugInstr())
      --J;
    if (!J->isDebugInstr() && isUnpredicatedTerminator(*J))
      Prev = &*J;
  }
  unsigned LO = Last->getOpcode();
  if (!Prev) {
    if (LO == PI32V2::GOTO) {
      TBB = Last->getOperand(0).getMBB();
      return false;
    }
    if (LO == PI32V2::BCC || LO == PI32V2::BCCi) {
      TBB = Last->getOperand(3).getMBB();
      condOf(*Last, Cond);
      return false;
    }
    return true;
  }
  unsigned PO = Prev->getOpcode();
  if ((PO == PI32V2::BCC || PO == PI32V2::BCCi) && LO == PI32V2::GOTO) {
    TBB = Prev->getOperand(3).getMBB();
    condOf(*Prev, Cond);
    FBB = Last->getOperand(0).getMBB();
    return false;
  }
  if (PO == PI32V2::GOTO && LO == PI32V2::GOTO) {
    TBB = Prev->getOperand(0).getMBB();
    if (AllowModify)
      Last->eraseFromParent();
    return false;
  }
  return true;
}

unsigned PI32V2InstrInfo::removeBranch(MachineBasicBlock &MBB, int *BytesRemoved) const {
  unsigned N = 0;
  MachineBasicBlock::iterator I = MBB.end();
  while (I != MBB.begin()) {
    --I;
    if (I->isDebugInstr())
      continue;
    unsigned O = I->getOpcode();
    if (O != PI32V2::GOTO && O != PI32V2::BCC && O != PI32V2::BCCi)
      break;
    I->eraseFromParent();
    I = MBB.end();
    ++N;
  }
  if (BytesRemoved)
    *BytesRemoved = N * 6;
  return N;
}

unsigned PI32V2InstrInfo::insertBranch(MachineBasicBlock &MBB, MachineBasicBlock *TBB,
                                       MachineBasicBlock *FBB, ArrayRef<MachineOperand> Cond,
                                       const DebugLoc &DL, int *BytesAdded) const {
  assert(TBB && "insertBranch: no destination");
  unsigned N = 0;
  if (Cond.empty()) {
    BuildMI(&MBB, DL, get(PI32V2::GOTO)).addMBB(TBB);
    N = 1;
  } else {
    BuildMI(&MBB, DL, get(Cond[0].getImm()))
        .add(Cond[1])
        .add(Cond[2])
        .add(Cond[3])
        .addMBB(TBB);
    N = 1;
    if (FBB) {
      BuildMI(&MBB, DL, get(PI32V2::GOTO)).addMBB(FBB);
      N = 2;
    }
  }
  if (BytesAdded)
    *BytesAdded = N * 6;
  return N;
}

bool PI32V2InstrInfo::reverseBranchCondition(SmallVectorImpl<MachineOperand> &Cond) const {
  using namespace PI32V2CC;
  static const unsigned Rev[] = {NE, EQ, GE, GT, LE, LT, GEU, GTU, LEU, LTU};
  Cond[1].setImm(Rev[Cond[1].getImm()]);
  return false;
}
