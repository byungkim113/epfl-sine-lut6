"""Exhaustive comparison of an emitted BLIF with the original binary AIGER network."""
import argparse
from collections import Counter
from functools import reduce
import hashlib
import json
import operator
from pathlib import Path

LOW = (1 << 1024) - 1
HIGH = (1 << 16384) - 1
INPUTS = [f"a[{i}]" for i in range(24)]
OUTPUTS = [f"sin[{i}]" for i in range(25)]


def input_pattern(bit, width):
    # Geometric replication of alternating runs of zeros and ones.
    half = 1 << bit
    return ((1 << width)-1) // ((1 << half)+1) << half


class Signal:
    __slots__ = ("kind", "base", "banks")

    def __init__(self, kind, base, banks=None):
        self.kind, self.base, self.banks = kind, base, banks

    @classmethod
    def low(cls, value):
        return cls("low", value)

    def row(self, bank):
        if self.kind == "low":
            return self.base
        if self.kind == "high":
            return LOW if self.base & (1 << bank) else 0
        return self.banks.get(bank, self.base)


def compile_cover(rows, width):
    if width == 0:
        if rows not in ([], ["0"], ["1"]):
            raise ValueError(f"Invalid constant {rows}")
        return lambda xs, mask: mask if rows == ["1"] else 0
    if rows == ["0"*width+" 0"]:
        return lambda xs, mask: reduce(operator.or_, xs, 0)
    if rows == ["1"*width+" 1"]:
        return lambda xs, mask: reduce(operator.and_, xs, mask)
    cubes = []
    phase = None
    for line in rows:
        pattern, value = line.split()
        if len(pattern) != width or any(c not in "-01" for c in pattern):
            raise ValueError(f"Invalid cube {line}")
        if value not in ("0", "1") or (phase is not None and phase != value):
            raise ValueError(f"Mixed or invalid BLIF cover {line}")
        phase = value
        cubes.append([(i, c == "0") for i, c in enumerate(pattern) if c != "-"])

    def evaluate(xs, mask):
        union = 0
        for literals in cubes:
            term = mask
            for i, negative in literals:
                term &= ~xs[i] if negative else xs[i]
            union |= term
        return mask ^ union if phase == "0" else union

    return evaluate


def evaluate_gate(args, evaluate):
    if all(x.kind == "low" for x in args):
        return Signal.low(evaluate([x.base for x in args], LOW))
    if all(x.kind == "high" for x in args):
        return Signal("high", evaluate([x.base for x in args], HIGH))
    default = evaluate([0 if x.kind == "high" else x.base for x in args], LOW)
    # Evaluate the full function. Outside these rows every pin equals its default.
    banks = set()
    high_bits = 0
    for x in args:
        if x.kind == "mixed":
            banks.update(x.banks)
        elif x.kind == "high":
            high_bits |= x.base
    while high_bits:
        bit = high_bits & -high_bits
        banks.add(bit.bit_length()-1)
        high_bits ^= bit
    exceptions = {}
    for bank in banks:
        value = evaluate([x.row(bank) for x in args], LOW)
        if value != default:
            exceptions[bank] = value
    return Signal("mixed", default, exceptions) if exceptions else Signal.low(default)


def directives(stream):
    header, rows = None, []
    for raw in stream:
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("."):
            if header is not None:
                yield header, rows
            header, rows = line.split(), []
        else:
            if header is None or header[0] != ".names":
                raise ValueError(f"Unexpected BLIF line {line}")
            rows.append(line)
    if header is not None:
        yield header, rows


