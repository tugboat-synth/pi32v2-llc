//===-- PI32V2AsmParser.cpp - pi32v2 assembler ----------------------------===//
//
// pi32v2 assembly reads like C ("r1 = r2 + 0x5", "[--sp] = {rets, r4}",
// "if (r1 == 0) goto .L3"), so lines are not matched by TableGen's matcher:
// each line is cut into a shape and values (PI32V2AsmTable.h), and the first
// instruction of that shape whose fields hold the values is taken. That is the
// shortest, as JieLi's assembler chooses. "a op= b" is also read as
// "a = a op b", which wins at equal length.
//
// "if (cond) {" opens a block of 1-4 instructions, with "} else {" 0-3 more,
// closed by "}" (JieLi's "it block"); the counts go into the head instruction.
// "rep 8 {" / "rep r3 {" repeats the block that follows; the head holds the
// block's size in bytes ("rep 0x4 0x8" as the disassembler prints it).
//
//===----------------------------------------------------------------------===//

#include "MCTargetDesc/PI32V2AsmTable.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "TargetInfo/PI32V2TargetInfo.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCExpr.h"
#include "llvm/MC/MCInst.h"
#include "llvm/MC/MCParser/AsmLexer.h"
#include "llvm/MC/MCParser/MCParsedAsmOperand.h"
#include "llvm/MC/MCParser/MCTargetAsmParser.h"
#include "llvm/MC/MCStreamer.h"
#include "llvm/MC/MCSubtargetInfo.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"
#include "llvm/Support/Regex.h"

using namespace llvm;
using namespace llvm::PI32V2;

namespace {

// The matcher keeps its own result; the generic parser still wants one operand.
struct PI32V2Operand : public MCParsedAsmOperand {
  SMLoc Start;
  explicit PI32V2Operand(SMLoc S) : Start(S) {}
  bool isToken() const override { return true; }
  bool isImm() const override { return false; }
  bool isReg() const override { return false; }
  bool isMem() const override { return false; }
  MCRegister getReg() const override { return MCRegister(); }
  SMLoc getStartLoc() const override { return Start; }
  SMLoc getEndLoc() const override { return Start; }
  void print(raw_ostream &OS, const MCAsmInfo &) const override { OS << "pi32v2 line"; }
};

class PI32V2AsmParser : public MCTargetAsmParser {
  MCInst Pending;            // the instruction parseInstruction matched
  MCSymbol *PendingDot = nullptr;   // "." in it: a label to place at it
  bool HavePending = false;

  // An open "if (...) {" or "rep N {" block.
  bool InBlock = false, InElse = false, IsRep = false;
  PValue RepCount;                          // the count: a number, or a register (IsRepReg)
  bool IsRepReg = false;
  MCInst Head;
  SmallVector<MCInst, 8> Body;
  unsigned Then = 0, Else = 0;
  SMLoc BlockLoc;

public:
  PI32V2AsmParser(const MCSubtargetInfo &STI, MCAsmParser &Parser,
                  const MCInstrInfo &MII)
      : MCTargetAsmParser(STI, MII) {
    setAvailableFeatures(ComputeAvailableFeatures(STI.getFeatureBits()));
  }

  FeatureBitset ComputeAvailableFeatures(const FeatureBitset &FB) const {
    return FB;
  }

  bool equalIsAsmAssignment() override { return false; }   // "r0 = 5" is an instruction

  bool tokenIsStartOfStatement(AsmToken::TokenKind K) override {
    return K == AsmToken::LBrac || K == AsmToken::RCurly || K == AsmToken::LCurly ||
           K == AsmToken::LParen || K == AsmToken::Minus || K == AsmToken::Star;
  }

  bool parseRegister(MCRegister &Reg, SMLoc &S, SMLoc &E) override {
    return Error(S, "pi32v2: no register operands outside instructions");
  }
  ParseStatus tryParseRegister(MCRegister &Reg, SMLoc &S, SMLoc &E) override {
    return ParseStatus::NoMatch;
  }

