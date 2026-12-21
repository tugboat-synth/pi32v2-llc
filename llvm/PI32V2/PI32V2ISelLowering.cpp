//===-- PI32V2ISelLowering.cpp - pi32v2 DAG lowering ----------------------===//
//
// The calling convention is JieLi's (docs/pi32v2-abi.md): words in r0-r3, then
// the stack; structs by value as a pointer to the caller's copy; results in r0
// (and r1); bigger results through a hidden pointer (the front end's sret).
// There is no FPU in the default CPU: float and double are soft (libgcc names).
//
//===----------------------------------------------------------------------===//

#include "PI32V2ISelLowering.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "PI32V2MachineFunctionInfo.h"
#include "PI32V2SelectionDAGInfo.h"
#include "PI32V2Subtarget.h"
#include "llvm/CodeGen/CallingConvLower.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/MachineFunction.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

#define GET_CALLING_CONV_IMPL
#include "PI32V2GenCallingConv.inc"

PI32V2TargetLowering::PI32V2TargetLowering(const TargetMachine &TM, const PI32V2Subtarget &STI)
    : TargetLowering(TM, STI), STI(STI) {
  addRegisterClass(MVT::i32, &PI32V2::GPRRegClass);
  computeRegisterProperties(STI.getRegisterInfo());

  setStackPointerRegisterToSaveRestore(PI32V2::SP);
  setBooleanContents(ZeroOrOneBooleanContent);
  setMinFunctionAlignment(Align(2));
  setPrefFunctionAlignment(Align(2));
  setMinimumJumpTableEntries(INT_MAX);        // no jump tables yet

  for (MVT VT : MVT::integer_valuetypes()) {
    setLoadExtAction(ISD::EXTLOAD, VT, MVT::i1, Promote);
    setLoadExtAction(ISD::ZEXTLOAD, VT, MVT::i1, Promote);
    setLoadExtAction(ISD::SEXTLOAD, VT, MVT::i1, Promote);
  }

  setOperationAction(ISD::GlobalAddress, MVT::i32, Custom);
  setOperationAction(ISD::ExternalSymbol, MVT::i32, Custom);
  setOperationAction(ISD::BlockAddress, MVT::i32, Custom);
  setOperationAction(ISD::ConstantPool, MVT::i32, Custom);

  setOperationAction(ISD::BR_CC, MVT::i32, Custom);
  setOperationAction(ISD::BRCOND, MVT::Other, Expand);
  setOperationAction(ISD::BR_JT, MVT::Other, Expand);
  setOperationAction(ISD::SELECT_CC, MVT::i32, Custom);
  setOperationAction(ISD::SELECT, MVT::i32, Expand);
  setOperationAction(ISD::SETCC, MVT::i32, Expand);

  setOperationAction(ISD::SIGN_EXTEND_INREG, MVT::i1, Expand);
  for (unsigned Op : {ISD::SREM, ISD::UREM, ISD::SDIVREM, ISD::UDIVREM, ISD::MULHU, ISD::MULHS,
                      ISD::UMUL_LOHI, ISD::SMUL_LOHI, ISD::ROTL, ISD::ROTR,
                      ISD::CTPOP, ISD::CTTZ, ISD::SHL_PARTS, ISD::SRA_PARTS,
                      ISD::SRL_PARTS, ISD::UADDO_CARRY, ISD::USUBO_CARRY})
    setOperationAction(Op, MVT::i32, Expand);

  setOperationAction(ISD::CTLZ_ZERO_POISON, MVT::i32, Expand);    // as CTLZ: clz(0) is 32

  setOperationAction(ISD::VASTART, MVT::Other, Custom);
  setOperationAction(ISD::VAARG, MVT::Other, Expand);
  setOperationAction(ISD::VACOPY, MVT::Other, Expand);
  setOperationAction(ISD::VAEND, MVT::Other, Expand);
  setOperationAction(ISD::DYNAMIC_STACKALLOC, MVT::i32, Expand);
  setOperationAction(ISD::STACKSAVE, MVT::Other, Expand);
  setOperationAction(ISD::STACKRESTORE, MVT::Other, Expand);
  setOperationAction(ISD::RETURNADDR, MVT::i32, Custom);

  // Atomics: plain loads and stores, read-modify-write as __sync_*_4 calls, as in
  // JieLi's code.
  setMaxAtomicSizeInBitsSupported(32);
  for (unsigned Op : {ISD::ATOMIC_CMP_SWAP, ISD::ATOMIC_SWAP, ISD::ATOMIC_LOAD_ADD,
                      ISD::ATOMIC_LOAD_SUB, ISD::ATOMIC_LOAD_AND, ISD::ATOMIC_LOAD_OR,
                      ISD::ATOMIC_LOAD_XOR, ISD::ATOMIC_LOAD_NAND, ISD::ATOMIC_LOAD_MIN,
                      ISD::ATOMIC_LOAD_MAX, ISD::ATOMIC_LOAD_UMIN, ISD::ATOMIC_LOAD_UMAX})
    for (MVT VT : {MVT::i8, MVT::i16, MVT::i32})
      setOperationAction(Op, VT, Expand);
  setOperationAction(ISD::ATOMIC_FENCE, MVT::Other, Expand);
}

