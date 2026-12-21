//===-- PI32V2AsmTable.cpp - pi32v2 text to instructions ------------------===//

#include "MCTargetDesc/PI32V2AsmTable.h"
#include "MCTargetDesc/PI32V2Fixups.h"
#include "MCTargetDesc/PI32V2MCTargetDesc.h"
#include "llvm/ADT/DenseMap.h"
#include "llvm/ADT/StringSet.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCExpr.h"
#include "llvm/MC/MCInst.h"
#include "llvm/Support/Regex.h"
#include <algorithm>
#include <cctype>
#include <cstring>

using namespace llvm;

namespace llvm {
namespace PI32V2 {
#include "PI32V2GenAsmTable.inc"
} // namespace PI32V2
} // namespace llvm

using namespace llvm::PI32V2;

// The order registers print in lists, and the bit each has in a list's value.
static int listBit(StringRef N) {
  static const char *const Special[] = {"pc",   "sp",   "ssp",  "usp",  "icfg",
                                        "icfgs", "icfgn", "sspn", "uspn", "cnum",
                                        "psr",  "sr4",  "rets", "retx", "rete",
                                        "reti"};
  if (N.size() >= 2 && N[0] == 'r' && isdigit(N[1])) {
    unsigned R;
    if (!N.drop_front().getAsInteger(10, R) && R < 16)
      return R;
  }
  for (unsigned I = 0; I != std::size(Special); ++I)
    if (N == Special[I])
      return 16 + I;
  return -1;
}

static int modeBit(StringRef N) {
  static const char *const Modes[] = {
      "rnd", "ssat", "usat", "sat", "msat", "savg", "uavg",  "stou",
      "u",   "s",    "v",    "vb",  "vh",   "c",    "f",     "m",
      "x2",  "trunc", "floor", "even", "ceil", "brev"};
  for (unsigned I = 0; I != std::size(Modes); ++I)
    if (N == Modes[I])
      return I;
  return -1;
}

// Words that appear in instruction shapes: any other name is a symbol.
static bool isShapeWord(StringRef W) {
  static const StringSet<> Words = [] {
    StringSet<> S;
    for (const PIEntry &E : PIEntries) {
      const char *P = E.Key;
      while (*P) {
        if (isalpha(*P) || *P == '_') {
          const char *Q = P;
          while (isalnum(*Q) || *Q == '_')
            ++Q;
          S.insert(StringRef(P, Q - P));
          P = Q;
        } else {
          ++P;
        }
      }
    }
    return S;
  }();
  return Words.contains(W);
}

static bool isWordChar(char C) { return isalnum(C) || C == '_'; }

static bool isRegName(StringRef W) {
  StringRef D = W.starts_with("sr") ? W.drop_front(2) : W.starts_with("r") ? W.drop_front(1) : "";
  return !D.empty() && all_of(D, [](char C) { return isdigit(C); });
}

// A symbol expression in parentheses, as JieLi's compiler writes them:
// "(.L_MergedGlobals.17 + 468)". Numbers, symbols, + and -, nested parentheses.
namespace {
struct ExprParser {
  const char *P, *End;
  MCContext &Ctx;
  bool HasSym = false;
  void ws() {
    while (P < End && *P == ' ')
      ++P;
  }
  const MCExpr *term() {
    ws();
    if (P >= End)
      return nullptr;
    if (*P == '(') {
      ++P;
      const MCExpr *E = expr();
      ws();
      if (!E || P >= End || *P != ')')
        return nullptr;
      ++P;
      return E;
    }
    if (*P == '-') {
      ++P;
      const MCExpr *E = term();
      return E ? MCUnaryExpr::createMinus(E, Ctx) : nullptr;
    }
    if (isdigit(*P)) {
      uint64_t X = 0;
      if (P + 1 < End && P[0] == '0' && (P[1] == 'x' || P[1] == 'X')) {
        P += 2;
        while (P < End && isxdigit(*P))
          X = X * 16 + (isdigit(*P) ? *P - '0' : tolower(*P) - 'a' + 10), ++P;
      } else {
        while (P < End && isdigit(*P))
          X = X * 10 + (*P - '0'), ++P;
      }
      return MCConstantExpr::create(int64_t(X), Ctx);
    }
    if (isalpha(*P) || *P == '_' || *P == '.' || *P == '$') {
      const char *Q = P;
      while (Q < End && (isWordChar(*Q) || *Q == '.' || *Q == '$'))
        ++Q;
      StringRef W(P, Q - P);
      if (isRegName(W))
        return nullptr;
      P = Q;
      HasSym = true;
      return MCSymbolRefExpr::create(Ctx.getOrCreateSymbol(W), Ctx);
    }
    return nullptr;
  }
  const MCExpr *expr() {
    const MCExpr *E = term();
    while (E) {
      ws();
      if (P >= End || (*P != '+' && *P != '-'))
        break;
      char Op = *P++;
      const MCExpr *R = term();
      if (!R)
        return nullptr;
      E = Op == '+' ? (const MCExpr *)MCBinaryExpr::createAdd(E, R, Ctx)
                    : MCBinaryExpr::createSub(E, R, Ctx);
    }
    return E;
  }
};
} // namespace

