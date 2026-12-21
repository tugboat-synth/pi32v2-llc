//===-- PI32V2.h - pi32v2 code generator ----------------------------------===//

#ifndef LLVM_LIB_TARGET_PI32V2_PI32V2_H
#define LLVM_LIB_TARGET_PI32V2_PI32V2_H

namespace llvm {
class FunctionPass;
class PI32V2TargetMachine;

FunctionPass *createPI32V2ISelDag(PI32V2TargetMachine &TM);
} // namespace llvm

#endif
