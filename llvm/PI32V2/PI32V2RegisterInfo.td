//===-- PI32V2RegisterInfo.td - pi32v2 registers --------------------------===//

let Namespace = "PI32V2" in {
def sub_lo : SubRegIndex<32>;
def sub_hi : SubRegIndex<32, 32>;
}

class PIReg<bits<16> enc, string n> : Register<n> {
  let HWEncoding = enc;
  let Namespace = "PI32V2";
}

// A pair r(n+1)_r(n): 64-bit values, low half in the even register.
class PIPair<bits<16> enc, string n, Register lo, Register hi> : RegisterWithSubRegs<n, [lo, hi]> {
  let HWEncoding = enc;
  let Namespace = "PI32V2";
  let SubRegIndices = [sub_lo, sub_hi];
  let CoveredBySubRegs = 1;
}

def R0 : PIReg<0, "r0">;
def R1 : PIReg<1, "r1">;
def R2 : PIReg<2, "r2">;
def R3 : PIReg<3, "r3">;
def R4 : PIReg<4, "r4">;
def R5 : PIReg<5, "r5">;
def R6 : PIReg<6, "r6">;
def R7 : PIReg<7, "r7">;
def R8 : PIReg<8, "r8">;
def R9 : PIReg<9, "r9">;
def R10 : PIReg<10, "r10">;
def R11 : PIReg<11, "r11">;
def R12 : PIReg<12, "r12">;
def R13 : PIReg<13, "r13">;
def R14 : PIReg<14, "r14">;
def R15 : PIReg<15, "r15">;

// Special registers the code generator names: the stack pointer and the return address.
def SP : PIReg<0, "sp">;
def RETS : PIReg<0, "rets">;

def R1_R0 : PIPair<0, "r1_r0", R0, R1>;
def R3_R2 : PIPair<2, "r3_r2", R2, R3>;
def R5_R4 : PIPair<4, "r5_r4", R4, R5>;
def R7_R6 : PIPair<6, "r7_r6", R6, R7>;
def R9_R8 : PIPair<8, "r9_r8", R8, R9>;
def R11_R10 : PIPair<10, "r11_r10", R10, R11>;
def R13_R12 : PIPair<12, "r13_r12", R12, R13>;
def R15_R14 : PIPair<14, "r15_r14", R14, R15>;

def GPR : RegisterClass<"PI32V2", [i32], 32, (sequence "R%u", 0, 15)>;
def PR : RegisterClass<"PI32V2", [i64], 64, (add R1_R0, R3_R2, R5_R4, R7_R6, R9_R8, R11_R10, R13_R12, R15_R14)>;

// r0-r7: some 2-byte instructions (byte and halfword extension) have 3-bit register fields only.
def GPRL : RegisterClass<"PI32V2", [i32], 32, (sequence "R%u", 0, 7)>;

// A memory base: a register or sp.
def GPRSP : RegisterClass<"PI32V2", [i32], 32, (add GPR, SP)>;
def SPECIAL : RegisterClass<"PI32V2", [i32], 32, (add RETS)> { let isAllocatable = 0; }