bool llvm::PI32V2::parseLine(StringRef Line, MCContext &Ctx, std::string &Key,
                             SmallVectorImpl<PValue> &Vals, std::string &Err,
                             int ForceSym, int *NumWords, MCSymbol **Dot) {
  int WordNo = 0;
  Line = Line.trim();
  // A trailing mode list "(rnd, ssat)" (maybe before the pair mark '#') is one value.
  int64_t Mode = -1;
  StringRef Tail;
  {
    StringRef L = Line;
    StringRef Hash;
    if (L.ends_with("#")) {
      Hash = "#";
      L = L.drop_back().rtrim();
    }
    if (L.ends_with(")")) {
      size_t Open = L.rfind('(');
      StringRef In = L.slice(Open + 1, L.size() - 1);
      SmallVector<StringRef, 8> Parts;
      In.split(Parts, ',');
      int64_t M = 0;
      bool All = !In.empty();
      for (StringRef P : Parts) {
        int B = modeBit(P.trim());
        if (B < 0) {
          All = false;
          break;
        }
        M |= int64_t(1) << B;
      }
      if (All) {
        Mode = M;
        Line = L.take_front(Open);
        Tail = Hash;
      }
    }
  }
  Key.clear();
  const char *P = Line.begin(), *End = Line.end();
  auto Num = [&](const char *&Q, int64_t &V) -> bool {
    const char *S = Q;
    bool Neg = false;
    if (*S == '-') {
      Neg = true;
      ++S;
    }
    if (S >= End || !isdigit(*S))
      return false;
    uint64_t X = 0;
    if (S + 1 < End && S[0] == '0' && (S[1] == 'x' || S[1] == 'X') && S + 2 < End &&
        isxdigit(S[2])) {
      S += 2;
      while (S < End && isxdigit(*S))
        X = X * 16 + (isdigit(*S) ? *S - '0' : (tolower(*S) - 'a' + 10)), ++S;
    } else {
      while (S < End && isdigit(*S))
        X = X * 10 + (*S - '0'), ++S;
      if (S < End && isWordChar(*S))
        return false;
    }
    V = Neg ? -int64_t(X) : int64_t(X);
    Q = S;
    return true;
  };
  auto RegNum = [&](const char *&Q, unsigned &R) -> bool {
    const char *S = Q;
    if (S >= End || !isdigit(*S))
      return false;
    R = 0;
    while (S < End && isdigit(*S))
      R = R * 10 + (*S - '0'), ++S;
    Q = S;
    return true;
  };
  while (P < End) {
    char C = *P;
    if (isspace(C)) {
      ++P;
      continue;
    }
    bool AtWordStart = P == Line.begin() || !isWordChar(P[-1]);
    if (C == '(') {                         // a symbol expression?
      ExprParser X{P, End, Ctx};
      const MCExpr *E = X.term();
      if (E && X.HasSym) {
        Vals.push_back({0, E});
        Key += '\x01';
        P = X.P;
        continue;
      }
    }
    if (C == '{') {                         // a register list, if it closes on this line
      const char *Q = P + 1;
      while (Q < End && (islower(*Q) || isdigit(*Q) || *Q == ',' || *Q == ' ' || *Q == '-'))
        ++Q;
      if (Q < End && *Q == '}') {
        int64_t Mask = 0;
        SmallVector<StringRef, 16> Parts;
        StringRef(P + 1, Q - P - 1).split(Parts, ',');
        for (StringRef X : Parts) {
          X = X.trim();
          if (X.empty())
            continue;
          auto [A, B] = X.split('-');
          if (!B.empty()) {
            int Hi = listBit(A.trim()), Lo = listBit(B.trim());
            if (Hi < 0 || Lo < 0 || Hi > 15 || Lo > 15 || Lo > Hi) {
              Err = ("bad register range in list: " + X).str();
              return false;
            }
            for (int R = Lo; R <= Hi; ++R)
              Mask |= int64_t(1) << R;
          } else {
            int Bt = listBit(X);
            if (Bt < 0) {
              Err = ("not a register for a list: " + X).str();
              return false;
            }
            Mask |= int64_t(1) << Bt;
          }
        }
        Vals.push_back({Mask, nullptr});
        Key += "{L}";
        P = Q + 1;
        continue;
      }
    }
    if (AtWordStart && C == 'r' && P + 1 < End && isdigit(P[1])) {
      const char *Q = P + 1;
      unsigned R;
      RegNum(Q, R);
      if (Q + 2 < End && Q[0] == '_' && Q[1] == 'r' && isdigit(Q[2])) {   // r(n+1)_r(n)
        const char *S = Q + 2;
        unsigned Lo;
        RegNum(S, Lo);
        if (S == End || !isWordChar(*S)) {
          if (R == Lo + 1) {
            Vals.push_back({int64_t(Lo), nullptr});
            Key += "rP";
          } else {
            Vals.push_back({int64_t(R), nullptr});
            Vals.push_back({int64_t(Lo), nullptr});
            Key += "rN_rN";
          }
          P = S;
          continue;
        }
      }
      if (Q + 1 < End && Q[0] == '.' && (Q[1] == 'l' || Q[1] == 'h') &&
          (Q + 2 == End || !isWordChar(Q[2]))) {
        Vals.push_back({int64_t(R * 2 + (Q[1] == 'h')), nullptr});
        Key += "rN.X";
        P = Q + 2;
        continue;
      }
      if (Q + 2 < End + 0 && Q[0] == '.' && Q[1] == 'b' && Q[2] >= '0' && Q[2] <= '3' &&
          (Q + 3 == End || !isWordChar(Q[3]))) {
        Vals.push_back({int64_t(R * 4 + (Q[2] - '0')), nullptr});
        Key += "rN.bX";
        P = Q + 3;
        continue;
      }
      if (Q == End || !isWordChar(*Q)) {
        Vals.push_back({int64_t(R), nullptr});
        Key += "rN";
        P = Q;
        continue;
      }
    }
    if (AtWordStart && C == 's' && P + 2 < End && P[1] == 'r' && isdigit(P[2])) {
      const char *Q = P + 2;
      unsigned R;
      RegNum(Q, R);
      if (Q == End || !isWordChar(*Q)) {
        Vals.push_back({int64_t(R), nullptr});
        Key += "srN";
        P = Q;
        continue;
      }
    }
    if (isdigit(C) && (StringRef(Key).ends_with("goto") || StringRef(Key).ends_with("call"))) {
      const char *Q = P;                    // "goto 1f" / "goto 1b": a numbered local label
      unsigned N = 0;
      while (Q < End && isdigit(*Q))
        N = N * 10 + (*Q - '0'), ++Q;
      if (Q < End && (*Q == 'f' || *Q == 'b') && (Q + 1 == End || !isWordChar(Q[1]))) {
        MCSymbol *Sym = Ctx.getDirectionalLocalSymbol(N, *Q == 'b');
        Vals.push_back({0, MCSymbolRefExpr::create(Sym, Ctx)});
        Key += '\x01';
        P = Q + 1;
        continue;
      }
    }
    if (isdigit(C) || (C == '-' && P + 1 < End && isdigit(P[1]))) {
      const char *Q = P;
      int64_t V;
      if (Num(Q, V)) {
        Vals.push_back({V, nullptr});
        Key += '\x01';
        P = Q;
        continue;
      }
    }
    if (isalpha(C) || C == '_' || C == '.' || C == '$') {   // a word: of the syntax, or a symbol
      const char *Q = P;
      while (Q < End && (isWordChar(*Q) || *Q == '.' || *Q == '$'))
        ++Q;
      StringRef W(P, Q - P);
      if (W == "." && Dot) {                // this instruction's address
        if (!*Dot)
          *Dot = Ctx.createTempSymbol();
        Vals.push_back({0, MCSymbolRefExpr::create(*Dot, Ctx)});
        Key += '\x01';
        P = Q;
        continue;
      }
      // A word of the syntax, unless it names a branch target ("goto b") or the
      // caller asks for this one as a symbol (a label that shares a word's name).
      bool AfterBranch = StringRef(Key).ends_with("goto") || StringRef(Key).ends_with("call");
      bool Shape = isShapeWord(W) && !AfterBranch;
      if (Shape && WordNo++ == ForceSym)
        Shape = false;
      if (Shape) {
        Key += W.str();
        P = Q;
        continue;
      }
      const MCExpr *E = MCSymbolRefExpr::create(Ctx.getOrCreateSymbol(W), Ctx);
      const char *S = Q;                    // sym + N / sym - N
      while (S < End && *S == ' ')
        ++S;
      if (S < End && (*S == '+' || *S == '-')) {
        const char *T = S + 1;
        while (T < End && *T == ' ')
          ++T;
        int64_t V;
        if (Num(T, V)) {
          E = MCBinaryExpr::createAdd(E, MCConstantExpr::create(*S == '-' ? -V : V, Ctx), Ctx);
          Q = T;
        }
      }
      Vals.push_back({0, E});
      Key += '\x01';
      P = Q;
      continue;
    }
    Key += C;
    ++P;
  }
  if (NumWords)
    *NumWords = WordNo;
  if (Mode >= 0) {
    Vals.push_back({Mode, nullptr});
    Key += "(M)";
    Key += Tail.str();
  }
  return true;
}