//===----------------------------------------------------------------------===//
// Arguments
//===----------------------------------------------------------------------===//

SDValue PI32V2TargetLowering::LowerFormalArguments(
    SDValue Chain, CallingConv::ID CC, bool IsVarArg, const SmallVectorImpl<ISD::InputArg> &Ins,
    const SDLoc &DL, SelectionDAG &DAG, SmallVectorImpl<SDValue> &InVals) const {
  MachineFunction &MF = DAG.getMachineFunction();
  MachineFrameInfo &MFI = MF.getFrameInfo();
  MachineRegisterInfo &RegInfo = MF.getRegInfo();

  SmallVector<CCValAssign, 16> ArgLocs;
  CCState CCInfo(CC, IsVarArg, MF, ArgLocs, *DAG.getContext());
  CCInfo.AnalyzeFormalArguments(Ins, CC_PI32V2);

  for (CCValAssign &VA : ArgLocs) {
    SDValue V;
    if (VA.isRegLoc()) {
      Register VReg = RegInfo.createVirtualRegister(&PI32V2::GPRRegClass);
      RegInfo.addLiveIn(VA.getLocReg(), VReg);
      V = DAG.getCopyFromReg(Chain, DL, VReg, VA.getLocVT());
    } else {
      // Stack words: [sp] on entry is the first.
      int FI = MFI.CreateFixedObject(4, VA.getLocMemOffset(), true);
      V = DAG.getLoad(VA.getLocVT(), DL, Chain, DAG.getFrameIndex(FI, MVT::i32),
                      MachinePointerInfo::getFixedStack(MF, FI));
    }
    // The caller extended small values; say so, then cut back to the value's type.
    if (VA.getLocInfo() == CCValAssign::SExt)
      V = DAG.getNode(ISD::AssertSext, DL, VA.getLocVT(), V, DAG.getValueType(VA.getValVT()));
    else if (VA.getLocInfo() == CCValAssign::ZExt)
      V = DAG.getNode(ISD::AssertZext, DL, VA.getLocVT(), V, DAG.getValueType(VA.getValVT()));
    if (VA.getLocInfo() != CCValAssign::Full)
      V = DAG.getNode(ISD::TRUNCATE, DL, VA.getValVT(), V);
    InVals.push_back(V);                      // byval: this is the pointer to the copy
  }

  if (IsVarArg) {
    // The prologue pushes the argument registers the named ones left free, right
    // below the stack words, so va_arg walks up through both.
    auto *FI = MF.getInfo<PI32V2MachineFunctionInfo>();
    unsigned Used = CCInfo.getFirstUnallocated(ArrayRef<MCPhysReg>(
        {PI32V2::R0, PI32V2::R1, PI32V2::R2, PI32V2::R3}));
    unsigned Save = 4 * (4 - Used);
    FI->setVarArgsSaveSize(Save);
    int Off = Save ? -int(Save) : CCInfo.getStackSize();
    FI->setVarArgsFrameIndex(MFI.CreateFixedObject(4, Off, true));
    for (unsigned R = Used; R < 4; ++R)
      MF.getRegInfo().addLiveIn(PI32V2::R0 + R);
  }
  return Chain;
}

