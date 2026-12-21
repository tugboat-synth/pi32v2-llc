#!/usr/bin/env python3
"""Teach an LLVM checkout the pi32v2 architecture (Triple::pi32v2), next to every
place Xtensa appears in the triple code. Idempotent.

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
print("patch_triple: Triple knows pi32v2")
