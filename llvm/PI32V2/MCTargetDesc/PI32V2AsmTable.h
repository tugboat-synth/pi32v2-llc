//===-- PI32V2AsmTable.h - pi32v2 text to instructions --------------------===//
//
// The assembler's view of the instruction table (generated from isa.tsv): a
// line of pi32v2 assembly is cut into a shape (the text with every register,
// number and list replaced by a placeholder, spaces dropped) and values, in
// the order the disassembler prints them (toolchain/pi32v2/infer.py parse()).
// Each instruction with that shape says how its operands come from the values.
//
//===----------------------------------------------------------------------===//

#ifndef LLVM_LIB_TARGET_PI32V2_MCTARGETDESC_PI32V2ASMTABLE_H
#define LLVM_LIB_TARGET_PI32V2_MCTARGETDESC_PI32V2ASMTABLE_H

#include "llvm/ADT/ArrayRef.h"
#include "llvm/ADT/STLFunctionalExtras.h"
#include "llvm/ADT/SmallVector.h"
#include "llvm/ADT/StringRef.h"
#include <cstdint>
#include <string>

namespace llvm {
class MCContext;
class MCExpr;
class MCInst;
class MCSymbol;

namespace PI32V2 {

struct PIEntry {
  const char *Key;
  unsigned Opcode;
  uint8_t Len;
  bool ITHead;
  uint16_t First;
  uint8_t N;
};

// One value of a line: a number, a register number (lane: r*2+h; byte: r*4+k;
// pair: the low register), a bit set (lists, modes), or a symbol expression.
struct PValue {
  int64_t Val = 0;
  const MCExpr *Expr = nullptr;
};

// Cut LINE into its key and values. Symbols are made in CTX. False: not pi32v2
// syntax (an unknown list register, say); Err says why. FORCESYM: read the
// FORCESYM-th word of the syntax as a symbol instead; NUMWORDS: how many there are.
// DOT: "." (this instruction) is a symbol made here; the caller places it.
bool parseLine(StringRef Line, MCContext &Ctx, std::string &Key,
               SmallVectorImpl<PValue> &Vals, std::string &Err, int ForceSym = -1,
               int *NumWords = nullptr, MCSymbol **Dot = nullptr);

// The instruction for one line: as the assembler reads it, the shortest that holds
// the values ("a op= b" is also tried as "a = a op b"). FIX, if given, may change
// the values before they are fitted (the code generator puts its expressions in
// for placeholder symbols). False: Err says why.
bool matchLine(StringRef Line, MCContext &Ctx, MCInst &Inst, std::string &Err,
               MCSymbol **Dot = nullptr,
               function_ref<void(SmallVectorImpl<PValue> &)> Fix = nullptr);

// The instructions whose shape is KEY, in the assembler's order (length, then encoding).
ArrayRef<PIEntry> entriesFor(StringRef Key);

// Build E's MCInst from VALS. False if a value does not fit E (or E cannot take a
// symbol where VALS has one).
bool buildInst(const PIEntry &E, ArrayRef<PValue> Vals, MCInst &Inst);

// The entry for an opcode the assembler built, or null.
const PIEntry *entryOf(unsigned Opcode);

// The values an MCInst of entry E was built from.
void valuesOf(const PIEntry &E, const MCInst &Inst, SmallVectorImpl<PValue> &Vals);

unsigned entryLen(const PIEntry &E);
bool entryIsITHead(const PIEntry &E);

// The fixup (index into PIFixups) of E's operand built from a symbol, or -1.
int symbolFixup(const PIEntry &E, ArrayRef<PValue> Vals);

// Whether fixup K has an ELF relocation (so its target may be in another section).
bool fixupHasReloc(unsigned K);

} // namespace PI32V2
} // namespace llvm

#endif