ArrayRef<PIEntry> llvm::PI32V2::entriesFor(StringRef Key) {
  auto Less = [](const PIEntry &E, StringRef K) {
    return StringRef(E.Key).compare(K) < 0;
  };
  const PIEntry *B = std::lower_bound(std::begin(PIEntries), std::end(PIEntries), Key, Less);
  const PIEntry *E = B;
  while (E != std::end(PIEntries) && StringRef(E->Key) == Key)
    ++E;
  return ArrayRef<PIEntry>(B, E);
}

static const MCPhysReg GPRs[] = {PI32V2::R0,  PI32V2::R1,  PI32V2::R2,  PI32V2::R3,
                                 PI32V2::R4,  PI32V2::R5,  PI32V2::R6,  PI32V2::R7,
                                 PI32V2::R8,  PI32V2::R9,  PI32V2::R10, PI32V2::R11,
                                 PI32V2::R12, PI32V2::R13, PI32V2::R14, PI32V2::R15};
static const MCPhysReg Pairs[] = {PI32V2::R1_R0,   PI32V2::R3_R2,   PI32V2::R5_R4,
                                  PI32V2::R7_R6,   PI32V2::R9_R8,   PI32V2::R11_R10,
                                  PI32V2::R13_R12, PI32V2::R15_R14};

