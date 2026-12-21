//===-- PI32V2CallingConv.td - JieLi's calling convention -----------------===//
//
// As JieLi's clang does it (docs/pi32v2-abi.md in Tugboat): every argument is cut
// into 32-bit words; the first four go in r0-r3, the rest on the stack, 4 bytes
// each, with no alignment to register pairs. Structs by value arrive as a pointer
// to the caller's copy (PI32V2ISelLowering.cpp makes the copy).
//
//===----------------------------------------------------------------------===//

def CC_PI32V2 : CallingConv<[
  CCIfType<[i1, i8, i16], CCPromoteToType<i32>>,
  CCIfType<[i32], CCAssignToReg<[R0, R1, R2, R3]>>,
  CCIfType<[i32], CCAssignToStack<4, 4>>
]>;

def RetCC_PI32V2 : CallingConv<[
  CCIfType<[i1, i8, i16], CCPromoteToType<i32>>,
  CCIfType<[i32], CCAssignToReg<[R0, R1]>>
]>;

// Kept across calls. RETS is listed so that a function that calls saves it.
def CSR_PI32V2 : CalleeSavedRegs<(add RETS, (sequence "R%u", 15, 4))>;
