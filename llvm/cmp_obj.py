#!/usr/bin/env python3
"""pi32v2: are two ELF objects the same code? (ours from llvm-mc, theirs from JieLi)

Compares each section with contents by name: its bytes, then its relocations.
A relocation's target counts as the place it points to (the section and offset
of its symbol, plus the addend), so a section symbol + offset and a local label
are the same target.

    python3 toolchain/pi32v2/llvm/cmp_obj.py OURS.o THEIRS.o
"""
import struct, sys
from collections import defaultdict


class Elf:
    def __init__(self, path):
        d = self.d = open(path, "rb").read()
        shoff, = struct.unpack_from("<I", d, 32)
        shnum, shstrndx = struct.unpack_from("<HH", d, 48)
        self.sh = [struct.unpack_from("<IIIIIIIIII", d, shoff + i * 40) for i in range(shnum)]
        st = self.sh[shstrndx]
        self.names = [self.str(st, s[0]) for s in self.sh]
        self.syms = []
        for i, s in enumerate(self.sh):
            if s[1] == 2:                                      # SYMTAB
                strt = self.sh[s[6]]
                for k in range(s[5] // 16):
                    name, value, size, info, other, shndx = struct.unpack_from("<IIIBBH", d, s[4] + 16 * k)
                    self.syms.append((self.str(strt, name), value, info, shndx))

    def str(self, sec, off):
        d = self.d
        return d[sec[4] + off:d.index(b"\0", sec[4] + off)].decode()

    def sections(self):
        """name -> bytes, for sections with contents (PROGBITS) and NOBITS sizes."""
        out = {}
        for n, s in zip(self.names, self.sh):
            if s[1] == 1:
                out[n] = self.d[s[4]:s[4] + s[5]]
            elif s[1] == 8:
                out[n] = ("nobits", s[5])
        return out

    def attrs(self):
        """name -> (type, flags, alignment) of sections with contents."""
        return {n: (s[1], s[2], s[8]) for n, s in zip(self.names, self.sh) if s[1] in (1, 8)}

    def relocs(self):
        """section name -> sorted [(offset, type, target)]; target = (section, offset) or symbol name."""
        out = defaultdict(list)
        for s in self.sh:
            if s[1] not in (4, 9):
                continue
            tgt = self.names[s[7]]
            ent = 12 if s[1] == 4 else 8
            for k in range(s[5] // ent):
                off, info = struct.unpack_from("<II", self.d, s[4] + ent * k)
                add = struct.unpack_from("<i", self.d, s[4] + ent * k + 8)[0] if ent == 12 else 0
                name, value, sinfo, shndx = self.syms[info >> 8]
                bind = sinfo >> 4
                if bind == 0 and 0 < shndx < 0xff00:           # local: the place it names
                    t = (self.names[shndx], (value + add) & 0xffffffff)
                else:
                    t = (name, add)
                out[tgt].append((off, info & 0xff, t))
        return {k: sorted(v) for k, v in out.items()}


def main():
    ours, theirs = Elf(sys.argv[1]), Elf(sys.argv[2])
    a, b = ours.sections(), theirs.sections()
    bad = 0
    names = sorted(set(a) | set(b))
    same_bytes = 0
    for n in names:
        if n not in a or n not in b:
            print(f"   section {n}: only in {'ours' if n in a else 'theirs'}")
            bad += 1
            continue
        if a[n] != b[n]:
            bad += 1
            if isinstance(a[n], tuple) or isinstance(b[n], tuple):
                print(f"   section {n}: {a[n] if isinstance(a[n], tuple) else len(a[n])} vs "
                      f"{b[n] if isinstance(b[n], tuple) else len(b[n])}")
                continue
            k = next((i for i in range(min(len(a[n]), len(b[n]))) if a[n][i] != b[n][i]), None)
            print(f"   section {n}: {len(a[n])} vs {len(b[n])} bytes, first difference at "
                  f"{k if k is not None else 'the end'}: ours {a[n][k - k % 2:k - k % 2 + 8].hex() if k is not None else ''} "
                  f"theirs {b[n][k - k % 2:k - k % 2 + 8].hex() if k is not None else ''}")
        else:
            same_bytes += 1
    aa, ab = ours.attrs(), theirs.attrs()
    for n in sorted(set(aa) & set(ab)):
        if aa[n] != ab[n]:
            bad += 1
            print(f"   section {n}: type, flags, alignment {aa[n]} vs {ab[n]}")
    ra, rb = ours.relocs(), theirs.relocs()
    rel_same = rel_total = 0
    for n in sorted(set(ra) | set(rb)):
        x, y = ra.get(n, []), rb.get(n, [])
        rel_total += max(len(x), len(y))
        if x == y:
            rel_same += len(x)
            continue
        bad += 1
        sx, sy = set(x), set(y)
        rel_same += len(sx & sy)
        print(f"   relocations of {n}: {len(x)} vs {len(y)}; ours only {sorted(sx - sy)[:3]}, "
              f"theirs only {sorted(sy - sx)[:3]}")
    print(f"cmp_obj: {same_bytes} / {len(names)} sections identical, "
          f"{rel_same} / {rel_total} relocations identical")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