static int gprNum(MCRegister R) {
  for (unsigned I = 0; I != 16; ++I)
    if (GPRs[I] == R)
      return I;
  return -1;
}
static int pairNum(MCRegister R) {
  for (unsigned I = 0; I != 8; ++I)
    if (Pairs[I] == R)
      return 2 * I;
  return -1;
}

bool llvm::PI32V2::buildInst(const PIEntry &E, ArrayRef<PValue> Vals, MCInst &Inst) {
  if (Vals.size() != E.N)
    return false;
  Inst.clear();
  Inst.setOpcode(E.Opcode);
  uint64_t F;
  for (unsigned J = 0; J != E.N; ++J) {
    const PIAct &A = PIActs[E.First + J];
    const PValue &V = Vals[J];
    if (V.Expr && !(A.K == 5 && A.Fix >= 0))
      return false;                         // a symbol only where a fixup can take it
    int64_t X = V.Val;
    switch (A.K) {
    case 0:
      if (X != A.Const)
        return false;
      break;
    case 6:
      if (Vals[A.Ref].Expr || X != Vals[A.Ref].Val)
        return false;
      break;
    case 1:
      if (X < 0 || X > 15 || (A.Inv && !A.Inv(X, F)))
        return false;
      Inst.addOperand(MCOperand::createReg(GPRs[X]));
      break;
    case 2:
      if (X < 0 || X > 14 || (X & 1) || (A.Inv && !A.Inv(X, F)))
        return false;
      Inst.addOperand(MCOperand::createReg(Pairs[X / 2]));
      break;
    case 3:
      if (X < 0 || X > 31 || (A.Inv && !A.Inv(X, F)))
        return false;
      Inst.addOperand(MCOperand::createReg(GPRs[X >> 1]));
      Inst.addOperand(MCOperand::createImm(X & 1));
      break;
    case 4:
      if (X < 0 || X > 63 || (A.Inv && !A.Inv(X, F)))
        return false;
      Inst.addOperand(MCOperand::createReg(GPRs[X >> 2]));
      Inst.addOperand(MCOperand::createImm(X & 3));
      break;
    case 5:
      if (V.Expr) {
        Inst.addOperand(MCOperand::createExpr(V.Expr));
        break;
      }
      if (!A.Inv(X, F))
        return false;
      Inst.addOperand(MCOperand::createImm(X));
      break;
    }
  }
  return true;
}

