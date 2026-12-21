//===-- PI32V2SelectionDAGInfo.cpp - pi32v2 target nodes ------------------===//

#include "PI32V2SelectionDAGInfo.h"

#define GET_SDNODE_DESC
#include "PI32V2GenSDNodeInfo.inc"

using namespace llvm;

PI32V2SelectionDAGInfo::PI32V2SelectionDAGInfo()
    : SelectionDAGGenTargetInfo(PI32V2GenSDNodeInfo) {}
