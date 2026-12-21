# pi32v2 for modern LLVM

Goal: a pi32v2 backend for current LLVM, so Tugboat can use current Rust (and C) with LTO and size tuning,
instead of JieLi's closed clang 4.0.1.

Method: black-box. JieLi's own tools are the oracle. We feed them bytes or assembly and record what they print;
nothing is copied out of their binaries. Our own definitions are written from those observations.

## Steps

1. **ISA table** (`sweep.py`): every 16-bit first halfword through JieLi's disassembler; longer instructions
   swept again over their following halfwords. Then the fields of each family (registers, immediates) worked out
   by flipping bits (`infer.py`, done: `isa.tsv`).
2. **Assembler / disassembler** in modern LLVM (TableGen; disassembler done). Pass: our disassembler agrees with theirs on every word,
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
```

- `sweep_long.py`: every 4- and 6-byte prefix (and every undecoded word) with its next halfword set to 0, each
  single bit and 0xffff. Long forms: compare-and-branch (`if (r0 >= imm) goto`, `ifs` signed), conditional blocks
  (`if (...) {`), read-modify-write on memory (`[r0+off] += imm`), saturating halfword DSP (`+|+ (ssat)`), 32-bit
  immediates and `[npc + off]` loads (6 bytes).
- Coverage: all 80,077 instructions in Tugboat's own `felucca.dis` start with a known first halfword of the right
  length. The undecoded space (`0xc0..0xd3` and parts of `0xe*`, `0xf*`) never appears in it.
## Coverage: do we have every instruction?

Four independent checks, all scripted:

1. **The whole first-halfword space** (`sweep.py`), with the default CPU and with every feature
   (`PI32V2_MATTR=+fprev2,+cordic,+instrev2,+full-rep`).
2. **Every second halfword** of every 4- and 6-byte instruction (`sweep_full.py`): one prefix of each group that
   behaves alike is swept over all 65,536 tails; every other member is checked against it on random tails and
   swept in full if it differs. A bit-walk alone is not enough: sub-opcodes in the second halfword need several
   bits set at once (indexed and pre-increment addressing, FP conversions, special registers).
3. **The space nothing decodes** (`probe_unknown.py`): 12,571 first halfwords x 256 random tails, 3.2 million
   cases: none decodes. `0xc0..0xd3` and the gaps in `0xe*` / `0xf*` are unused. With every feature on, 64
   prefixes (`e4a0..e4bf`, `f4a0..f4bf`: halfword add / subtract of an immediate with saturation) decode only
   when the tail is not zero; the long sweep finds them and `infer.py` counts them as long.
4. **What JieLi's compiler produces** (`check.py`): Tugboat's whole firmware, a C corpus (every integer width,
   float, double, switch, varargs, structs, loops) and every pi32v2 builtin, at -O0 / -Os / -O2 / -O3, with and
   without features. Every instruction must be in the catalog, or the script fails and lists what is missing.

`catalog.py` merges the sweeps into `docs/pi32v2-isa.md`, the instruction set for people.

## Encodings: every bit of every instruction

```
export PI32V2_MATTR=+fprev2,+cordic,+instrev2,+full-rep      # the full sweeps use every feature
python3 toolchain/pi32v2/infer.py build/pi32v2/first_all.tsv build/pi32v2/long_all.tsv build/pi32v2/full build/pi32v2/isa.json
python3 toolchain/pi32v2/sweep_more.py build/pi32v2/uncovered.txt build/pi32v2/full     # if infer.py left prefixes out; then infer.py again
python3 toolchain/pi32v2/encodings.py build/pi32v2/isa.json toolchain/pi32v2/isa.tsv docs/pi32v2-encodings.md
python3 toolchain/pi32v2/model.py toolchain/pi32v2/isa.tsv --check build/pi32v2 --random 200000
```

- `infer.py` groups words into families (same text shape, connected by single-bit flips) and fits every
  operand to the bits that change it: plain fields (unsigned, signed, scaled, split over two halfwords),
  shift counts where 0 means 32 or 64, one-hot masks, register lists as bit sets, mode lists (`(ssat,x2)`)
  as bit sets, and **modified immediates**: 12 bits as in Thumb-2 (a byte; the byte repeated in two or four
  places; or `1bcdefgh` rotated right), with an inverted form for `&`. JieLi prints them in upper case
  except in compares. What fits none of these is a small table (mode lists, a few push / pop and stack forms,
  memory shifts): 74 in all.
  It works in three stages: every second halfword of each swept prefix; then every member prefix and each
  third-halfword bit at a few tails, decoded fresh (a member must act like its representative there); then,
  for immediates split over both halfwords, every combination of their bits.
- `sweep_more.py` gives prefixes that act differently from their group's representative one of their own,
  grouped by behaviour on 64 random tails, and sweeps it in full.
- `encodings.py` writes the result: `isa.tsv` (committed, 1,136 families, the input for TableGen) and
  `docs/pi32v2-encodings.md` (each family's bit pattern and fields, for people).
- `model.py` is a disassembler built from `isa.tsv` alone. It must print exactly what JieLi's does:
  - all 28,947,706 swept words agree (every first halfword, every second halfword of every swept prefix, the
    stage-B / C words, including the "not an instruction" answers);
  - 300,000 fresh random words agree.
- One thing is not encoding: JieLi prints `rep N rX {` with or without the `{` depending on what follows in
  the listing. The model leaves the `{` out.

## LLVM: the pi32v2 target (`llvm/`)

```
git clone --depth 1 --branch llvmorg-23.1.8 https://github.com/llvm/llvm-project ~/src/llvm-project
toolchain/pi32v2/llvm/setup.sh            # ~10 min the first time; builds llvm-mc and llvm-objdump
python3 toolchain/pi32v2/llvm/check_llvm.py --all --random 1000000
```

- `setup.sh` generates the instruction definitions, adds `pi32v2` to LLVM's triple list
  (`patch_triple.py`), links `llvm/PI32V2` into the checkout as `lib/Target/PI32V2` and builds.
- `gen_td.py` turns `isa.tsv` into TableGen (`PI32V2InstrInfo.td`, one instruction per family) and C++
  (`PI32V2GenOperands.inc`: decoders for immediates, tables and modified immediates;
  `PI32V2GenLength.inc`: the length of every first halfword). Encodings that overlap go into decoder
  layers tried in order, so the most specific family wins, as in JieLi's disassembler.
- Hand-written: registers (`r0`..`r15`, pairs `r1_r0`..), the printer (lists, modes, lanes), the
  disassembler driver, registration. No code generator yet.
- `check_llvm.py` puts words in a small ELF file under one label each, decodes it with our
  `llvm-objdump --triple=pi32v2` and compares with `model.py`.

Results:
- LLVM's disassembler agrees with the model, and so with JieLi's, on every first halfword, on every second
  halfword of all 5,243 long first halfwords (344,670,784 words with the first halfwords and a million random 6-byte words): no difference.
- Tugboat's own `felucca.elf`: every one of the 118,796 instructions JieLi's objdump decodes prints the same
  with ours. The rest are jump tables and string pools that JieLi's objdump labels as data.

Next: the assembler (parser and encoder) and the ELF object writer, checked by reassembling the
firmware byte for byte; then the code generator.

## What JieLi's compiler knows (its own help and diagnostics)

- CPUs: `generic` and `r1` .. `r5s` (29). Tugboat builds for `generic`.
- Optional instructions: `fprev1` (float FPU), `fprev2` (float and double), `cordic`, `instrev1`, `instrev2`,
  `full-rep` (longer `rep` blocks). Whether the AC79 in the FM-1 has the FPU is still to be tried on hardware.
- 44 builtins (`__builtin_pi32v2_*`): 64-bit multiply and multiply-add, `clz`, `cls`, `popcount`, `rev8`,
  `revs16`, bit insert and extract, `brevadd` (bit-reversed add, for FFTs), `rot64`, `zcmp`, cache and sync
  (`flush`, `iflush`, `csync`, `pfetch`), `cli` / `sti`, `lockset` / `lockclr`, `trigger`, `swi`, `syscall0..6`.
  `idle` cannot be compiled by their clang at all ("cannot compile this builtin function yet").
