//===-- PI32V2.td - JieLi pi32v2 target -----------------------------------===//
//
// A clean-room description of JieLi's pi32v2 instruction set, written from what
// JieLi's own tools print (see toolchain/pi32v2/README.md in Tugboat).
//
//===----------------------------------------------------------------------===//

include "llvm/Target/Target.td"

// Optional instructions, as JieLi's compiler names them.
def FeatureFPRev1   : SubtargetFeature<"fprev1", "HasFPRev1", "true", "Single-precision FPU">;
def FeatureFPRev2   : SubtargetFeature<"fprev2", "HasFPRev2", "true", "Single- and double-precision FPU",
                                       [FeatureFPRev1]>;
def FeatureCordic   : SubtargetFeature<"cordic", "HasCordic", "true", "CORDIC instructions">;
def FeatureInstRev1 : SubtargetFeature<"instrev1", "HasInstRev1", "true", "Instruction set revision 1">;
def FeatureInstRev2 : SubtargetFeature<"instrev2", "HasInstRev2", "true", "Instruction set revision 2",
                                       [FeatureInstRev1]>;
def FeatureFullRep  : SubtargetFeature<"full-rep", "HasFullRep", "true", "Longer rep blocks">;

include "PI32V2RegisterInfo.td"
include "PI32V2InstrFormats.td"
include "PI32V2InstrInfo.td"
include "PI32V2CodeGen.td"
include "PI32V2CallingConv.td"

def PI32V2InstrInfo : InstrInfo;

defm : RemapAllTargetPseudoPointerOperands<GPR>;

def : ProcessorModel<"generic", NoSchedModel, []>;

def PI32V2 : Target {
  let InstructionSet = PI32V2InstrInfo;
}
