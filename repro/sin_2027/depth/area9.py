"""Size recovery for the nine-level EPFL sine ROM. Uses the baseline reference reader."""
import argparse
from collections import defaultdict
from functools import lru_cache
from itertools import groupby
from pathlib import Path
import sys

# This script lives in a subdirectory of the baseline SSD project.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from generate import Emitter, ONE, ZERO, bits, read_truth_tables

INVERT_BYTES = bytes(reversed(range(256)))


def negate(signal):
    if signal == ZERO:
        return ONE
    if signal == ONE:
        return ZERO
    return signal[1:] if signal.startswith("!") else "!" + signal


def pin(signal):
    return signal.lstrip("!")


@lru_cache(None)
def variable_masks(n):
    width = 1 << n
    full = (1 << width) - 1
    return [full // ((1 << (1 << i)) + 1) for i in range(n)]


@lru_cache(None)
def projection(indices):
    return [sum(((row >> i) & 1) << k for i, k in enumerate(indices))
            for row in range(1 << len(indices))]


class CompactROM(Emitter):
    def __init__(self, stream):
        super().__init__(stream)
        self.direct = {}
        self.decoders = {}

    def product_sum(self, terms):
        # Fold every complemented wire into the receiving LUT's cube cover.
        cubes = []
        for term in terms:
            if ZERO in term:
                continue
            literals = list(dict.fromkeys(s for s in term if s != ONE))
            if any(negate(s) in literals for s in literals):
                continue
            if not literals:
                return ONE
            cubes.append(literals)
        if not cubes:
            return ZERO
        if len(cubes) == 1 and len(cubes[0]) == 1:
            return cubes[0][0]
        pins = list(dict.fromkeys(pin(s) for cube in cubes for s in cube))
        rows = []
        for cube in cubes:
            row = ["-"] * len(pins)
            for s in cube:
                row[pins.index(pin(s))] = "0" if s.startswith("!") else "1"
            rows.append("".join(row) + " 1")
        return self.node(pins, rows)

    def any_of(self, values, output=None, invert=False):
        values = list(dict.fromkeys(values))
        if len(values) == 1 and output is None:
            return values[0]
        # Equal complementary literals cannot occur in disjoint selector groups.
        names = [pin(s) for s in values]
        pattern = "".join("1" if s.startswith("!") else "0" for s in values)
        return self.node(names, [pattern + (" 1" if invert else " 0")], output)

    def direct_lut(self, indices, table):
        if not indices:
            return ZERO
        if len(indices) == 1:
            return f"a[{indices[0]}]"  # The normalized truth table starts with zero.
        key = (indices, table)
        if key not in self.direct:
            count = 1 << len(indices)
            phase = int(bin(table).count("1") <= count//2)
            cover = table if phase else table ^ ((1 << count)-1)
            rows = [bits(i, len(indices)) + f" {phase}" for i in range(count) if cover >> i & 1]
            self.direct[key] = self.node([f"a[{k}]" for k in indices], rows)
        return self.direct[key]

    def cofactor(self, block):
        inverted = bool(block[0] & 1)
        if inverted:
            block = block.translate(INVERT_BYTES)
        cache = self.cache[len(block)]
        if block not in cache:
            n = (8*len(block)).bit_length()-1
            table = int.from_bytes(block, "little")
            relevant = tuple(i for i, mask in enumerate(variable_masks(n))
                             if (table ^ (table >> (1 << i))) & mask)
            if len(relevant) <= 6:
                if len(relevant) != n:
                    table = sum(((table >> pos) & 1) << j for j, pos in enumerate(projection(relevant)))
                signal = self.direct_lut(relevant, table)
            else:
                step = len(block)//4
                data = [self.cofactor(block[i:i+step]) for i in range(0, len(block), step)]
                if len(set(data)) == 1:
                    signal = data[0]
                else:
                    terms = []
                    for j, value in enumerate(data):
                        sel = [f"a[{n-2+i}]" for i in range(2)]
                        terms.append([s if j >> i & 1 else negate(s) for i, s in enumerate(sel)] + [value])
                    signal = self.product_sum(terms)
            cache[block] = signal
        signal = cache[block]
        return negate(signal) if inverted else signal

    def decoder(self, start, stop, value):
        key = start, stop, value
        if key not in self.decoders:
            if stop-start <= 6:
                signals = [f"a[{10+i}]" for i in range(start, stop)]
                literals = [s if value >> i & 1 else negate(s) for i, s in enumerate(signals)]
                result = self.product_sum([literals])
            else:
                terms = []
                for lo, hi in ((0, 5), (5, 10), (10, 14)):
                    lo, hi = max(lo, start), min(hi, stop)
                    if lo < hi:
                        terms.append(self.decoder(lo, hi, (value >> (lo-start)) & ((1 << (hi-lo))-1)))
                result = self.product_sum([terms])
            self.decoders[key] = result
        return self.decoders[key]

    def intervals(self, data):
        # Cover each equal-valued run with aligned binary address ranges.
        grouped = defaultdict(list)
        start = 0
        for signal, run in groupby(data):
            stop = start + sum(1 for _ in run)
            if signal != ZERO:
                while start < stop:
                    alignment = (start & -start) if start else len(data)
                    size = min(alignment, 1 << ((stop-start).bit_length()-1))
                    skip = size.bit_length()-1
                    grouped[signal].append(self.decoder(skip, 14, start >> skip))
                    start += size
            start = stop
        return grouped

    def output(self, table, name):
        data = [self.cofactor(bytes(table[i:i+128])) for i in range(0, len(table), 128)]
        invert = data.count(ONE) > data.count(ZERO)
        if invert:
            data = [negate(s) for s in data]
        packed, terms, pins = [], [], set()
        for signal, enables in self.intervals(data).items():
            # Up to six level-two enables can share a level-three union.
            # A union is profitable when replacing at least four gated terms.
            if signal != ONE and len(enables) >= 4:
                merged = []
                for i in range(0,len(enables),6):
                    chunk = enables[i:i+6]
                    merged.extend([self.any_of(chunk)] if len(chunk) >= 4 else chunk)
                enables = merged
            for enable in enables:
                term = (enable, signal)
                required = {pin(s) for s in term if s not in (ZERO, ONE)}
                if terms and len(required | pins) > 6:
                    packed.append(self.product_sum(terms))
                    terms, pins = [], set()
                terms.append(term)
                pins.update(required)
        if terms:
            packed.append(self.product_sum(terms))
        while len(packed) > 6:
            packed = [self.any_of(packed[i:i+6]) for i in range(0,len(packed),6)]
        self.any_of(packed, name, invert)

    def assemble(self, tables):
        self.header()
        for i, table in enumerate(tables):
            self.output(table, f"sin[{i}]")
        self.finish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    tables = read_truth_tables(args.reference)
    with args.candidate.open("w", buffering=1024*1024) as stream:
        writer = CompactROM(stream)
        writer.assemble(tables)
    print(f"Generated {writer.count:,} LUTs")
