"""Verify the sine submission files and compare both netlists with the reference."""
import argparse
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from verify import sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--negative-control", action="store_true",
        help="require both checkers to identify the changed bit at input 0xffffff",
    )
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    root = here.parents[1]
    for line in (here / "SHA256SUMS").read_text().splitlines():
        expected, path = line.split("  ", 1)
        if sha256(root / path) != expected:
            sys.exit(f"SHA-256 mismatch for {path}")
    print("SHA-256 manifest verified.", flush=True)

    reference = (here / "control_flip_sin0_at_ffffff.aig" if args.negative_control
                 else root / "arithmetic/sin.aig")
    checks = [
        ("size", "verify_size.py", "Mismatch at input 16777215, sin[0]"),
        ("depth", "verify.py", "Mismatch at sin[0], input 16777215"),
    ]
    for track, script, expected_error in checks:
        netlist = root / "best_results" / track / f"sin_{track}_2027.blif"
        start = perf_counter()
        proc = subprocess.run(
            [sys.executable, "-B", str(here / script), str(reference), str(netlist)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        elapsed = perf_counter() - start
        if args.negative_control:
            if proc.returncode != 1 or f"ValueError: {expected_error}" not in proc.stdout.splitlines():
                sys.exit(f"{track} checker did not report the expected mismatch.\n{proc.stdout}")
            print(f"{track} negative control: {expected_error} ({elapsed:.2f} s)", flush=True)
        else:
            print(proc.stdout, end="", flush=True)
            if proc.returncode:
                sys.exit(proc.returncode)
            print(f"{track} equivalence check passed ({elapsed:.2f} s).", flush=True)


if __name__ == "__main__":
    main()
