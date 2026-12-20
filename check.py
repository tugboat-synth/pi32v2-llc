#!/usr/bin/env python3
"""pi32v2: is every instruction JieLi's tools can produce in our catalog?

Three sources, each disassembled with every feature on and matched family by
family against build/pi32v2/catalog.tsv:

1. Tugboat's own firmware (build/felucca.dis).
2. Every pi32v2 compiler builtin, called once (argument counts found from the
   compiler's own error messages), and a corpus of ordinary C (integers of every
   width, float and double, switch, loops, varargs, structs), compiled at -O0,
   -Os, -O2 and -O3, with the default CPU and with every feature.
3. (Names only) the builtin list: BUILTINS below, as clang's own diagnostics
   accept them.

    python3 toolchain/pi32v2/check.py build/pi32v2/catalog.tsv

Exit status 1 if anything is missing; the missing families are listed.
"""
import os, re, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
from sweep import TC
from catalog import shape

FEATURES = "+fprev2,+cordic,+instrev2,+full-rep"
BUILTINS = """brevadd cli cls clz csync flush flushinv idle iflush illegal insert lockclr lockset nop pfetch popcount
popcountl popcountll qasl rev8 revs16 rot64 rotrc sextra shfms64 shfmu64 smul64 smuladd64 smulsub64 sti swi
syscall0 syscall1 syscall2 syscall3 syscall4 syscall5 syscall6 trigger uextra umul64 umuladd64 umulsub64
zcmp""".split()

CORPUS = r"""
#include <stdarg.h>
typedef signed char s8; typedef unsigned char u8; typedef short s16; typedef unsigned short u16;
typedef long long s64; typedef unsigned long long u64; typedef unsigned u32;
volatile int sink; volatile s64 sink64; volatile float sinkf; volatile double sinkd;
struct S { s8 a; s16 b; int c; s64 d; float e; double f; u8 g[3]; };
int i_ops(int a, int b) { return (a+b)*(a-b)/(b|1)%(a|3) ^ (a<<3) ^ (a>>b) ^ (int)((u32)a>>b) ^ ~a ^ -a ^ (a&b) ^ (a|b); }
u32 u_ops(u32 a, u32 b) { return a/(b|1) + a%(b|1) + (a<b) + (a>=b) + (a*b) + (a>>3); }
s64 l_ops(s64 a, s64 b) { return a*b + a/(b|1) + a%(b|3) + (a<<b) + (a>>b) + (a<b) + (a^b) + (-a); }
u64 ul_ops(u64 a, u64 b) { return a/(b|1) + a%(b|1) + (a>>b) + (a>b); }
int narrow(s8 a, u8 b, s16 c, u16 d) { return a + b + c + d + (s8)(a*b) + (u16)(c*d); }
float f_ops(float a, float b) { return a*b + a/b - a + (a<b) + (float)(int)a + (float)(u32)b + -a; }
double d_ops(double a, double b) { return a*b + a/b - a + (a<b) + (double)(s64)a + (double)(float)b + (a!=b) + -a; }
int f_cmp(float a, float b) { return (a<b) + 2*(a<=b) + 4*(a==b) + 8*(a!=b) + 16*(a>b) + 32*(a>=b) + 64*(a!=a); }
int d_cmp(double a, double b) { return (a<b) + 2*(a<=b) + 4*(a==b) + 8*(a!=b) + 16*(a>b) + 32*(a>=b); }
int sw(int x) { switch (x) { case 0: return 5; case 1: return 9; case 2: return 12; case 3: return 17;
                              case 4: return 3; case 5: return 21; case 7: return 1; default: return -1; } }
int loop(const s16 *p, int n) { int s = 0; for (int i = 0; i < n; i++) s += p[i] * p[n - i - 1]; return s; }
void copy(u8 *d, const u8 *s, int n) { while (n--) *d++ = *s++; }
int sum(int n, ...) { va_list ap; va_start(ap, n); int s = 0; while (n--) s += va_arg(ap, int); va_end(ap); return s; }
struct S pass(struct S s) { s.a++; s.d *= 3; s.f += 1.0; return s; }
int tail(int a) { return a ? tail(a - 1) + 1 : 0; }
int sat(int a) { return a > 32767 ? 32767 : a < -32768 ? -32768 : a; }
int bits(u32 a) { return __builtin_clz(a | 1) + __builtin_ctz(a | 1) + __builtin_popcount(a) + __builtin_bswap32(a); }
void vol(volatile u32 *r) { *r |= 0x40; *r &= ~0x80u; r[3] = r[1] + 4; }
"""


def docker(d, script):
    return subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64", "-v", f"{d}:/w",
                           "-v", f"{TC}:/opt/jieli:ro", "-w", "/w", "debian:bookworm-slim", "sh", "-c", script],
                          capture_output=True, text=True)