SDValue PI32V2TargetLowering::lowerVASTART(SDValue Op, SelectionDAG &DAG) const {
  MachineFunction &MF = DAG.getMachineFunction();
  auto *FI = MF.getInfo<PI32V2MachineFunctionInfo>();
  SDLoc DL(Op);
  SDValue Addr = DAG.getFrameIndex(FI->getVarArgsFrameIndex(), MVT::i32);
  const Value *SV = cast<SrcValueSDNode>(Op.getOperand(2))->getValue();
  return DAG.getStore(Op.getOperand(0), DL, Addr, Op.getOperand(1), MachinePointerInfo(SV));
}

//===----------------------------------------------------------------------===//
// Calls
//===----------------------------------------------------------------------===//

SDValue PI32V2TargetLowering::LowerCall(CallLoweringInfo &CLI,
                                        SmallVectorImpl<SDValue> &InVals) const {
  SelectionDAG &DAG = CLI.DAG;
  SDLoc DL = CLI.DL;
  SDValue Chain = CLI.Chain, Callee = CLI.Callee;
  MachineFunction &MF = DAG.getMachineFunction();
  MachineFrameInfo &MFI = MF.getFrameInfo();

  SmallVector<CCValAssign, 16> ArgLocs;
  CCState CCInfo(CLI.CallConv, CLI.IsVarArg, MF, ArgLocs, *DAG.getContext());
  CCInfo.AnalyzeCallOperands(CLI.Outs, CC_PI32V2);
  unsigned NumBytes = CCInfo.getStackSize();

  // A tail call ("goto f" after the epilogue) when everything goes in registers
  // and the callee is a symbol, as JieLi does.
  if (CLI.IsTailCall) {
    bool ByVal = llvm::any_of(CLI.Outs, [](const ISD::OutputArg &O) { return O.Flags.isByVal(); });
    bool Sym = isa<GlobalAddressSDNode>(Callee) || isa<ExternalSymbolSDNode>(Callee);
    bool SRet = MF.getFunction().hasStructRetAttr() || CLI.CB && CLI.CB->hasStructRetAttr();
    CLI.IsTailCall = NumBytes == 0 && !ByVal && Sym && !SRet &&
                     CLI.CallConv == MF.getFunction().getCallingConv();
  }
  if (CLI.IsTailCall)
    MFI.setHasTailCall();

  // Structs by value: copy them into this frame and pass the copy's address.
  SmallVector<SDValue, 4> ByVal;
  for (unsigned I = 0; I != CLI.Outs.size(); ++I) {
    ISD::ArgFlagsTy Flags = CLI.Outs[I].Flags;
    if (!Flags.isByVal())
      continue;
    unsigned Size = Flags.getByValSize();
    Align A = Flags.getNonZeroByValAlign();
    int FI = MFI.CreateStackObject(Size, A, false);
    SDValue Ptr = DAG.getFrameIndex(FI, MVT::i32);
    Chain = DAG.getMemcpy(Chain, DL, Ptr, CLI.OutVals[I], DAG.getConstant(Size, DL, MVT::i32), A,
                          A, false, false, nullptr, std::nullopt, MachinePointerInfo(),
                          MachinePointerInfo());
    ByVal.push_back(Ptr);
  }

  if (!CLI.IsTailCall)
    Chain = DAG.getCALLSEQ_START(Chain, NumBytes, 0, DL);

  SmallVector<std::pair<unsigned, SDValue>, 4> Regs;
  SmallVector<SDValue, 8> Stores;
  SDValue SP;
  for (unsigned I = 0, J = 0; I != ArgLocs.size(); ++I) {
    CCValAssign &VA = ArgLocs[I];
    SDValue Arg = CLI.OutVals[I];
    switch (VA.getLocInfo()) {
    case CCValAssign::Full:
      break;
    case CCValAssign::SExt:
      Arg = DAG.getNode(ISD::SIGN_EXTEND, DL, VA.getLocVT(), Arg);
      break;
    case CCValAssign::ZExt:
      Arg = DAG.getNode(ISD::ZERO_EXTEND, DL, VA.getLocVT(), Arg);
      break;
    case CCValAssign::AExt:
      Arg = DAG.getNode(ISD::ANY_EXTEND, DL, VA.getLocVT(), Arg);
      break;
    default:
      llvm_unreachable("pi32v2: unexpected argument location");
    }
    if (CLI.Outs[I].Flags.isByVal())
      Arg = ByVal[J++];
    if (VA.isRegLoc()) {
      Regs.push_back({VA.getLocReg(), Arg});
      continue;
    }
    if (!SP)
      SP = DAG.getCopyFromReg(Chain, DL, PI32V2::SP, MVT::i32);
    SDValue Addr = DAG.getNode(ISD::ADD, DL, MVT::i32, SP,
                               DAG.getIntPtrConstant(VA.getLocMemOffset(), DL));
    Stores.push_back(DAG.getStore(Chain, DL, Arg, Addr, MachinePointerInfo()));
  }
  if (!Stores.empty())
    Chain = DAG.getNode(ISD::TokenFactor, DL, MVT::Other, Stores);

  SDValue Glue;
  for (auto &[R, V] : Regs) {
    Chain = DAG.getCopyToReg(Chain, DL, R, V, Glue);
    Glue = Chain.getValue(1);
  }

  if (auto *G = dyn_cast<GlobalAddressSDNode>(Callee))
    Callee = DAG.getTargetGlobalAddress(G->getGlobal(), DL, MVT::i32, G->getOffset());
  else if (auto *E = dyn_cast<ExternalSymbolSDNode>(Callee))
    Callee = DAG.getTargetExternalSymbol(E->getSymbol(), MVT::i32);

  SmallVector<SDValue, 8> Ops = {Chain, Callee};
  for (auto &[R, V] : Regs)
    Ops.push_back(DAG.getRegister(R, V.getValueType()));
  if (CLI.IsTailCall) {
    if (Glue)
      Ops.push_back(Glue);
    return DAG.getNode(PI32V2ISD::TAIL, DL, MVT::Other, Ops);
  }
  Ops.push_back(DAG.getRegisterMask(
      STI.getRegisterInfo()->getCallPreservedMask(MF, CLI.CallConv)));
  if (Glue)
    Ops.push_back(Glue);
  Chain = DAG.getNode(PI32V2ISD::CALL, DL, DAG.getVTList(MVT::Other, MVT::Glue), Ops);
  Glue = Chain.getValue(1);

  Chain = DAG.getCALLSEQ_END(Chain, NumBytes, 0, Glue, DL);
  Glue = Chain.getValue(1);

  SmallVector<CCValAssign, 2> RVLocs;
  CCState RetInfo(CLI.CallConv, CLI.IsVarArg, MF, RVLocs, *DAG.getContext());
  RetInfo.AnalyzeCallResult(CLI.Ins, RetCC_PI32V2);
  for (CCValAssign &VA : RVLocs) {
    SDValue V = DAG.getCopyFromReg(Chain, DL, VA.getLocReg(), VA.getLocVT(), Glue);
    Chain = V.getValue(1);
    Glue = V.getValue(2);
    if (VA.getLocVT() != VA.getValVT())
      V = DAG.getNode(ISD::TRUNCATE, DL, VA.getValVT(), V);
    InVals.push_back(V);
  }
  return Chain;
}

