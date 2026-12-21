//===-- PI32V2TargetMachine.h - pi32v2 target machine ---------------------===//

#ifndef LLVM_LIB_TARGET_PI32V2_PI32V2TARGETMACHINE_H
#define LLVM_LIB_TARGET_PI32V2_PI32V2TARGETMACHINE_H

#include "PI32V2Subtarget.h"
#include "llvm/CodeGen/CodeGenTargetMachineImpl.h"
#include <optional>

namespace llvm {

class PI32V2TargetMachine : public CodeGenTargetMachineImpl {
  std::unique_ptr<TargetLoweringObjectFile> TLOF;
  PI32V2Subtarget Subtarget;

public:
  PI32V2TargetMachine(const Target &T, const Triple &TT, StringRef CPU, StringRef FS,
                      const TargetOptions &Options, std::optional<Reloc::Model> RM,
                      std::optional<CodeModel::Model> CM, CodeGenOptLevel OL, bool JIT);
  ~PI32V2TargetMachine() override;

  const PI32V2Subtarget *getSubtargetImpl(const Function &) const override {
    return &Subtarget;
  }
  TargetPassConfig *createPassConfig(PassManagerBase &PM) override;
  TargetLoweringObjectFile *getObjFileLowering() const override { return TLOF.get(); }
  MachineFunctionInfo *createMachineFunctionInfo(BumpPtrAllocator &Allocator, const Function &F,
                                                 const TargetSubtargetInfo *STI) const override;
};

} // namespace llvm

#endif
