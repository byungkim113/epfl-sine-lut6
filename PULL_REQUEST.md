# Submit sine for both LUT-6 tables (585 LUTs for size, 9 levels for depth)

We submit two implementations of EPFL `sin` for the 2027 cycle. Both take the benchmark's 24-bit input `a[0]` through `a[23]` and reproduce its 25 fixed-point output bits `sin[0]` through `sin[24]`. Each logic node is a single-output LUT with at most six inputs.

**Authors**  
Byung Kim (Independent) and Yucheng Wang (University of Wisconsin-Madison)

| Sine table | This submission, LUTs / levels | Published 2026, LUTs / levels | Open PR comparison, December 5, 2026 |
| --- | ---: | ---: | --- |
| Size | **585** / 85 | 994 / 115 | 587 / 83 in #63 and 587 / 84 in #103 |
| Depth | 706,569 / **9** | 666,529 / 10 | 153,392 / 10 in #101 |

The size entry saves two LUTs at the cost of two levels relative to #63. The depth entry shortens the longest path by one LUT and uses 553,177 more LUTs than #101. [Published results](https://github.com/lsils/benchmarks/tree/master/best_results) · [PR #63](https://github.com/lsils/benchmarks/pull/63) · [PR #103](https://github.com/lsils/benchmarks/pull/103) · [PR #101](https://github.com/lsils/benchmarks/pull/101)

## Methodology

**Size.** We started from lmtlssss's 587-LUT, 84-level sine network in PR #103. Two passes of Berkeley ABC's SAT-based local optimizer, `elslim2`, each removed one LUT. The area pass produced 586 LUTs at 85 levels. The depth-bounded pass produced 585 LUTs at the same 85 levels. The reproduction notes give the seeds, time budgets, and exact starting-file hash. [Starting network](https://github.com/lmtlssss/benchmarks/blob/28b634d9af64583fd72ccc23d3bffd8faf414889/best_results/size/sin_size_2027.blif) · [ABC revision](https://github.com/berkeley-abc/abc/tree/4669be7aff551411bb05fe724389300818625205)

**Depth.** We evaluated EPFL's original sine BLIF to obtain the exact truth table of each output. The high 14 input bits select a bank, and the low 10 bits select a value within it. The generator shares equal or complementary functions across banks and outputs. It maps each function that depends on six or fewer inputs directly to a LUT and combines adjacent bank addresses that select the same value. Six-input OR trees combine the partial results. Fourteen outputs reach nine LUT levels. The other eleven reach five through eight. [Original EPFL sine circuit](https://github.com/lsils/benchmarks/blob/82d8cc6910419298e713a46644ed59fd3df53038/arithmetic/sin.blif)

## Checking

From the repository or extracted ZIP root, this command verifies the file hashes and reruns both exhaustive comparisons using Python's standard library. [Verification repository](https://github.com/byungkim113/epfl-sine-lut6) · [Download the files](https://github.com/byungkim113/epfl-sine-lut6/archive/refs/heads/main.zip)

```sh
python3 -B repro/sin_2027/check_all.py
```

The reference for both entries is EPFL's binary AND-inverter graph, `arithmetic/sin.aig`. Each Python checker reads the submitted BLIF and the reference separately, then compares all 25 outputs for every input from `0x000000` through `0xffffff`. This covers **419,430,400 output-bit comparisons per circuit**. The additional ABC equivalence check uses the PR #103 starting netlist as its reference. [Pinned EPFL reference](https://github.com/lsils/benchmarks/blob/82d8cc6910419298e713a46644ed59fd3df53038/arithmetic/sin.aig) · [Independent C checker from PR #103](https://github.com/colony-technology/speedrunpapi/blob/67400ddc9ddeb981659658fc4b955d9a8b9444b9/hardware/epfl-2027-round3/sin-size/check_sin.c)

| Circuit and check | Compared with | Observed result | Wall time |
| --- | --- | --- | ---: |
| Size, bundled Python checker | EPFL `sin.aig` | 0 output-bit mismatches | 63.18 s |
| Size, public PR #103 C checker | EPFL `sin.aig` | 0 of 16,777,216 input words differed | 1.61 s |
| Size, ABC `cec` | PR #103's 587-LUT BLIF | `Networks are equivalent.` | 6.86 s |
| Depth, bundled Python checker | EPFL `sin.aig` | 0 output-bit mismatches | 39.46 s |

Times are from one run on an Apple M4 with macOS 26.6.2. Each Python check ran in one CPython 3.9.6 process. The C checker used four threads.

**LUT count and depth.** Run `print_stats` on the two submitted files. ABC reports `nd = 585, lev = 85` for size and `nd = 706569, lev = 9` for depth, with 24 inputs, 25 outputs, and zero latches in each. The depth checker also found zero dangling LUTs. Rebuilding the depth BLIF from the original benchmark reproduced the submitted file byte for byte.

```sh
abc -s -c 'read_blif best_results/size/sin_size_2027.blif; print_stats'
abc -s -c 'read_blif best_results/depth/sin_depth_2027.blif; print_stats'
```

**Single-bit negative control.** A separate test reference flips only `sin[0]` at the single input `0xffffff`. Both Python checkers identified that exact bit and input. The independent C checker reported exactly one differing input word on the size entry. The following command succeeds only when both Python checkers report the expected mismatch.

```sh
python3 -B repro/sin_2027/check_all.py --negative-control
```

## Submitted files

| BLIF file | Bytes | SHA-256 |
| --- | ---: | --- |
| `best_results/size/sin_size_2027.blif` | 185,122 | `689dd76a1cbdd0043d6c9dec57f1f160f0bfd0a3b0fd736ce698ad816efe56b9` |
| `best_results/depth/sin_depth_2027.blif` | 85,875,908 | `ca418d52ff0fc87427da5f979ed5b0e221876e85e621801e7307850a0987363c` |

The reproduction notes give the individual commands for synthesis, the external checks, and the depth rebuild. The results and checksum files record the measurements and exact file versions. [Reproduction notes](https://github.com/byungkim113/epfl-sine-lut6/blob/main/repro/sin_2027/REPRODUCE.md) · [Results](https://github.com/byungkim113/epfl-sine-lut6/blob/main/repro/sin_2027/results.json) · [SHA-256 checksums](https://github.com/byungkim113/epfl-sine-lut6/blob/main/repro/sin_2027/SHA256SUMS)
