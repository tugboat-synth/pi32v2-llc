#!/usr/bin/env python3
"""Teach an LLVM checkout the pi32v2 architecture (Triple::pi32v2), next to every
place Xtensa appears in the triple code, its data layout and runtime library. Idempotent.

    python3 toolchain/pi32v2/llvm/patch_triple.py ~/src/llvm-project
"""
import re, sys

root = sys.argv[1].rstrip("/") + "/llvm"
h = root + "/include/llvm/TargetParser/Triple.h"
c = root + "/lib/TargetParser/Triple.cpp"

s = open(h).read()
if "pi32v2" not in s:
    s = s.replace("    xtensa,         // Tensilica: Xtensa\n",
                  "    xtensa,         // Tensilica: Xtensa\n    pi32v2,         // JieLi pi32v2\n", 1)
    open(h, "w").write(s)

s = open(c).read()
if "pi32v2" not in s:
    s = s.replace('  case xtensa:\n    return "xtensa";\n',
                  '  case xtensa:\n    return "xtensa";\n  case pi32v2:\n    return "pi32v2";\n')
    s = s.replace('      .Case("xtensa", xtensa)\n', '      .Case("xtensa", xtensa)\n      .Case("pi32v2", pi32v2)\n')
    s = s.replace('          .Case("xtensa", Triple::xtensa)\n',
                  '          .Case("xtensa", Triple::xtensa)\n          .Case("pi32v2", Triple::pi32v2)\n')
    s = re.sub(r"^(\s*)case (llvm::)?Triple::xtensa:\n",
               lambda m: f"{m[0]}{m[1]}case {m[2] or ''}Triple::pi32v2:\n", s, flags=re.M)
    open(c, "w").write(s)
# The data layout, as JieLi's clang writes it in its IR: long long and double aligned to 4.
d = root + "/lib/TargetParser/TargetDataLayout.cpp"
s = open(d).read()
if "pi32v2" not in s:
    s = s.replace("  case Triple::xtensa:\n    return",
                  '  case Triple::pi32v2:\n    return "e-m:e-p:32:32-i1:32-i64:32:32-f64:32:32-n8:16:32-a:0:32";\n'
                  "  case Triple::xtensa:\n    return", 1)
    assert "pi32v2" in s, "TargetDataLayout.cpp: no xtensa case to put pi32v2 next to"
    open(d, "w").write(s)
# The runtime library: the default set (libgcc / compiler-rt names, __sync_*), as for Xtensa.
r = root + "/include/llvm/IR/RuntimeLibcalls.td"
s = open(r).read()
if "pi32v2" not in s:
    s = s.replace("TT.getArch() == Triple::xtensa ||",
                  "TT.getArch() == Triple::xtensa ||\n  TT.getArch() == Triple::pi32v2 ||", 1)
    assert "pi32v2" in s, "RuntimeLibcalls.td: no xtensa in the default set to put pi32v2 next to"
    open(r, "w").write(s)
print("patch_triple: Triple knows pi32v2")