//===----------------------------------------------------------------------===//
// Returns
//===----------------------------------------------------------------------===//

bool PI32V2TargetLowering::CanLowerReturn(CallingConv::ID CC, MachineFunction &MF, bool IsVarArg,
                                          const SmallVectorImpl<ISD::OutputArg> &Outs,
                                          LLVMContext &Context, const Type *RetTy) const {
  SmallVector<CCValAssign, 2> RVLocs;
  CCState CCInfo(CC, IsVarArg, MF, RVLocs, Context);
  return CCInfo.CheckReturn(Outs, RetCC_PI32V2);
}

SDValue PI32V2TargetLowering::LowerReturn(SDValue Chain, CallingConv::ID CC, bool IsVarArg,
                                          const SmallVectorImpl<ISD::OutputArg> &Outs,
                                          const SmallVectorImpl<SDValue> &OutVals,
                                          const SDLoc &DL, SelectionDAG &DAG) const {
  MachineFunction &MF = DAG.getMachineFunction();
  SmallVector<CCValAssign, 2> RVLocs;
  CCState CCInfo(CC, IsVarArg, MF, RVLocs, *DAG.getContext());
  CCInfo.AnalyzeReturn(Outs, RetCC_PI32V2);

  SDValue Glue;
  SmallVector<SDValue, 4> Ops = {Chain};
  for (unsigned I = 0; I != RVLocs.size(); ++I) {
    CCValAssign &VA = RVLocs[I];
    SDValue V = OutVals[I];
    if (VA.getLocInfo() == CCValAssign::SExt)
      V = DAG.getNode(ISD::SIGN_EXTEND, DL, VA.getLocVT(), V);
    else if (VA.getLocInfo() == CCValAssign::ZExt)
      V = DAG.getNode(ISD::ZERO_EXTEND, DL, VA.getLocVT(), V);
    else if (VA.getLocInfo() == CCValAssign::AExt)
      V = DAG.getNode(ISD::ANY_EXTEND, DL, VA.getLocVT(), V);
    Chain = DAG.getCopyToReg(Chain, DL, VA.getLocReg(), V, Glue);
    Glue = Chain.getValue(1);
    Ops.push_back(DAG.getRegister(VA.getLocReg(), VA.getLocVT()));
  }
  Ops[0] = Chain;
  if (Glue)
    Ops.push_back(Glue);
  return DAG.getNode(PI32V2ISD::RET_GLUE, DL, MVT::Other, Ops);
}

