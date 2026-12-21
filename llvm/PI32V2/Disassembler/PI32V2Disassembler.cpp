//===-- PI32V2Disassembler.cpp - pi32v2 disassembler ----------------------===//
//
// Instructions are 2, 4 or 6 bytes; the first halfword gives the length
// (PI32V2GenLength.inc). Encodings that overlap are split into decoder layers
// (L0, L1, ...), tried in order: the first that decodes wins, which is the most
// specific family, as JieLi's disassembler chooses.
//
//===----------------------------------------------------------------------===//

#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "TargetInfo/PI32V2TargetInfo.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCDecoder.h"
#include "llvm/MC/MCDecoderOps.h"
#include "llvm/MC/MCDisassembler/MCDisassembler.h"
#include "llvm/MC/MCInst.h"
#include "llvm/MC/MCSubtargetInfo.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"
#include "llvm/Support/MathExtras.h"

using namespace llvm;
using namespace llvm::MCD;

#define DEBUG_TYPE "pi32v2-disassembler"

using DecodeStatus = MCDisassembler::DecodeStatus;

namespace {
class PI32V2Disassembler : public MCDisassembler {
public:
  PI32V2Disassembler(const MCSubtargetInfo &STI, MCContext &Ctx)
      : MCDisassembler(STI, Ctx) {}

  DecodeStatus getInstruction(MCInst &MI, uint64_t &Size,
                              ArrayRef<uint8_t> Bytes, uint64_t Address,
                              raw_ostream &CStream) const override;
};
} // namespace

static const MCPhysReg GPRRegs[16] = {
    PI32V2::R0,  PI32V2::R1,  PI32V2::R2,  PI32V2::R3,  PI32V2::R4,  PI32V2::R5,
    PI32V2::R6,  PI32V2::R7,  PI32V2::R8,  PI32V2::R9,  PI32V2::R10, PI32V2::R11,
    PI32V2::R12, PI32V2::R13, PI32V2::R14, PI32V2::R15};

static const MCPhysReg PRRegs[8] = {PI32V2::R1_R0,   PI32V2::R3_R2,
                                    PI32V2::R5_R4,   PI32V2::R7_R6,
                                    PI32V2::R9_R8,   PI32V2::R11_R10,
                                    PI32V2::R13_R12, PI32V2::R15_R14};

// Set by a table operand whose field value no instruction uses: the word is
// then not an instruction at all (no later layer may claim it).
static bool GapHit;

// A modified immediate (as in Thumb-2): a byte; the byte repeated in two or
// four places; or 1bcdefgh rotated right.
static uint32_t modImm(uint64_t F) {
  unsigned Top = F >> 8 & 15;
  uint32_t X = F & 0xff;
  switch (Top) {
  case 0:
    return X;
  case 1:
    return X << 16 | X;
  case 2:
    return X << 24 | X << 8;
  case 3:
    return X * 0x01010101u;
  }
  uint32_t V = 0x80 | (F & 0x7f);
  unsigned R = F >> 7 & 31;
  return V >> R | V << (32 - R);
}

static DecodeStatus DecodeGPRRegisterClass(MCInst &MI, uint64_t F, uint64_t,
                                           const MCDisassembler *) {
  if (F > 15)
    return MCDisassembler::Fail;
  MI.addOperand(MCOperand::createReg(GPRRegs[F]));
  return MCDisassembler::Success;
}

static DecodeStatus DecodePRRegisterClass(MCInst &MI, uint64_t F, uint64_t,
                                          const MCDisassembler *) {
  if (F > 7)
    return MCDisassembler::Fail;
  MI.addOperand(MCOperand::createReg(PRRegs[F]));
  return MCDisassembler::Success;
}

static DecodeStatus decodeLane(MCInst &MI, uint64_t F, uint64_t,
                               const MCDisassembler *) {
  MI.addOperand(MCOperand::createReg(GPRRegs[F >> 1 & 15]));
  MI.addOperand(MCOperand::createImm(F & 1));
  return MCDisassembler::Success;
}

static DecodeStatus decodeByte(MCInst &MI, uint64_t F, uint64_t,
                               const MCDisassembler *) {
  MI.addOperand(MCOperand::createReg(GPRRegs[F >> 2 & 15]));
  MI.addOperand(MCOperand::createImm(F & 3));
  return MCDisassembler::Success;
}

#include "PI32V2GenOperands.inc"

#include "PI32V2GenDisassemblerTables.inc"

#include "PI32V2GenLength.inc"

static unsigned lengthOf(uint16_t A) {
  size_t Lo = 0, Hi = std::size(LengthRanges);
  while (Lo + 1 < Hi) {
    size_t Mid = (Lo + Hi) / 2;
    if (LengthRanges[Mid].Lo <= A)
      Lo = Mid;
    else
      Hi = Mid;
  }
  return LengthRanges[Lo].Len;
}

template <typename InsnType, size_t N>
static DecodeStatus tryLayers(const uint8_t *const (&Tables)[N], MCInst &MI,
                              InsnType Insn, uint64_t Address,
                              const MCDisassembler *D,
                              const MCSubtargetInfo &STI) {
  for (const uint8_t *T : Tables) {
    MI.clear();
    GapHit = false;
    DecodeStatus S = decodeInstruction(T, MI, Insn, Address, D, STI);
    if (S != MCDisassembler::Fail || GapHit)
      return S;
  }
  return MCDisassembler::Fail;
}

DecodeStatus PI32V2Disassembler::getInstruction(MCInst &MI, uint64_t &Size,
                                                ArrayRef<uint8_t> Bytes,
                                                uint64_t Address,
                                                raw_ostream &CS) const {
  Size = 2;
  if (Bytes.size() < 2) {
    Size = Bytes.size();
    return MCDisassembler::Fail;
  }
  unsigned Len = lengthOf(Bytes[0] | Bytes[1] << 8);
  if (!Len || Bytes.size() < Len)
    return MCDisassembler::Fail;
  uint64_t W = 0;
  for (unsigned I = 0; I < Len; ++I)
    W |= uint64_t(Bytes[I]) << (8 * I);
  DecodeStatus S;
  if (Len == 2)
    S = tryLayers(Tables2, MI, uint16_t(W), Address, this, STI);
  else if (Len == 4)
    S = tryLayers(Tables4, MI, uint32_t(W), Address, this, STI);
  else
    S = tryLayers(Tables6, MI, W, Address, this, STI);
  if (S != MCDisassembler::Fail)
    Size = Len;
  return S;
}

static MCDisassembler *createPI32V2Disassembler(const Target &T,
                                                const MCSubtargetInfo &STI,
                                                MCContext &Ctx) {
  return new PI32V2Disassembler(STI, Ctx);
}

extern "C" LLVM_EXTERNAL_VISIBILITY void LLVMInitializePI32V2Disassembler() {
  TargetRegistry::RegisterMCDisassembler(getThePI32V2Target(),
                                         createPI32V2Disassembler);
}
