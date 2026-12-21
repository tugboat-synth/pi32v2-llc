//===-- PI32V2ISelDAGToDAG.cpp - pi32v2 instruction selection -------------===//

#include "MCTargetDesc/PI32V2AsmTable.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "PI32V2.h"
#include "PI32V2SelectionDAGInfo.h"
#include "PI32V2TargetMachine.h"
#include "llvm/CodeGen/MachineFunction.h"
#include "llvm/CodeGen/SelectionDAGISel.h"
#include "llvm/MC/MCInst.h"

using namespace llvm;

#define DEBUG_TYPE "pi32v2-isel"
#define PASS_NAME "pi32v2 DAG->DAG instruction selection"

namespace {

class PI32V2DAGToDAGISel : public SelectionDAGISel {
public:
  explicit PI32V2DAGToDAGISel(PI32V2TargetMachine &TM) : SelectionDAGISel(TM) {}

  void Select(SDNode *N) override;

  // Whether the assembler has an instruction for TMPL with its "$" replaced by V.
  bool fitsValue(int64_t V, StringRef Tmpl) const {
    auto [Pre, Post] = Tmpl.split('$');
    std::string Line = (Pre + Twine(V) + Post).str();
    MCInst I;
    std::string Err;
    return PI32V2::matchLine(Line, MF->getContext(), I, Err);
  }
  bool fits(SDNode *N, StringRef Tmpl) const {
    return fitsValue(cast<ConstantSDNode>(N)->getSExtValue(), Tmpl);
  }

  // base + offset for a load or store (PARENT).
  bool selectAddr(SDNode *Parent, SDValue N, SDValue &Base, SDValue &Off);
  // A frame index as base + 0.
  bool selectFrameAddr(SDValue N, SDValue &Base, SDValue &Off);

#include "PI32V2GenDAGISel.inc"
};

class PI32V2DAGToDAGISelLegacy : public SelectionDAGISelLegacy {
public:
  static char ID;
  explicit PI32V2DAGToDAGISelLegacy(PI32V2TargetMachine &TM)
      : SelectionDAGISelLegacy(ID, std::make_unique<PI32V2DAGToDAGISel>(TM)) {}
};

} // namespace

char PI32V2DAGToDAGISelLegacy::ID = 0;

FunctionPass *llvm::createPI32V2ISelDag(PI32V2TargetMachine &TM) {
  return new PI32V2DAGToDAGISelLegacy(TM);
}

// The instruction text a load or store with this offset would be, with "$" for the offset.
static std::string memTemplate(SDNode *Parent) {
  auto *M = cast<MemSDNode>(Parent);
  unsigned Bits = M->getMemoryVT().getSizeInBits();
  const char *W = Bits == 8 ? "b" : Bits == 16 ? "h" : "";
  if (isa<StoreSDNode>(Parent))
    return (Twine(W) + "[r9+$] = r8").str();
  auto *L = cast<LoadSDNode>(Parent);
  if (Bits == 32)
    return "r8 = [r9+$]";
  return (Twine("r8 = ") + W + "[r9+$] " +
          (L->getExtensionType() == ISD::SEXTLOAD ? "(s)" : "(u)")).str();
}

bool PI32V2DAGToDAGISel::selectAddr(SDNode *Parent, SDValue N, SDValue &Base, SDValue &Off) {
  SDLoc DL(N);
  if (auto *FI = dyn_cast<FrameIndexSDNode>(N)) {
    Base = CurDAG->getTargetFrameIndex(FI->getIndex(), MVT::i32);
    Off = CurDAG->getTargetConstant(0, DL, MVT::i32);
    return true;
  }
  if (N.getOpcode() == ISD::CopyFromReg &&
      cast<RegisterSDNode>(N.getOperand(1))->getReg() == PI32V2::SP) {
    Base = CurDAG->getRegister(PI32V2::SP, MVT::i32);
    Off = CurDAG->getTargetConstant(0, DL, MVT::i32);
    return true;
  }
  if (CurDAG->isBaseWithConstantOffset(N)) {
    int64_t C = cast<ConstantSDNode>(N.getOperand(1))->getSExtValue();
    SDValue B = N.getOperand(0);
    if (auto *FI = dyn_cast<FrameIndexSDNode>(B)) {
      // The final offset is known only once the frame is laid out; keep it small.
      if (C >= -1024 && C < 1024) {
        Base = CurDAG->getTargetFrameIndex(FI->getIndex(), MVT::i32);
        Off = CurDAG->getSignedTargetConstant(C, DL, MVT::i32);
        return true;
      }
    } else if (B.getOpcode() == ISD::CopyFromReg &&
               cast<RegisterSDNode>(B.getOperand(1))->getReg() == PI32V2::SP) {
      // Outgoing stack arguments: [sp+N].
      std::string T = memTemplate(Parent);
      T.replace(T.find("r9"), 2, "sp");
      if (fitsValue(C, T)) {
        Base = CurDAG->getRegister(PI32V2::SP, MVT::i32);
        Off = CurDAG->getSignedTargetConstant(C, DL, MVT::i32);
        return true;
      }
    } else if (fitsValue(C, memTemplate(Parent))) {
      Base = B;
      Off = CurDAG->getSignedTargetConstant(C, DL, MVT::i32);
      return true;
    }
  }
  Base = N;
  Off = CurDAG->getTargetConstant(0, DL, MVT::i32);
  return true;
}

bool PI32V2DAGToDAGISel::selectFrameAddr(SDValue N, SDValue &Base, SDValue &Off) {
  auto *FI = dyn_cast<FrameIndexSDNode>(N);
  if (!FI)
    return false;
  Base = CurDAG->getTargetFrameIndex(FI->getIndex(), MVT::i32);
  Off = CurDAG->getTargetConstant(0, SDLoc(N), MVT::i32);
  return true;
}

void PI32V2DAGToDAGISel::Select(SDNode *N) {
  if (N->isMachineOpcode()) {
    N->setNodeId(-1);
    return;
  }
  SelectCode(N);
}