  void onLabelParsed(MCSymbol *Sym) override {
    if (InBlock)
      Error(getLexer().getLoc(), "pi32v2: a label inside an if block");
  }

  // Find the instruction for one line's text.
  bool match(StringRef Line, SMLoc Loc, MCInst &Inst) {
    std::string Key, Err;
    SmallVector<PValue, 8> Vals;
    int Words = 0;
    MCSymbol *Dot = nullptr;
    if (!parseLine(Line, getContext(), Key, Vals, Err, -1, &Words, &Dot))
      return Error(Loc, "pi32v2: " + Err);
    if (Dot)
      PendingDot = Dot;
    // No such shape: maybe a symbol is named like a word of the syntax.
    for (int W = Words - 1; W >= 0 && entriesFor(Key).empty(); --W) {
      std::string K2, E2;
      SmallVector<PValue, 8> V2;
      if (parseLine(Line, getContext(), K2, V2, E2, W) && !entriesFor(K2).empty()) {
        Key = K2;
        Vals = V2;
      }
    }
    // "a op= b" -> "a = a op b" first.
    struct Try { std::string Key; SmallVector<PValue, 8> Vals; };
    SmallVector<Try, 2> Tries;
    static const Regex Compound(
        "^([^=]*[^=<>!+*&|^-])(\\+|-|\\*|&|\\||\\^|<<|>>|>>>)=([^=].*)$");
    SmallVector<StringRef, 4> M;
    if (Compound.match(Line, &M) && !StringRef(M[3]).ltrim().starts_with("[")) {
      std::string Alt = (M[1].rtrim() + " = " + M[1].trim() + " " + M[2] + " " + M[3].ltrim()).str();
      std::string K2, E2;
      SmallVector<PValue, 8> V2;
      if (parseLine(Alt, getContext(), K2, V2, E2))
        Tries.push_back({K2, V2});
    }
    Tries.push_back({Key, Vals});
    // The shortest that holds the values; among equal lengths, the earlier try.
    const PIEntry *Best = nullptr;
    MCInst BestInst;
    for (unsigned R = 0; R != Tries.size(); ++R)
      for (const PIEntry &E : entriesFor(Tries[R].Key)) {
        if (Best && entryLen(E) >= entryLen(*Best))
          break;
        MCInst I;
        if (!buildInst(E, Tries[R].Vals, I))
          continue;
        if (!Best || entryLen(E) < entryLen(*Best)) {
          Best = &E;
          BestInst = I;
        }
        break;
      }
    if (!Best) {
      if (entriesFor(Key).empty())
        return Error(Loc, "pi32v2: no instruction reads like this");
      return Error(Loc, "pi32v2: a value does not fit this instruction");
    }
    Inst = BestInst;
    Inst.setLoc(Loc);
    return false;
  }

  void emit(const MCInst &I, MCStreamer &Out) {
    if (PendingDot) {
      Out.emitLabel(PendingDot);
      PendingDot = nullptr;
    }
    Out.emitInstruction(I, getSTI());
  }

  bool closeRep(SMLoc Loc, MCStreamer &Out) {
    InBlock = IsRep = false;
    unsigned Bytes = 0;
    for (const MCInst &I : Body)
      Bytes += entryLen(*entryOf(I.getOpcode()));
    SmallVector<PValue, 2> Vals = {PValue{int64_t(Bytes), nullptr}, RepCount};
    MCInst H;
    bool Ok = false;
    for (const PIEntry &E : entriesFor(IsRepReg ? "rep\x01rN" : "rep\x01\x01"))
      if ((Ok = buildInst(E, Vals, H)))
        break;
    if (!Ok) {
      Body.clear();
      return Error(BlockLoc, "pi32v2: a rep block of " + Twine(Bytes) +
                                 " bytes (or this count) does not fit");
    }
    H.setLoc(BlockLoc);
    emit(H, Out);
    for (const MCInst &I : Body)
      emit(I, Out);
    Body.clear();
    return false;
  }

