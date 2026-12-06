# Reproduce the EPFL sine size and depth entries

Run from the benchmark checkout or extracted packet root. The combined check uses Python 3 and its standard library. It checks the SHA-256 manifest, then runs the size and depth comparisons against the original `arithmetic/sin.aig`. The reference AIG and BLIF come from EPFL revision `82d8cc6910419298e713a46644ed59fd3df53038`. Their MIT notice is included. [Reference revision](https://github.com/lsils/benchmarks/tree/82d8cc6910419298e713a46644ed59fd3df53038/arithmetic)

```sh
python3 -B repro/sin_2027/check_all.py
```

## Exhaustive comparisons

To run a single entry, use its checker directly.

```sh
python3 -B repro/sin_2027/verify_size.py arithmetic/sin.aig best_results/size/sin_size_2027.blif
python3 -B repro/sin_2027/verify.py arithmetic/sin.aig best_results/depth/sin_depth_2027.blif
```

Both checkers read LUT covers from the candidate BLIF and decode the reference AIG's AND gates and complemented edges. For the small netlist, the size checker evaluates all LUTs on batches of 65,536 input words. For the large netlist, the depth checker evaluates the BLIF using 1,024-bit rows indexed by the 14 high input bits, then compares the reassembled outputs with the AIG across the same complete input space. It also checks port order, single drivers, fan-in, dangling nodes, and the depth of every output.

The size checker prints `585 LUTs, 16,777,216 inputs, 25 outputs, zero mismatches`. The depth checker emits JSON including `luts = 706569`, `depth = 9`, `max_fanin = 6`, and `mismatches = 0`. In the submitted depth netlist, 14 outputs have depth 9, three have depth 8, three have depth 7, three have depth 6, and two have depth 5.

## Independent size checker

For a second implementation of the size check, fetch the C checker released with PR #103. The SHA-256 of the tested C source is `3dc53c4dacd9cabd05ab7013302c8a9c163855d443c7e24a45d8bf0c5d539f95`. The final command prints the LUT count, maximum fan-in, and level count, followed by `netlist against benchmark: 0 differ`. [Public checker source](https://github.com/colony-technology/speedrunpapi/blob/67400ddc9ddeb981659658fc4b955d9a8b9444b9/hardware/epfl-2027-round3/sin-size/check_sin.c)

```sh
curl -fL https://raw.githubusercontent.com/colony-technology/speedrunpapi/67400ddc9ddeb981659658fc4b955d9a8b9444b9/hardware/epfl-2027-round3/sin-size/check_sin.c -o pr103_check_sin.c
cc -O3 -o pr103_check_sin pr103_check_sin.c -lpthread
./pr103_check_sin arithmetic/sin.aig best_results/size/sin_size_2027.blif 4
```

## Negative control

`repro/sin_2027/control_flip_sin0_at_ffffff.aig` copies the 5,416 original AND gates, appends logic for the AND of all 24 inputs, and XORs that signal into `sin[0]`. This changes one of the 419,430,400 expected output bits. The combined control run checks that each Python program exits with a mismatch identifying input 16,777,215 and output bit 0. It fails if either checker accepts the control or reports a different failure.

```sh
python3 -B repro/sin_2027/check_all.py --negative-control
```

The C checker can test the same control after the build above. This invocation should exit with status 1 and report `1 differ, first at 0xffffff`.

```sh
./pr103_check_sin repro/sin_2027/control_flip_sin0_at_ffffff.aig best_results/size/sin_size_2027.blif 4
```

## ABC measurements, starting network, and size synthesis

Use Berkeley ABC revision `4669be7aff551411bb05fe724389300818625205` to reproduce the tool setup. In `print_stats`, `nd` gives the node count and `lev` the maximum number of LUTs on an input-to-output path. [Berkeley ABC](https://github.com/berkeley-abc/abc/tree/4669be7aff551411bb05fe724389300818625205)

```sh
abc -s -c 'read_blif best_results/size/sin_size_2027.blif; print_stats'
abc -s -c 'read_blif best_results/depth/sin_depth_2027.blif; print_stats'
```

The additional ABC equivalence proof compares the size candidate with lmtlssss's 587-LUT, 84-level starting file. The bundled copy has SHA-256 `a4de6e414dee8d27bedf2572da8efc62eafa72f63350ad0f1685cbbbcd9a952b`. ABC prints `Networks are equivalent.` [Bundled starting netlist](sin_pr103.blif) · [Original file from PR #103](https://github.com/lmtlssss/benchmarks/blob/28b634d9af64583fd72ccc23d3bffd8faf414889/best_results/size/sin_size_2027.blif)

```sh
abc -s -c 'cec repro/sin_2027/sin_pr103.blif best_results/size/sin_size_2027.blif'
```

To repeat the size search, use the following two passes. Both used one worker and windows of up to five LUTs. The 45-second area pass with seed 29 reached 586 LUTs at 85 levels. The 50-second depth-bounded pass with seed 7 reached 585 LUTs at 85 levels. Elapsed-time budgets can change which rewrites the solver explores on another run. The submitted BLIF and its hash identify the measured candidate.

```sh
abc -s -c 'read_blif repro/sin_2027/sin_pr103.blif; elslim2 -D 0 -G 6 -T 45 -N 29 -S 5; write_blif size_stage1.blif'
abc -s -c 'read_blif size_stage1.blif; elslim2 -D 1 -G 6 -T 50 -N 7 -S 5; write_blif size_replay.blif'
```

## Depth synthesis and file integrity

```sh
python3 -B repro/sin_2027/depth/area9.py arithmetic/sin.blif depth_replay.blif
cmp depth_replay.blif best_results/depth/sin_depth_2027.blif
```

The generator reported `Generated 706,569 LUTs`. The file comparison returned status 0. For an integrity-only check, run `shasum -a 256 -c repro/sin_2027/SHA256SUMS` on macOS or `sha256sum -c repro/sin_2027/SHA256SUMS` on Linux. Measurements, SHA-256 values, and the hardware and software used for the timed runs are in `repro/sin_2027/results.json`.