//===----------------------------------------------------------------------===//
// Operations
//===----------------------------------------------------------------------===//

SDValue PI32V2TargetLowering::LowerOperation(SDValue Op, SelectionDAG &DAG) const {
  switch (Op.getOpcode()) {
  case ISD::GlobalAddress:
  case ISD::ExternalSymbol:
  case ISD::BlockAddress:
  case ISD::ConstantPool:
    return lowerGlobalAddress(Op, DAG);
  case ISD::BR_CC:
    return lowerBR_CC(Op, DAG);
  case ISD::SELECT_CC:
    return lowerSELECT_CC(Op, DAG);
  case ISD::VASTART:
    return lowerVASTART(Op, DAG);
  case ISD::RETURNADDR:
    return lowerRETURNADDR(Op, DAG);
  default:
    llvm_unreachable("pi32v2: an operation marked Custom is not lowered");
  }
}

// A symbol's address: "rN = symbol" (6 bytes, MOV_ABS32).
SDValue PI32V2TargetLowering::lowerGlobalAddress(SDValue Op, SelectionDAG &DAG) const {
  SDLoc DL(Op);
  SDValue T;
  if (auto *G = dyn_cast<GlobalAddressSDNode>(Op))
    T = DAG.getTargetGlobalAddress(G->getGlobal(), DL, MVT::i32, G->getOffset());
  else if (auto *E = dyn_cast<ExternalSymbolSDNode>(Op))
    T = DAG.getTargetExternalSymbol(E->getSymbol(), MVT::i32);
  else if (auto *B = dyn_cast<BlockAddressSDNode>(Op))
    T = DAG.getTargetBlockAddress(B->getBlockAddress(), MVT::i32, B->getOffset());
  else {
    auto *C = cast<ConstantPoolSDNode>(Op);
    T = DAG.getTargetConstantPool(C->getConstVal(), MVT::i32, C->getAlign(), C->getOffset());
  }
  return DAG.getNode(PI32V2ISD::WRAPPER, DL, MVT::i32, T);
}

static unsigned condOf(ISD::CondCode CC) {
  using namespace PI32V2CC;
  switch (CC) {
  case ISD::SETEQ: return EQ;
  case ISD::SETNE: return NE;
  case ISD::SETLT: return LT;
  case ISD::SETLE: return LE;
  case ISD::SETGT: return GT;
  case ISD::SETGE: return GE;
  case ISD::SETULT: return LTU;
  case ISD::SETULE: return LEU;
  case ISD::SETUGT: return GTU;
  case ISD::SETUGE: return GEU;
  default:
    llvm_unreachable("pi32v2: unexpected condition");
  }
}

// Compare-and-branch takes a register or an immediate on the right. The
// immediate forms are 12 bits (signed for "ifs", "==" and "!="; unsigned for
// "if" <, <=, >, >=), or a modified immediate in 6 bytes; small ones are taken
// here and the rest go in a register.
static bool smallCompareImm(unsigned C, int64_t V) {
  if (PI32V2CC::isSigned(C) || C == PI32V2CC::EQ || C == PI32V2CC::NE)
    return V >= -2048 && V <= 2047;
  return V >= 0 && V <= 4095;
}

