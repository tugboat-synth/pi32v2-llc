//===-- PI32V2LowerIntrinsics.cpp - JieLi's llvm.pi32v2.* intrinsics ------===//
//
// JieLi's clang writes __builtin_pi32v2_<name> as calls of llvm.pi32v2.<name>, which
// this LLVM does not define. Each is one instruction: clz and rev8 become the generic
// ctlz and bswap (which have patterns), the rest inline assembly of that instruction.
//
//===----------------------------------------------------------------------===//

#include "PI32V2.h"
#include "llvm/IR/Function.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InlineAsm.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/Intrinsics.h"
#include "llvm/IR/Module.h"
#include "llvm/Pass.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

namespace {

class PI32V2LowerIntrinsics : public ModulePass {
public:
  static char ID;
  PI32V2LowerIntrinsics() : ModulePass(ID) {}
  StringRef getPassName() const override { return "pi32v2 JieLi intrinsics"; }
  bool runOnModule(Module &M) override;
};

} // namespace

char PI32V2LowerIntrinsics::ID = 0;

static Value *asmCall(IRBuilder<> &B, Type *Ret, StringRef Text, StringRef Cons,
                      ArrayRef<Value *> Args) {
  SmallVector<Type *, 2> Tys;
  for (Value *A : Args)
    Tys.push_back(A->getType());
  auto *FT = FunctionType::get(Ret, Tys, false);
  bool Side = Ret->isVoidTy();
  return B.CreateCall(InlineAsm::get(FT, Text, Cons, Side), Args);
}

static uint64_t constArg(CallInst *CI, unsigned N) {
  auto *C = dyn_cast<ConstantInt>(CI->getArgOperand(N));
  if (!C)
    report_fatal_error(Twine(CI->getCalledFunction()->getName()) +
                       ": the position and length must be constants");
  return C->getZExtValue();
}

bool PI32V2LowerIntrinsics::runOnModule(Module &M) {
  bool Changed = false;
  for (Function &F : make_early_inc_range(M)) {
    StringRef Name = F.getName();
    if (!F.isDeclaration() || !Name.consume_front("llvm.pi32v2."))
      continue;
    for (User *U : make_early_inc_range(F.users())) {
      auto *CI = dyn_cast<CallInst>(U);
      if (!CI || CI->getCalledFunction() != &F)
        continue;
      IRBuilder<> B(CI);
      Type *I32 = B.getInt32Ty(), *Void = B.getVoidTy();
      Value *A = CI->arg_size() ? CI->getArgOperand(0) : nullptr;
      Value *R = nullptr;
      if (Name == "clz")
        R = B.CreateIntrinsic(Intrinsic::ctlz, {I32}, {A, B.getFalse()});
      else if (Name == "rev8")
        R = B.CreateIntrinsic(Intrinsic::bswap, {I32}, {A});
      else if (Name == "cls" || Name == "zcmp")
        R = asmCall(B, I32, ("$0 = " + Name + "($1)").str(), "=r,r", {A});
      else if (Name == "popcount")
        R = asmCall(B, I32, "$0 = popcnt($1)", "=r,r", {A});
      else if (Name == "uextra" || Name == "sextra")
        R = asmCall(B, I32,
                    ("$0 = " + Name + "($1, p:" + Twine(constArg(CI, 1)) +
                     ", l:" + Twine(constArg(CI, 2)) + ")").str(),
                    "=r,r", {A});
      else if (Name == "flush" || Name == "flushinv" || Name == "iflush" || Name == "pfetch")
        R = asmCall(B, Void, (Name + " [$0]").str(), "r,~{memory}", {A});
      else if (Name == "cli" || Name == "sti" || Name == "csync" || Name == "lockset" ||
               Name == "lockclr" || Name == "nop" || Name == "trigger")
        R = asmCall(B, Void, Name, "~{memory}", {});
      else
        report_fatal_error("llvm.pi32v2." + Twine(Name) + " is not supported");
      if (!CI->getType()->isVoidTy())
        CI->replaceAllUsesWith(R);
      CI->eraseFromParent();
      Changed = true;
    }
    if (F.use_empty())
      F.eraseFromParent();
  }
  return Changed;
}

ModulePass *llvm::createPI32V2LowerIntrinsics() { return new PI32V2LowerIntrinsics(); }
