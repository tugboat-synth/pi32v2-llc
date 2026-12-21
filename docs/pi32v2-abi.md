# pi32v2 calling convention and stack frames

What JieLi's clang 4.0.1 does (`-target pi32v2`, default CPU, no FPU), worked out from small C files:
`cc/*.c`, compiled by `abi_probe.py` at -O0 and -Os to assembly and
LLVM IR (`build/pi32v2/cc/`). Checked against Tugboat's own `felucca.s`. Our code generator must do the same, so
that its code links with JieLi's libraries and with code their compiler built.

## Types

Data layout `e-m:e-p:32:32-i1:32-i64:32:32-f64:32:32-n8:16:32-a:0:32`: little-endian, 32-bit pointers,
`long long` and `double` aligned to 4 (not 8). `char` is signed. `long double` is `double`. `wchar_t` is 32 bits.
`__BIGGEST_ALIGNMENT__` is 4. `va_list` is a `char *`.

## Registers

| Registers | Use |
|---|---|
| `r0`-`r3` | arguments and results; free to change (caller-saved) |
| `r4`-`r15` | kept across calls (callee-saved) |
| `r7` | frame pointer, only in functions with a variable-size frame (`alloca`, VLA) |
| `sp` | stack pointer (its own register, not one of `r0`-`r15`) |
| `rets` | return address, set by `call` |

Pairs for 64-bit values are `r1_r0`, `r3_r2`, ... (low word in the even register).

## Arguments

- Every argument is cut into 32-bit words, in order. The first four words go in `r0`-`r3`, the rest on the
  stack: the first stack word at `[sp]` on entry, then `[sp+4]`, ... There is no alignment to register pairs: in
  `f(int a, long long b)` b is `r1` (low) and `r2` (high); in `f(int, int, int, long long d)` d is split, low word
  in `r3`, high word at `[sp]`.
- `char` and `short` are extended by the caller (sign or zero, by type); the callee relies on it. Results the
  same way.
- `float` is one word, `double` two, as integers (soft float).
- A struct or union by value, of any size, is passed as a pointer to a copy the caller makes in its own frame
  (IR: `byval`, but the backend passes the address in a register or stack word; the callee does not copy).
- Results: 32 bits in `r0`; 64 bits in `r1_r0`. A struct or union of any size is returned through a pointer the
  caller passes as a hidden first argument in `r0` (`sret`); the other arguments follow from `r1`.
- Variadic calls are the same as normal ones. The variadic callee pushes `r1`-`r3` (`[--sp] = {r3-r1}`) so the
  unnamed register words sit right below the stack words, and `va_arg` walks up in 4-byte steps (8 for
  `long long` and `double`, no extra alignment).

## Frames

```
[--sp] = {rets, r11-r4}      ; save rets and the callee-saved registers used (always a range from r4 up)
sp += -N                     ; locals and outgoing stack arguments, N a multiple of 4
...
sp += N
{pc, r11-r4} = [sp++]        ; restore and return in one
```

- A leaf function does not save `rets`; it returns with `rts`. A leaf with locals still moves `sp`.
- Stack alignment is 4 bytes.
- The outgoing argument area is at the bottom of the frame (`[sp]` at the call).
- Big frames (seen at 80,008 bytes; 1,200 still fits `sp += imm`) go through a register: `r4 = -N`, `r5 = sp`,
  `r4 += r5`, `sp = r4`.
- Variable-size frames: `r7` is saved and set to `sp` on entry, `sp` moves for the allocation, and `sp = r7`
  before the epilogue.
- Tail calls: restore everything, then `goto f` (`{rets, r8-r4} = [sp++]` followed by `goto f` when registers were
  saved).
- `__builtin_return_address(0)` is `rets`. `__builtin_frame_address(0)` crashes JieLi's compiler.

## Library calls

The libgcc / compiler-rt names: `__divdi3`, `__udivdi3`, ... (64-bit division; 32-bit division, 64-bit multiply
and 64-bit shifts are instructions), `__addsf3`, `__adddf3`, `__mulsf3`, `__divdf3`, `__fixsfsi`, `__floatsisf`,
`__extendsfdf2`, `__ltsf2`, ... (soft float), `__sync_val_compare_and_swap_4`, `__sync_fetch_and_add_4`, ...
(atomics), `memcpy`, `memset` (struct copies, also with `-fno-builtin`).

## Paired instructions

An instruction printed with a trailing `#` is issued together with the next one, and the next one reads the
registers as they were before the pair: `r0 = r3 #` followed by `[sp+12] = r0` stores the old `r0`. JieLi's
compiler pairs instructions even at -O0. Our code generator can leave pairing out at first; it is a scheduling
improvement, not part of the convention.
