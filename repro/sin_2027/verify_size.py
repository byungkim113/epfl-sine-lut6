"""Exhaustively compare a compact sine BLIF with the EPFL binary AIG."""
import argparse
from io import StringIO
from pathlib import Path

from verify import INPUTS, OUTPUTS, compile_cover, directives, input_pattern, read_aig


def read_luts(path):
    # ABC wraps the input and output declarations in the submitted size BLIF.
    stream = StringIO(path.read_text().replace("\\\n", " "))
    index = {name: i for i, name in enumerate(INPUTS)}
    ports = {}
    luts = []
    for header, rows in directives(stream):
        op, *names = header
        if op in (".inputs", ".outputs"):
            ports[op] = names
        elif op == ".names":
            *pins, output = names
            if output in index or len(pins) > 6:
                raise ValueError(f"Invalid LUT at {output}")
            inputs = [index[pin] for pin in pins]
            luts.append((inputs, compile_cover(rows, len(inputs))))
            index[output] = len(index)
        elif op not in (".model", ".end"):
            raise ValueError(f"Unexpected BLIF directive {op}")
    if ports != {".inputs": INPUTS, ".outputs": OUTPUTS}:
        raise ValueError("The BLIF ports differ from the benchmark")
    return luts, [index[name] for name in OUTPUTS]


def compare(reference, candidate):
    ands, reference_outputs = read_aig(reference)
    luts, candidate_outputs = read_luts(candidate)
    width = 1 << 16
    mask = (1 << width) - 1
    low_bits = [input_pattern(bit, width) for bit in range(16)]
    for block in range(256):
        inputs = low_bits + [mask if block & (1 << bit) else 0 for bit in range(8)]
        aig = [0] + inputs
        for a, inv_a, b, inv_b in ands:
            aig.append((aig[a] ^ inv_a) & (aig[b] ^ inv_b))
        network = inputs.copy()
        for pins, evaluate in luts:
            network.append(evaluate([network[p] for p in pins], mask))
        for bit, (lut, literal) in enumerate(zip(candidate_outputs, reference_outputs)):
            expected = aig[literal >> 1] ^ -(literal & 1)
            diff = (network[lut] ^ expected) & mask
            if diff:
                first = block * width + (diff & -diff).bit_length() - 1
                raise ValueError(f"Mismatch at input {first}, sin[{bit}]")
    print(f"{len(luts)} LUTs, 16,777,216 inputs, 25 outputs, zero mismatches")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference_aig", type=Path)
    parser.add_argument("candidate_blif", type=Path)
    args = parser.parse_args()
    compare(args.reference_aig, args.candidate_blif)
