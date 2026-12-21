//===-- PI32V2TargetMachine.cpp - pi32v2 target machine -------------------===//

#include "PI32V2TargetMachine.h"
#include "PI32V2.h"
#include "PI32V2MachineFunctionInfo.h"
#include "TargetInfo/PI32V2TargetInfo.h"
#include "llvm/CodeGen/Passes.h"
#include "llvm/CodeGen/TargetLoweringObjectFileImpl.h"
#include "llvm/CodeGen/TargetPassConfig.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"

using namespace llvm;

extern "C" LLVM_EXTERNAL_VISIBILITY void LLVMInitializePI32V2Target() {
  RegisterTargetMachine<PI32V2TargetMachine> X(getThePI32V2Target());
}

PI32V2TargetMachine::PI32V2TargetMachine(const Target &T, const Triple &TT, StringRef CPU,
                                         StringRef FS, const TargetOptions &Options,
                                         std::optional<Reloc::Model> RM,
                                         std::optional<CodeModel::Model> CM,
                                         CodeGenOptLevel OL, bool JIT)
    : CodeGenTargetMachineImpl(T, TT.computeDataLayout(), TT, CPU, FS, Options,
                               RM.value_or(Reloc::Static),
                               getEffectiveCodeModel(CM, CodeModel::Small), OL),
      TLOF(std::make_unique<TargetLoweringObjectFileELF>()),
      Subtarget(TT, CPU, FS, *this) {
  initAsmInfo();
}

PI32V2TargetMachine::~PI32V2TargetMachine() = default;

MachineFunctionInfo *PI32V2TargetMachine::createMachineFunctionInfo(
    BumpPtrAllocator &Allocator, const Function &F, const TargetSubtargetInfo *STI) const {
  return PI32V2MachineFunctionInfo::create<PI32V2MachineFunctionInfo>(Allocator, F, STI);
}

namespace {
class PI32V2PassConfig : public TargetPassConfig {
public:
  PI32V2PassConfig(PI32V2TargetMachine &TM, PassManagerBase &PM) : TargetPassConfig(TM, PM) {}
  PI32V2TargetMachine &getPI32V2TargetMachine() const { return getTM<PI32V2TargetMachine>(); }

  void addIRPasses() override {
    addPass(createPI32V2LowerIntrinsics());
    addPass(createAtomicExpandLegacyPass());
    TargetPassConfig::addIRPasses();
  }
  bool addInstSelector() override {
    addPass(createPI32V2ISelDag(getPI32V2TargetMachine()));
    return false;
  }
};
} // namespace

TargetPassConfig *PI32V2TargetMachine::createPassConfig(PassManagerBase &PM) {
  return new PI32V2PassConfig(*this, PM);
}
