//===-- PI32V2Fixups.h - pi32v2 fixups and operand inverses ---------------===//
//
// Generated tables (PI32V2GenInverse.inc): for each operand type, the field
// value that gives an operand value; for each fixup, where its field lies.
// A pc-relative operand is target - (instruction address + length).
//
//===----------------------------------------------------------------------===//

#ifndef LLVM_LIB_TARGET_PI32V2_MCTARGETDESC_PI32V2FIXUPS_H
#define LLVM_LIB_TARGET_PI32V2_MCTARGETDESC_PI32V2FIXUPS_H

#include "llvm/Support/MathExtras.h"
#include <cstdint>

namespace llvm {
namespace PI32V2 {

// The field (12 bits) of a modified immediate with value V, as JieLi's
// assembler picks it: the plain forms first, then the smallest rotation.
inline bool invModImm(uint32_t V, uint64_t &F) {
  uint32_t B = V & 0xff;
  if (V == B) { F = B; return true; }
  if (V == (B << 16 | B)) { F = 0x100 | B; return true; }
  uint32_t H = V >> 8 & 0xff;
  if (V == (H << 24 | H << 8)) { F = 0x200 | H; return true; }
  if (V == B * 0x01010101u) { F = 0x300 | B; return true; }
  for (unsigned R = 8; R < 32; ++R) {
    uint32_t X = V << R | V >> (32 - R);           // undo a right rotation by R
    if (X >= 0x80 && X <= 0xff) { F = R << 7 | (X & 0x7f); return true; }
  }
  return false;
}

// The value a field gives: as the disassembler's decoders, for the encoder's checks.
inline uint32_t modImm(uint64_t F) {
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

// Two operand values are the same as 32-bit numbers (-1 and 0xffffffff).
inline bool sameValue(int64_t A, int64_t B) { return uint32_t(A) == uint32_t(B); }

#include "PI32V2GenInverse.inc"

} // namespace PI32V2
} // namespace llvm

#endif
