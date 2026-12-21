#!/usr/bin/env python3
"""pi32v2: does our encoder pick what JieLi's assembler picks?

Texts come from model.py decoding words (every 2-byte instruction, and random
long words). JieLi's assembler assembles each text; our encoder (model.py) gives
its encodings, shortest first. The first must equal JieLi's bytes.

    python3 toolchain/pi32v2/asm_check.py [N_RANDOM]
"""
import os, random, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(__file__))
from model import Model, normtext
from sweep import assemble


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 50000
    m = Model(os.path.join(os.path.dirname(__file__), "isa.tsv"))
    texts = {}
    for a in range(0x10000):
        k, t = m.decode(a)
        if k == 2:
            texts.setdefault(normtext(t), t)
    rnd = random.Random(0xa55)
    longs = [a for a in range(0x10000) if m.length(a) in (4, 6)]
    while len(texts) < 47000 + n:
        w = rnd.choice(longs) | rnd.getrandbits(32) << 16
        k, t = m.decode(w)
        if k:
            texts.setdefault(normtext(t), t)
    texts = [t for t in texts.values() if not t.rstrip().endswith("{") and t.strip() != "}"]   # blocks: separately
    res = assemble(texts)
    rejected = sum(1 for r in res if r is None)
    bad, missing, why = [], 0, Counter()
    for t, r in zip(texts, res):
        if r is None:
            continue
        w = int.from_bytes(r, "little")
        enc = m.encode(t)
        if not enc or (len(r), w) != enc[0]:
            bad.append((t, r.hex(), [(k, f"{x:0{2 * k}x}") for k, x in enc[:3]]))
            if (len(r), w) not in enc:
                missing += 1
            why[t.split(" ")[0] if not t.startswith("r") else parse_shape(t)] += 1
    print(f"asm_check: {len(texts)} texts, JieLi rejects {rejected}; "
          f"{len(texts) - rejected - len(bad)} encode as JieLi does, {len(bad)} differ "
          f"({missing} of them: JieLi's bytes are not among ours)")
    for t, r, e in bad[:25]:
        print(f"   {t!r}: JieLi {r}  ours {e}")
    for k, v in why.most_common(15):
        print(f"   {v:6d}  {k}")
    rej = [t for t, r in zip(texts, res) if r is None]
    from infer import parse
    print("rejected shapes:", Counter(parse(t)[0] for t in rej).most_common(15))


def parse_shape(t):
    from infer import parse
    return parse(t)[0]


if __name__ == "__main__":
    main()
