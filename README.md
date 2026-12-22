<p align="center"><img src="docs/banner.svg" alt="Tugboat compiler" width="640"></p>

# pi32v2-llc

An LLVM back end (`llc`, `llvm-mc`, `llvm-objdump`) for JieLi's pi32v2 CPU (AC791N, M-VAVE FM-1), with the
ISA tables and checks it is built from. Split out of [Tugboat](https://github.com/tugboat-synth/tugboat-fm1).

Tugboat builds with [jvitkauskas/pi32v2-llvm](https://github.com/jvitkauskas/pi32v2-llvm), which is further along
(hardware-tested, Rust). This one is an independent cross-check of the instruction tables, the assembler and the ABI.
The firmware checks (`llvm/check_fw.py`, `abi_probe.py`) run from a Tugboat checkout: they use its sources and
`build/gen`. Docs: `docs/pi32v2-abi.md`, `docs/pi32v2-isa.md`, `docs/pi32v2-encodings.md`.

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
python3 sweep.py build/pi32v2/first.tsv     # about 6 s, needs Docker
```

47,738 words are 2-byte instructions, 5,064 start a 4-byte one, 99 a 6-byte one, 12,635 are not decoded (with a
zero tail). The syntax is C-like: `r0 = [r1+0x4]`, `h[r0++=0x2] = r3`, `rep 0x2 r0 {`. The `0xd…` range repeats
the `0x1…` ALU forms with a trailing `#`: probably a paired (dual-issue) slot, to be confirmed.

## Longer instructions and fields

```
python3 sweep_long.py build/pi32v2/first.tsv build/pi32v2/long.tsv   # about 12 s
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
python3 infer.py build/pi32v2/first_all.tsv build/pi32v2/long_all.tsv build/pi32v2/full build/pi32v2/isa.json
python3 sweep_more.py build/pi32v2/uncovered.txt build/pi32v2/full     # if infer.py left prefixes out; then infer.py again
python3 encodings.py build/pi32v2/isa.json isa.tsv docs/pi32v2-encodings.md
python3 model.py isa.tsv --check build/pi32v2 --random 200000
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
llvm/setup.sh            # ~10 min the first time (more for llc); builds llvm-mc, llvm-objdump, llc
python3 llvm/check_llvm.py --all --random 1000000
```

- `setup.sh` generates the instruction definitions, adds `pi32v2` to LLVM's triple list
  (`patch_triple.py`), links `llvm/PI32V2` into the checkout as `lib/Target/PI32V2` and builds.
- `gen_td.py` turns `isa.tsv` into TableGen (`PI32V2InstrInfo.td`, one instruction per family) and C++
  (`PI32V2GenOperands.inc`: decoders for immediates, tables and modified immediates;
  `PI32V2GenLength.inc`: the length of every first halfword). Encodings that overlap go into decoder
  layers tried in order, so the most specific family wins, as in JieLi's disassembler.
- Hand-written: registers (`r0`..`r15`, pairs `r1_r0`..), the printer (lists, modes, lanes), the
  disassembler driver, the assembler, registration, and the code generator (below).
- `check_llvm.py` puts words in a small ELF file under one label each, decodes it with our
  `llvm-objdump --triple=pi32v2` and compares with `model.py`. `--encode` checks the encoder: every
  instruction decoded, encoded again, and decoded to the same text.

The assembler (`llvm-mc -triple=pi32v2 -filetype=obj`):
- pi32v2 assembly reads like C, so TableGen's matcher is not used. A line is cut into a shape and values,
  as `parse()` in `infer.py` does; of the instructions with that shape (`PI32V2GenAsmTable.inc`) the
  shortest whose fields hold the values is taken, as JieLi's assembler does. `r1 += 4` is also read as
  `r1 = r1 + 4`, which wins at equal length.
- Names that are not words of the syntax are symbols, also in parentheses: `r0 = (.L_MergedGlobals + 468)`.
  A branch to a label starts short and grows until it reaches (relaxation). One to another section, or
  `rN = symbol`, gets a relocation; JieLi's tools use three (numbers from their objects):
  2 `LONG_JUMP_23M2` (4-byte `call` / `goto`), 5 `MOV_ABS32` (6-byte `rN = imm32`), 8 `ABS32` (data).
  A pc-relative value counts from the end of the instruction.
- `if (cond) {` opens a block of 1 to 4 instructions, `} else {` 0 to 3 more ("it block"; they do not
  nest). The counts are bits 28-31 of the head: (then - 1) << 2 | else.
- `rep N {` / `rep rN {` ... `}` is a hardware loop; the head holds the body's size in bytes.
- `goto 1f` / `goto 1b` (numbered labels) and `goto .` (this instruction) work as in GNU as.
- Of instructions of the same length and shape, JieLi's assembler prefers some over others; `prefer.py`
  measured which (`prefer.tsv`), and ours follows it. Immediates are 32-bit: `0xFFFFFFFF` is `-1`.
- Comments start with `;`, as in JieLi's compiler output; one statement per line.
- JieLi's assembler takes optional instructions as `-mfprev2 -mcordic -minstrev2`, not `-mattr`.

Checks: `asm_check.py` (our Python encoder against JieLi's assembler on decoded texts),
`llvm/asm_lines.py FILE` (our llvm-mc against JieLi's assembler line by line), `llvm/cmp_obj.py`
(two objects: sections, their flags and alignment byte for byte, relocations by the place they point to) and
`llvm/check_fw.py` (the whole firmware: JieLi's compiler output and the `.S` files through both assemblers,
both sets linked with JieLi's linker, the loaded sections compared).

Results:
- LLVM's disassembler agrees with the model, and so with JieLi's, on every first halfword, on every second
  halfword of all 5,243 long first halfwords (344,670,784 words with the first halfwords and a million random 6-byte words): no difference.
- Tugboat's own `felucca.elf`: every one of the 118,796 instructions JieLi's objdump decodes prints the same
  with ours. The rest are jump tables and string pools that JieLi's objdump labels as data.
- The encoder: 1,060,000 instructions (every 2-byte one and a million long ones) encode back to themselves.
- The Python encoder against JieLi's assembler: of 92,054 decoded texts JieLi accepts 44,312, and all
  44,312 encode the same.
- The firmware (`check_fw.py`): all 5 objects the same as JieLi's (642 sections, 10,219 relocations), and the
  linked `text`, `data`, `ram_text` and `c1_text` (560,428 bytes) the same byte for byte.

## Code generator (`llc -mtriple=pi32v2`)

Tugboat's LLVM build uses the [pi32v2 LLVM](https://github.com/jvitkauskas/pi32v2-llvm) (`TOOLCHAIN=llvm`,
`docs/building.md`), which is further along: it runs Felucca on the FM-1 and builds Rust. This one stays as an
independent cross-check of the ISA tables, the assembler and the ABI. Its output passes pi32v2-isa's differential
test against JieLi's compiler (`tools/llvm/ctest.py`: 4595 / 4595 calls at -O0, -O1, -O2, -Os) and the IR test that
was run on the FM-1 (`cgtest.py`: 255 / 255), in that repository's simulator.

The calling convention and frames are JieLi's, worked out from small C files: `docs/pi32v2-abi.md`
(`abi_probe.py` compiles `cc/*.c` with their clang to assembly, IR and bitcode).

- Its instructions (`PI32V2CodeGen.td`) are templates of pi32v2 assembly (`$rd = $a + $b`). When one is
  emitted, its text goes through the assembler's matcher (`matchLine` in `PI32V2AsmTable`), so it gets
  the instruction JieLi's assembler would pick for that text. Instruction selection asks the same
  matcher whether an immediate fits.
- C comes in through JieLi's own front end: `clang -c -emit-llvm` writes LLVM 4 bitcode, which LLVM 23
  still reads. So `llc` compiles any C JieLi's clang does, before we have a clang of our own.
- Done: integer arithmetic, loads and stores, branches, selects, calls and tail calls, frames (big ones
  and `alloca` too), varargs, structs by value and as results, soft float and 64-bit values through the
  libgcc names, atomics as `__sync_*` calls, JieLi's `__builtin_pi32v2_*`, inline assembly.
- Not yet: 64-bit values in register pairs, `if` blocks instead of branches, post-increment addressing,
  hardware loops (`rep`), paired instructions, jump tables, the FPU and DSP instructions.

```
python3 llvm/cmp_cc.py      # each function's size, ours against JieLi's
```

On the probes: 92 functions, ours 12.7% larger than JieLi's, 28 the same byte for byte.

## What JieLi's compiler knows (its own help and diagnostics)

- CPUs: `generic` and `r1` .. `r5s` (29). Tugboat builds for `generic`.
- Optional instructions: `fprev1` (float FPU), `fprev2` (float and double), `cordic`, `instrev1`, `instrev2`,
  `full-rep` (longer `rep` blocks). Whether the AC79 in the FM-1 has the FPU is still to be tried on hardware.
- 44 builtins (`__builtin_pi32v2_*`): 64-bit multiply and multiply-add, `clz`, `cls`, `popcount`, `rev8`,
  `revs16`, bit insert and extract, `brevadd` (bit-reversed add, for FFTs), `rot64`, `zcmp`, cache and sync
  (`flush`, `iflush`, `csync`, `pfetch`), `cli` / `sti`, `lockset` / `lockclr`, `trigger`, `swi`, `syscall0..6`.
  `idle` cannot be compiled by their clang at all ("cannot compile this builtin function yet").

## Licence

Apache 2.0 with LLVM exceptions, the same as LLVM: [LICENSE](LICENSE).