  bool closeBlock(SMLoc Loc, MCStreamer &Out) {
    if (IsRep)
      return closeRep(Loc, Out);
    InBlock = InElse = false;
    if (Then < 1 || Then > 4 || Else > 3) {
      Body.clear();
      return Error(BlockLoc, "pi32v2: an if block holds 1-4 instructions, its else 0-3");
    }
    Head.setFlags((Then - 1) << 2 | Else);
    emit(Head, Out);
    for (const MCInst &I : Body)
      emit(I, Out);
    Body.clear();
    return false;
  }

  bool parseInstruction(ParseInstructionInfo &Info, StringRef Name, SMLoc NameLoc,
                        OperandVector &Operands) override {
    const char *Start = NameLoc.getPointer();
    while (!getLexer().is(AsmToken::EndOfStatement) && !getLexer().is(AsmToken::Eof))
      Lex();
    StringRef Line(Start, getLexer().getLoc().getPointer() - Start);
    Line = Line.split(';').first.trim();
    Operands.push_back(std::make_unique<PI32V2Operand>(NameLoc));
    HavePending = false;
    std::string Flat;
    for (char C : Line)
      if (!isspace(C))
        Flat += C;
    if (Flat == "}") {
      if (!InBlock)
        return Error(NameLoc, "pi32v2: '}' without an if block");
      Pending.clear();
      Pending.setOpcode(~0u);               // marks "close the block"
      HavePending = true;
      return false;
    }
    if (Flat.size() > 4 && StringRef(Flat).starts_with("rep") && Flat.back() == '{') {
      if (InBlock)
        return Error(NameLoc, "pi32v2: blocks do not nest");
      std::string Key, Err;
      SmallVector<PValue, 2> Vals;
      StringRef Arg = Line.drop_front(3).drop_back().trim();      // "rep X {"
      if (!parseLine(Arg, getContext(), Key, Vals, Err) || Vals.size() != 1 ||
          (Key != "\x01" && Key != "rN"))
        return Error(NameLoc, "pi32v2: rep takes a count (1-32) or a register");
      InBlock = IsRep = true;
      InElse = false;
      IsRepReg = Key == "rN";
      RepCount = Vals[0];
      BlockLoc = NameLoc;
      Then = Else = 0;
      return false;
    }
    if (Flat == "}else{") {
      if (!InBlock || InElse || IsRep)
        return Error(NameLoc, "pi32v2: '} else {' without an if block");
      InElse = true;
      return false;
    }
    if (match(Line, NameLoc, Pending)) {
      if (InBlock)                          // still one instruction of the block
        ++(InElse ? Else : Then);
      return true;
    }
    HavePending = true;
    return false;
  }

  bool matchAndEmitInstruction(SMLoc IDLoc, unsigned &Opcode, OperandVector &Operands,
                               MCStreamer &Out, uint64_t &ErrorInfo,
                               bool MatchingInlineAsm) override {
    if (!HavePending)
      return false;
    HavePending = false;
    if (Pending.getOpcode() == ~0u)
      return closeBlock(IDLoc, Out);
    const PIEntry *E = entryOf(Pending.getOpcode());
    if (E && entryIsITHead(*E)) {
      if (InBlock)
        return Error(IDLoc, "pi32v2: blocks do not nest");
      InBlock = true;
      InElse = false;
      Head = Pending;
      Then = Else = 0;
      BlockLoc = IDLoc;
      return false;
    }
    if (InBlock) {
      Body.push_back(Pending);
      ++(InElse ? Else : Then);
      return false;
    }
    emit(Pending, Out);
    return false;
  }

  void convertToMapAndConstraints(unsigned, const OperandVector &) override {}

  void onEndOfFile() override {
    if (InBlock)
      Error(BlockLoc, "pi32v2: an if block is not closed");
  }
};

} // namespace

extern "C" LLVM_EXTERNAL_VISIBILITY void LLVMInitializePI32V2AsmParser() {
  RegisterMCAsmParser<PI32V2AsmParser> X(getThePI32V2Target());
}