const PIEntry *llvm::PI32V2::entryOf(unsigned Opcode) {
  static const DenseMap<unsigned, const PIEntry *> Map = [] {
    DenseMap<unsigned, const PIEntry *> M;
    for (const PIEntry &E : PIEntries)
      M[E.Opcode] = &E;
    return M;
  }();
  auto It = Map.find(Opcode);
  return It == Map.end() ? nullptr : It->second;
}

void llvm::PI32V2::valuesOf(const PIEntry &E, const MCInst &Inst,
                            SmallVectorImpl<PValue> &Vals) {
  Vals.clear();
  unsigned Op = 0;
  for (unsigned J = 0; J != E.N; ++J) {
    const PIAct &A = PIActs[E.First + J];
    PValue V;
    switch (A.K) {
    case 0:
      V.Val = A.Const;
      break;
    case 6:
      V = Vals[A.Ref];
      break;
    case 1:
      V.Val = gprNum(Inst.getOperand(Op++).getReg());
      break;
    case 2:
      V.Val = pairNum(Inst.getOperand(Op++).getReg());
      break;
    case 3:
      V.Val = gprNum(Inst.getOperand(Op).getReg()) * 2 + Inst.getOperand(Op + 1).getImm();
      Op += 2;
      break;
    case 4:
      V.Val = gprNum(Inst.getOperand(Op).getReg()) * 4 + Inst.getOperand(Op + 1).getImm();
      Op += 2;
      break;
    case 5: {
      const MCOperand &MO = Inst.getOperand(Op++);
      if (MO.isExpr())
        V.Expr = MO.getExpr();
      else
        V.Val = MO.getImm();
      break;
    }
    }
    Vals.push_back(V);
  }
}

unsigned llvm::PI32V2::entryLen(const PIEntry &E) { return E.Len; }
bool llvm::PI32V2::entryIsITHead(const PIEntry &E) { return E.ITHead; }

int llvm::PI32V2::symbolFixup(const PIEntry &E, ArrayRef<PValue> Vals) {
  for (unsigned J = 0; J != E.N && J < Vals.size(); ++J)
    if (Vals[J].Expr)
      return PIActs[E.First + J].Fix;
  return -1;
}

bool llvm::PI32V2::fixupHasReloc(unsigned K) {
  const PIFixup &F = PIFixups[K];
  return (F.PCRel && F.Len == 4 && F.NBits == 22) || (!F.PCRel && F.Len == 6 && F.NBits == 32);
}

bool llvm::PI32V2::matchLine(StringRef Line, MCContext &Ctx, MCInst &Inst, std::string &Err,
                             MCSymbol **Dot,
                             function_ref<void(SmallVectorImpl<PValue> &)> Fix) {
  std::string Key;
  SmallVector<PValue, 8> Vals;
  int Words = 0;
  if (!parseLine(Line, Ctx, Key, Vals, Err, -1, &Words, Dot))
    return false;
  // No such shape: maybe a symbol is named like a word of the syntax.
  for (int W = Words - 1; W >= 0 && entriesFor(Key).empty(); --W) {
    std::string K2, E2;
    SmallVector<PValue, 8> V2;
    if (parseLine(Line, Ctx, K2, V2, E2, W) && !entriesFor(K2).empty()) {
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
    if (parseLine(Alt, Ctx, K2, V2, E2))
      Tries.push_back({K2, V2});
  }
  Tries.push_back({Key, Vals});
  if (Fix)
    for (Try &T : Tries)
      Fix(T.Vals);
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
    Err = entriesFor(Key).empty() ? "no instruction reads like this"
                                  : "a value does not fit this instruction";
    return false;
  }
  Inst = BestInst;
  return true;
}
