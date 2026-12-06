# EPFL sine LUT-6 netlists

Two circuits implement the EPFL `sin` benchmark for the 2027 size and depth tables. Both accept the same 24-bit input and produce the same 25 output bits.

| Circuit | LUTs | Levels | Synthesis method |
| --- | ---: | ---: | --- |
| [Size netlist](best_results/size/sin_size_2027.blif) | **585** | 85 | SAT-based LUT rewriting with Berkeley ABC `elslim2` |
| [Depth netlist](best_results/depth/sin_depth_2027.blif) | 706,569 | **9** | Banked truth-table decomposition |

For size, we started from lmtlssss's 587-LUT, 84-level circuit and removed one LUT in each of two ABC passes. For depth, we generated a separate circuit from the EPFL truth table and shared repeated functions across input banks. Every LUT has two to six inputs. Both netlists preserve the benchmark's port names and order. [Size starting netlist](https://github.com/lmtlssss/benchmarks/blob/28b634d9af64583fd72ccc23d3bffd8faf414889/best_results/size/sin_size_2027.blif) · [EPFL reference](https://github.com/lsils/benchmarks/tree/82d8cc6910419298e713a46644ed59fd3df53038/arithmetic)

## Verify both circuits

Clone the repository or extract its ZIP, then run the following command from the top directory. The check uses Python 3 and its standard library. [Download the repository ZIP](https://github.com/byungkim113/epfl-sine-lut6/archive/refs/heads/main.zip)

```sh
python3 -B repro/sin_2027/check_all.py
```

The program checks the SHA-256 manifest and compares each circuit with EPFL's original `arithmetic/sin.aig`. Both matched all 25 outputs on all 16,777,216 inputs. To test the checkers themselves, rerun with `--negative-control`. Both must identify the one altered output bit, `sin[0]` at input `0xffffff`. [Reproduction instructions](repro/sin_2027/REPRODUCE.md) · [Verification results](repro/sin_2027/results.json)

The submission draft compares both designs with the published table and the open sine submissions. It also identifies the reference used for each equivalence check. [Submission draft](PULL_REQUEST.md)

Byung Kim (Independent) and Yucheng Wang (University of Wisconsin-Madison). The EPFL reference files include the upstream [MIT license](LICENSE).
