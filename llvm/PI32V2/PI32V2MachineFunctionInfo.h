//===-- PI32V2MachineFunctionInfo.h - per-function state ------------------===//

#ifndef LLVM_LIB_TARGET_PI32V2_PI32V2MACHINEFUNCTIONINFO_H
#define LLVM_LIB_TARGET_PI32V2_PI32V2MACHINEFUNCTIONINFO_H

#include "llvm/CodeGen/MachineFunction.h"

namespace llvm {

class PI32V2MachineFunctionInfo : public MachineFunctionInfo {
  // A variadic function pushes the argument registers its named arguments left
  // free (r1-r3, say) below the stack arguments: this many bytes.
  unsigned VarArgsSaveSize = 0;
  // The frame index of the first unnamed argument.
  int VarArgsFrameIndex = 0;

public:
  PI32V2MachineFunctionInfo(const Function &F, const TargetSubtargetInfo *STI) {}

  MachineFunctionInfo *
  clone(BumpPtrAllocator &Allocator, MachineFunction &DestMF,
        const DenseMap<MachineBasicBlock *, MachineBasicBlock *> &Src2DstMBB)
      const override {
    return DestMF.cloneInfo<PI32V2MachineFunctionInfo>(*this);
  }

  unsigned getVarArgsSaveSize() const { return VarArgsSaveSize; }
  void setVarArgsSaveSize(unsigned S) { VarArgsSaveSize = S; }
  int getVarArgsFrameIndex() const { return VarArgsFrameIndex; }
  void setVarArgsFrameIndex(int I) { VarArgsFrameIndex = I; }
};

} // namespace llvm

#endif
