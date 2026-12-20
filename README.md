# pi32v2 for modern LLVM

Goal: a pi32v2 backend for current LLVM, so Tugboat can use current Rust (and C) with LTO and size tuning,
instead of JieLi's closed clang 4.0.1.

Method: black-box. JieLi's own tools are the oracle. We feed them bytes or assembly and record what they print;
nothing is copied out of their binaries. Our own definitions are written from those observations.

## Steps

1. **ISA table** (`sweep.py`): every 16-bit first halfword through JieLi's disassembler; longer instructions
   swept again over their following halfwords. Then the fields of each family (registers, immediates) worked out
   by flipping bits.
2. **Assembler / disassembler** in modern LLVM (TableGen). Pass: our disassembler agrees with theirs on every word,
   and our assembler rebuilds `build/felucca.bin` from their `-S` output byte for byte.
3. **Code generator**: the calling convention and frames (from small C files compiled by their clang), then
   instruction selection; later hardware loops (`rep`), post-increment addressing, the DSP instructions.
4. **Rust**: a target spec and rustc on our LLVM.

Every stage is checked against JieLi's: same C, both compilers, the host tests' golden renders must match.

## First sweep (16-bit first halfwords)

```
python3 toolchain/pi32v2/sweep.py build/pi32v2/first.tsv     # about 6 s, needs Docker
```

47,738 words are 2-byte instructions, 5,064 start a 4-byte one, 99 a 6-byte one, 12,635 are not decoded (with a
zero tail). The syntax is C-like: `r0 = [r1+0x4]`, `h[r0++=0x2] = r3`, `rep 0x2 r0 {`. The `0xd…` range repeats
the `0x1…` ALU forms with a trailing `#`: probably a paired (dual-issue) slot, to be confirmed.

## Longer instructions and fields

```
python3 toolchain/pi32v2/sweep_long.py build/pi32v2/first.tsv build/pi32v2/long.tsv   # about 12 s
python3 toolchain/pi32v2/infer16.py build/pi32v2/first.tsv build/pi32v2/isa16.tsv
```

- `sweep_long.py`: every 4- and 6-byte prefix (and every undecoded word) with its next halfword set to 0, each
  single bit and 0xffff. Long forms: compare-and-branch (`if (r0 >= imm) goto`, `ifs` signed), conditional blocks
  (`if (...) {`), read-modify-write on memory (`[r0+off] += imm`), saturating halfword DSP (`+|+ (ssat)`), 32-bit
  immediates and `[npc + off]` loads (6 bytes).
- Coverage: all 80,077 instructions in Tugboat's own `felucca.dis` start with a known first halfword of the right
  length. The undecoded space (`0xc0..0xd3` and parts of `0xe*`, `0xf*`) never appears in it.
- `infer16.py`: 430 families of 2-byte instructions; 422 come out as plain fields (opcode mask and match, each
  operand's bits with its encoding: unsigned, signed, scaled, 0 = 32 for shifts, one-hot masks for bit set /
  clear). Left to describe by hand: push / pop register ranges, `[sp+#]` (6 bits x 4, no 0), and `rN = #`
  (immediate split in two).

## Coverage: do we have every instruction?

Four independent checks, all scripted:

1. **The whole first-halfword space** (`sweep.py`), with the default CPU and with every feature
   (`PI32V2_MATTR=+fprev2,+cordic,+instrev2,+full-rep`).
2. **Every second halfword** of every 4- and 6-byte instruction (`sweep_full.py`): one prefix of each group that
   behaves alike is swept over all 65,536 tails; every other member is checked against it on random tails and
   swept in full if it differs. A bit-walk alone is not enough: sub-opcodes in the second halfword need several
   bits set at once (indexed and pre-increment addressing, FP conversions, special registers).
3. **The space nothing decodes** (`probe_unknown.py`): 12,571 first halfwords x 256 random tails, 3.2 million
   cases: none decodes. `0xc0..0xd3` and the gaps in `0xe*` / `0xf*` are unused.
4. **What JieLi's compiler produces** (`check.py`): Tugboat's whole firmware, a C corpus (every integer width,
   float, double, switch, varargs, structs, loops) and every pi32v2 builtin, at -O0 / -Os / -O2 / -O3, with and
   without features. Every instruction must be in the catalog, or the script fails and lists what is missing.

`catalog.py` merges the sweeps into `docs/pi32v2-isa.md`, the instruction set for people.

## What JieLi's compiler knows (its own help and diagnostics)

- CPUs: `generic` and `r1` .. `r5s` (29). Tugboat builds for `generic`.
- Optional instructions: `fprev1` (float FPU), `fprev2` (float and double), `cordic`, `instrev1`, `instrev2`,
  `full-rep` (longer `rep` blocks). Whether the AC79 in the FM-1 has the FPU is still to be tried on hardware.
- 44 builtins (`__builtin_pi32v2_*`): 64-bit multiply and multiply-add, `clz`, `cls`, `popcount`, `rev8`,
  `revs16`, bit insert and extract, `brevadd` (bit-reversed add, for FFTs), `rot64`, `zcmp`, cache and sync
  (`flush`, `iflush`, `csync`, `pfetch`), `cli` / `sti`, `lockset` / `lockclr`, `trigger`, `swi`, `syscall0..6`.
  `idle` cannot be compiled by their clang at all ("cannot compile this builtin function yet").
