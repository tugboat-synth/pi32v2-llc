//===-- PI32V2SelectionDAGInfo.h - pi32v2 target nodes --------------------===//

#ifndef LLVM_LIB_TARGET_PI32V2_PI32V2SELECTIONDAGINFO_H
#define LLVM_LIB_TARGET_PI32V2_PI32V2SELECTIONDAGINFO_H

#include "llvm/CodeGen/SelectionDAGTargetInfo.h"

#define GET_SDNODE_ENUM
#include "PI32V2GenSDNodeInfo.inc"

namespace llvm {
class PI32V2SelectionDAGInfo : public SelectionDAGGenTargetInfo {
public:
  PI32V2SelectionDAGInfo();
};
} // namespace llvm

#endif