SDValue PI32V2TargetLowering::lowerBR_CC(SDValue Op, SelectionDAG &DAG) const {
  SDLoc DL(Op);
  SDValue Chain = Op.getOperand(0), LHS = Op.getOperand(2), RHS = Op.getOperand(3);
  unsigned C = condOf(cast<CondCodeSDNode>(Op.getOperand(1))->get());
  if (auto *K = dyn_cast<ConstantSDNode>(RHS))
    if (smallCompareImm(C, K->getSExtValue()))
      RHS = DAG.getSignedTargetConstant(K->getSExtValue(), DL, MVT::i32);
  return DAG.getNode(PI32V2ISD::BR_CC, DL, MVT::Other, Chain, Op.getOperand(4), LHS, RHS,
                     DAG.getTargetConstant(C, DL, MVT::i32));
}

SDValue PI32V2TargetLowering::lowerSELECT_CC(SDValue Op, SelectionDAG &DAG) const {
  SDLoc DL(Op);
  unsigned C = condOf(cast<CondCodeSDNode>(Op.getOperand(4))->get());
  return DAG.getNode(PI32V2ISD::SELECT_CC, DL, Op.getValueType(), Op.getOperand(0),
                     Op.getOperand(1), DAG.getTargetConstant(C, DL, MVT::i32), Op.getOperand(2),
                     Op.getOperand(3));
}

SDValue PI32V2TargetLowering::lowerRETURNADDR(SDValue Op, SelectionDAG &DAG) const {
  if (Op.getConstantOperandVal(0) != 0)
    return DAG.getConstant(0, SDLoc(Op), MVT::i32);
  MachineFunction &MF = DAG.getMachineFunction();
  MF.getFrameInfo().setReturnAddressIsTaken(true);
  Register R = MF.addLiveIn(PI32V2::RETS, &PI32V2::GPRRegClass);   // copied at entry
  return DAG.getCopyFromReg(DAG.getEntryNode(), SDLoc(Op), R, MVT::i32);
}

// SELECT: if the condition holds, keep the true value; else the false one.
//   BB:    BCC cc, a, b, Join      (true: go on with t)
//   False: (falls through)
//   Join:  rd = phi(t from BB, f from False)
MachineBasicBlock *PI32V2TargetLowering::EmitInstrWithCustomInserter(MachineInstr &MI,
                                                                     MachineBasicBlock *BB) const {
  assert(MI.getOpcode() == PI32V2::SELECT && "pi32v2: unexpected custom insertion");
  const TargetInstrInfo &TII = *STI.getInstrInfo();
  DebugLoc DL = MI.getDebugLoc();
  const BasicBlock *LLVMBB = BB->getBasicBlock();
  MachineFunction *MF = BB->getParent();
  MachineFunction::iterator It = ++BB->getIterator();

  MachineBasicBlock *False = MF->CreateMachineBasicBlock(LLVMBB);
  MachineBasicBlock *Join = MF->CreateMachineBasicBlock(LLVMBB);
  MF->insert(It, False);
  MF->insert(It, Join);
  Join->splice(Join->begin(), BB, std::next(MachineBasicBlock::iterator(MI)), BB->end());
  Join->transferSuccessorsAndUpdatePHIs(BB);
  BB->addSuccessor(False);
  BB->addSuccessor(Join);
  False->addSuccessor(Join);

  BuildMI(BB, DL, TII.get(PI32V2::BCC))
      .addImm(MI.getOperand(3).getImm())
      .addReg(MI.getOperand(1).getReg())
      .addReg(MI.getOperand(2).getReg())
      .addMBB(Join);
  BuildMI(*Join, Join->begin(), DL, TII.get(PI32V2::PHI), MI.getOperand(0).getReg())
      .addReg(MI.getOperand(4).getReg())
      .addMBB(BB)
      .addReg(MI.getOperand(5).getReg())
      .addMBB(False);
  MI.eraseFromParent();
  return Join;
}

// Inline assembly: "r" is any of r0..r15.
PI32V2TargetLowering::ConstraintType
PI32V2TargetLowering::getConstraintType(StringRef Constraint) const {
  if (Constraint == "r")
    return C_RegisterClass;
  return TargetLowering::getConstraintType(Constraint);
}

std::pair<unsigned, const TargetRegisterClass *>
PI32V2TargetLowering::getRegForInlineAsmConstraint(const TargetRegisterInfo *TRI,
                                                   StringRef Constraint, MVT VT) const {
  if (Constraint == "r")
    return {0U, &PI32V2::GPRRegClass};
  return TargetLowering::getRegForInlineAsmConstraint(TRI, Constraint, VT);
}
