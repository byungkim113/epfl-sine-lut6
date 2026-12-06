"""Generate the EPFL sine circuit as a banked network of single-output 6-LUTs."""
import argparse
from pathlib import Path

LOW_COUNT = 1024
BANKS = 1 << 14
ZERO, ONE = "@zero", "@one"


def read_truth_tables(path):
    # The pinned EPFL BLIF is an AND/inverter network with one cube per gate.
    logical = path.read_text().replace("\\\n", " ").splitlines()
    inputs = logical[1].split()[1:]
    outputs = logical[2].split()[1:]
    if inputs != [f"a[{i}]" for i in range(24)] or outputs != [f"sin[{i}]" for i in range(25)]:
        raise ValueError("Unexpected reference ports")
    names = {name: i for i, name in enumerate(inputs)}
    gates = []
    for i in range(3, len(logical)-1, 2):
        op, left, right, name = logical[i].split()
        cube, phase = logical[i+1].split()
        if op != ".names" or cube not in ("00", "01", "10", "11") or phase not in ("0", "1"):
            raise ValueError(f"Unsupported reference gate at {name}")
        gates.append((names[left], names[right], -int(cube[0]=="0"), -int(cube[1]=="0"), -int(phase=="0")))
        names[name] = len(names)
    output_ids = [names[name] for name in outputs]
    tables = [bytearray() for _ in outputs]
    span = 1 << 16
    mask = (1 << span) - 1
    signal = [0] * len(names)
    for i in range(16):
        half = 1 << i
        pattern = ((1 << half) - 1) << half
        for j in range(i + 1, 16):
            pattern |= pattern << (1 << j)
        signal[i] = pattern
    for block in range(256):
        for i in range(8):
            signal[16+i] = -((block >> i) & 1)
        for idx, (left, right, inv_l, inv_r, inv_out) in enumerate(gates, 24):
            signal[idx] = ((signal[left] ^ inv_l) & (signal[right] ^ inv_r)) ^ inv_out
        for table, idx in zip(tables, output_ids):
            table.extend((signal[idx] & mask).to_bytes(span // 8, "little"))
    return tables


def bits(index, width):
    return format(index, f"0{width}b")[::-1]


class Emitter:
    def __init__(self, stream):
        self.stream = stream
        self.count = 0
        self.patterns = [[bits(i, 6) + " " + phase for i in range(64)] for phase in ("0", "1")]
        self.cache = {8: {}, 32: {}, 128: {}}

    def header(self):
        self.stream.write(".model top\n.inputs " + " ".join(f"a[{i}]" for i in range(24)) + "\n")
        self.stream.write(".outputs " + " ".join(f"sin[{i}]" for i in range(25)) + "\n")

    def finish(self):
        self.stream.write(".end\n")

    def node(self, pins, rows, name=None):
        if len(pins) > 6 or len(pins) != len(set(pins)):
            raise ValueError(f"Invalid pin list {pins}")
        self.count += 1
        name = name or f"n{self.count}"
        self.stream.write(".names " + " ".join([*pins, name]) + "\n" + "\n".join(rows) + "\n")
        return name

    def mux(self, data, select_base):
        if all(x == data[0] for x in data):
            return data[0]
        data_pins = list(dict.fromkeys(x for x in data if x not in (ZERO, ONE)))
        rows = []
        for idx, name in enumerate(data):
            if name == ZERO:
                continue
            flags = ["-"] * len(data_pins)
            if name != ONE:
                flags[data_pins.index(name)] = "1"
            rows.append(bits(idx, 2) + "".join(flags) + " 1")
        return self.node([f"a[{select_base}]", f"a[{select_base+1}]", *data_pins], rows)

    def cofactor(self, block):
        width = len(block)
        cache = self.cache[width]
        if block in cache:
            return cache[block]
        if block == bytes(width):
            name = ZERO
        elif block == b"\xff" * width:
            name = ONE
        elif width == 8:
            value = int.from_bytes(block, "little")
            # An off-set cover is smaller for a truth table containing mostly ones.
            phase = int(bin(value).count("1") <= 32)
            cover = value if phase else value ^ ((1 << 64)-1)
            rows = []
            while cover:
                bit = cover & -cover
                rows.append(self.patterns[phase][bit.bit_length()-1])
                cover ^= bit
            name = self.node([f"a[{i}]" for i in range(6)], rows)
        else:
            step = width // 4
            children = [self.cofactor(block[i:i+step]) for i in range(0, width, step)]
            name = self.mux(children, 6 if width == 32 else 8)
        cache[block] = name
        return name

    def selectors(self):
        groups = []
        for start, width in ((10, 5), (15, 5), (20, 4)):
            pins = [f"a[{i}]" for i in range(start, start+width)]
            groups.append([self.node(pins, [bits(i, width) + " 1"]) for i in range(1 << width)])
        return [self.node([groups[0][b & 31], groups[1][(b >> 5) & 31], groups[2][b >> 10]],
                          ["111 1"]) for b in range(BANKS)]

    def gated_group(self, terms):
        pins = list(dict.fromkeys(pin for enable, data in terms for pin in (enable, data) if pin != ONE))
        rows = []
        for enable, data in terms:
            row = ["-"] * len(pins)
            row[pins.index(enable)] = "1"
            if data != ONE:
                row[pins.index(data)] = "1"
            rows.append("".join(row) + " 1")
        return self.node(pins, rows)

    def reduce_or(self, roots, output):
        while len(roots) > 6:
            next_roots = []
            for start in range(0, len(roots), 6):
                group = roots[start:start+6]
                next_roots.append(group[0] if len(group) == 1 else self.node(group, ["0"*len(group)+" 0"]))
            roots = next_roots
        self.node(roots, ["0"*len(roots)+" 0"], output)

    def assemble(self, tables):
        self.header()
        enables = self.selectors()
        for i, table in enumerate(tables):
            groups, terms = [], []
            for bank, enable in enumerate(enables):
                start = bank * (LOW_COUNT // 8)
                data = self.cofactor(bytes(table[start:start+LOW_COUNT//8]))
                if data == ZERO:
                    continue
                terms.append((enable, data))
                if len(terms) == 3:
                    groups.append(self.gated_group(terms))
                    terms = []
            if terms:
                groups.append(self.gated_group(terms))
            self.reduce_or(groups, f"sin[{i}]")
        self.finish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    tables = read_truth_tables(args.reference)
    with args.candidate.open("w", buffering=1024*1024) as out:
        writer = Emitter(out)
        writer.assemble(tables)
    print(f"Emitted {writer.count:,} LUTs", flush=True)