def builtin_calls(d):
    """One function per builtin, with the argument count clang asks for."""
    nargs = {b: 0 for b in BUILTINS}
    for _ in range(8):
        src = "\n".join(f"void t_{b}(int a,int b,int c,int d,int e,int f,int g){{ __builtin_pi32v2_{b}("
                        + ",".join("abcdefg"[i] if i else "1" for i in range(nargs[b]))[:] + "); }"
                        for b in BUILTINS)
        open(os.path.join(d, "bi.c"), "w").write(src)
        r = docker(d, "/opt/jieli/common/bin/clang -target pi32v2 -fsyntax-only bi.c")
        changed = False
        for m in re.finditer(r"t_(\w+)\(.*\n.*\n.*\n?.*?too (few|many) arguments to function call, expected (?:at least )?(\d+)", r.stderr):
            pass
        for line_no, msg in re.findall(r"bi\.c:(\d+):\d+: error: (.*)", r.stderr):
            b = BUILTINS[int(line_no) - 1]
            m = re.search(r"too (few|many) arguments to function call, expected (?:at least )?(\d+)", msg)
            if m and nargs[b] != int(m[2]):
                nargs[b] = int(m[2])
                changed = True
        if not changed:
            break
    # constants for arguments that must be constant (positions, lengths): 1, then the parameters
    src = "\n".join(f"int t_{b}(int a,int b,int c,int d,int e,int f,int g){{ return (int)__builtin_pi32v2_{b}("
                    + ",".join(["a", "b", "c", "d", "e", "f", "g"][:nargs[b]]) + "); }" for b in BUILTINS)
    open(os.path.join(d, "bi.c"), "w").write(src)
    r = docker(d, "/opt/jieli/common/bin/clang -target pi32v2 -fsyntax-only bi.c")
    bad = {BUILTINS[int(n) - 1] for n, _ in re.findall(r"bi\.c:(\d+):\d+: error: (.*)", r.stderr)}
    lines = []
    for b in BUILTINS:
        args = ["a", "b", "c", "d", "e", "f", "g"][:nargs[b]]
        if b in bad:                                     # constant arguments: small fixed values after the first
            args = ["a"] + [str(4 + i) for i in range(nargs[b] - 1)] if nargs[b] else []
            body = f"__builtin_pi32v2_{b}({','.join(args)});"
        else:
            body = f"sink = (int)__builtin_pi32v2_{b}({','.join(args)});"
        lines.append(f"void t_{b}(int a,int b,int c,int d,int e,int f,int g){{ {body} }}")
    return "volatile int sink;\n" + "\n".join(lines) + "\n", nargs


def main():
    cat = sys.argv[1]
    known = {}
    for line in open(cat):
        s, n, *_ = line.rstrip("\n").split("\t")
        known[s] = int(n)
    missing = {}

    def take(text, where):
        s = shape(text)
        if s not in known:
            missing.setdefault(s, (text, where))

    code = re.compile(r"^\s*[0-9a-f]+:\s{4}((?:[0-9a-f]{2} )+)\s*\t(.*)$")
    n_fw = 0
    if os.path.exists("build/felucca.dis"):
        for line in open("build/felucca.dis"):
            m = code.match(line)
            if m and not m[2].startswith("<") and m[2].strip() not in ("}", ""):
                n_fw += 1
                take(re.sub(r"\s*<[^<>]*:[^<>]*>\s*$", "", m[2]).strip(), "firmware")
    with tempfile.TemporaryDirectory() as d:
        bsrc, nargs = builtin_calls(d)
        open(os.path.join(d, "bi.c"), "w").write(bsrc)
        open(os.path.join(d, "corpus.c"), "w").write(CORPUS)
        steps, outs = [], []
        for src in ("bi.c", "corpus.c"):
            for opt in ("-O0", "-Os", "-O2", "-O3"):
                for feat in ("", FEATURES):
                    o = f"{src[:-2]}{opt}{'F' if feat else ''}"
                    ff = " ".join(f"-Xclang -target-feature -Xclang {x}" for x in feat.split(",")) if feat else ""
                    steps.append(f"/opt/jieli/common/bin/clang -target pi32v2 {opt} {ff} -c {src} -o {o}.o 2>{o}.err; "
                                 f"/opt/jieli/common/bin/objdump -d -print-imm-hex -mattr={FEATURES} {o}.o > {o}.txt")
                    outs.append(o)
        docker(d, " ; ".join(steps))
        n_cc = 0
        for o in outs:
            err = open(os.path.join(d, o + ".err")).read()
            if "error" in err:
                print(f"check: {o}: compile errors:\n{err[:800]}")
            for line in open(os.path.join(d, o + ".txt")):
                m = code.match(line)
                if m and not m[2].startswith("<") and m[2].strip() not in ("}", ""):
                    n_cc += 1
                    take(re.sub(r"\s*<[^<>]*:[^<>]*>\s*$", "", m[2]).strip(), o)
    print(f"check: firmware {n_fw} instructions, compiler corpus {n_cc} (44 builtins, "
          f"{sum(1 for v in nargs.values() if v)} with arguments), catalog {len(known)} families")
    if missing:
        print(f"check: {len(missing)} families missing from the catalog:")
        for s, (t, where) in sorted(missing.items()):
            print(f"   {s:50s}  e.g. {t}  ({where})")
        sys.exit(1)
    print("check: every instruction is in the catalog")


if __name__ == "__main__":
    main()