def read_candidate(stream):
    uses = Counter()
    for line in stream:
        if line.startswith(".names "):
            uses.update(line.split()[1:-1])
    stream.seek(0)
    values = {}
    depths = dict.fromkeys(INPUTS, 0)
    for i, name in enumerate(INPUTS):
        values[name] = (Signal.low(input_pattern(i, 1024)) if i < 10
                        else Signal("high", input_pattern(i-10, 16384)))
    fanins = Counter()
    dangling = 0
    endpoints = set(OUTPUTS)
    ports = {}
    ended = False
    for header, rows in directives(stream):
        op, *pins = header
        if ended:
            raise ValueError("Unexpected data following .end")
        if op in (".inputs", ".outputs", ".model"):
            if op in ports:
                raise ValueError(f"Repeated {op}")
            ports[op] = pins
            continue
        if op == ".end":
            ended = True
            continue
        if op != ".names" or not pins:
            raise ValueError(f"Unsupported candidate directive {op}")
        dest = pins.pop()
        if dest in depths or len(pins) > 6 or len(set(pins)) != len(pins):
            raise ValueError(f"Invalid LUT driver or pins at {dest}")
        args = [values[p] for p in pins]
        values[dest] = evaluate_gate(args, compile_cover(rows, len(pins)))
        depths[dest] = 1 + max((depths[p] for p in pins), default=-1)
        fanins[len(pins)] += 1
        if not uses[dest] and dest not in endpoints:
            dangling += 1
        for p in pins:
            uses[p] -= 1
            if not uses[p] and p not in endpoints:
                del values[p]
    if not ended or ".model" not in ports or ports.get(".inputs") != INPUTS or ports.get(".outputs") != OUTPUTS:
        raise ValueError("Candidate interface or termination disagrees with the benchmark")
    return [values[p] for p in OUTPUTS], {
        "luts": sum(fanins.values()), "depth": max(depths[p] for p in OUTPUTS),
        "max_fanin": max(fanins), "fanin_histogram": dict(sorted(fanins.items())),
        "output_depths": [depths[p] for p in OUTPUTS], "dangling_luts": dangling,
    }


def read_aig(path):
    def delta(stream):
        total, shift = 0, 0
        while True:
            raw = stream.read(1)
            if not raw:
                raise ValueError("Truncated AIGER delta")
            byte = raw[0]
            total |= (byte & 127) << shift
            if byte < 128:
                return total
            shift += 7

    with path.open("rb") as stream:
        magic, *params = stream.readline().split()
        maximum, inputs, latches, outputs, count = map(int, params)
        if magic != b"aig" or (inputs, latches, outputs) != (24, 0, 25) or maximum != inputs + count:
            raise ValueError("Unexpected reference AIGER header")
        literals = [int(stream.readline()) for _ in range(outputs)]
        gates = []
        for var in range(inputs+1, maximum+1):
            a = 2*var - delta(stream)
            b = a - delta(stream)
            if not 0 <= b <= a < 2*var:
                raise ValueError("Invalid AIGER edge")
            gates.append((a >> 1, -(a & 1), b >> 1, -(b & 1)))
        # The pinned file includes named primary ports. Check order when present.
        for line in stream:
            line = line.strip()
            if line == b"c":
                break
            if line[:1] in (b"i", b"o"):
                idx, label = line.split(maxsplit=1)
                names = INPUTS if idx[:1] == b"i" else OUTPUTS
                if label.decode() != names[int(idx[1:])]:
                    raise ValueError("Unexpected AIGER symbol order")
    return gates, literals


def compare_block(outputs, expected, block):
    # A block contains 64 high-bit banks, each with every 10-bit low input.
    for idx, (signal, gold) in enumerate(zip(outputs, expected)):
        packed = b"".join(signal.row(block*64+i).to_bytes(128, "little") for i in range(64))
        difference = int.from_bytes(packed, "little") ^ gold
        if difference:
            pos = (difference & -difference).bit_length()-1
            raise ValueError(f"Mismatch at sin[{idx}], input {block*65536 + pos}")


def exhaustive(outputs, aig):
    gates, literals = read_aig(aig)
    mask = (1 << 65536) - 1
    state = [0] + [input_pattern(i, 65536) for i in range(16)] + [0]*(8+len(gates))
    for block in range(256):
        for bit in range(8):
            state[17+bit] = -((block >> bit) & 1)
        for i, (a, inv_a, b, inv_b) in enumerate(gates, 25):
            state[i] = (state[a] ^ inv_a) & (state[b] ^ inv_b)
        expected = [(state[lit >> 1] ^ -(lit & 1)) & mask for lit in literals]
        compare_block(outputs, expected, block)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            digest.update(block)
    return digest.hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference_aig", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    with args.candidate.open() as stream:
        outputs, stats = read_candidate(stream)
    if stats["depth"] > 9 or stats["dangling_luts"]:
        raise ValueError(f"Structural target failed: {stats}")
    exhaustive(outputs, args.reference_aig)
    stats.update(inputs_checked=1<<24, outputs_checked=25, output_bits_checked=25*(1<<24),
                 mismatches=0, reference_aig_sha256=sha256(args.reference_aig),
                 candidate_sha256=sha256(args.candidate))
    print(json.dumps(stats, indent=2))
