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
