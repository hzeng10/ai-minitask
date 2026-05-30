#!/usr/bin/env python3
"""Sample-solution skeleton — TODO: replace with your real implementation.

Contract:
    python3 main.py --dxf <path> --drawing <path> --output-dir <path>

You must:
    1) Read the DXF file (--dxf).
    2) For every subSheetRange in --drawing JSON, render that bbox region
       as a 2048×2048 PNG.
    3) Inside --output-dir, create exactly one subdirectory (recommended:
       "<dxf-stem>-<yyyyMMdd-HH-mm-ss>"), write all PNGs + output.json there.
    4) Exit with status 0 on success.

See ../../problem.md for the full spec.
"""

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sample solution skeleton for the DXF region-export task."
    )
    parser.add_argument("--dxf", required=True, help="Path to the input DXF file.")
    parser.add_argument(
        "--drawing", required=True, help="Path to the drawing.json file."
    )
    parser.add_argument(
        "--output-dir", required=True,
        help="Output directory — create exactly one new subdirectory here.",
    )
    args = parser.parse_args()

    print(f"[skeleton] dxf={args.dxf}")
    print(f"[skeleton] drawing={args.drawing}")
    print(f"[skeleton] output_dir={args.output_dir}")
    print("[skeleton] TODO: implement the DXF→PNG export.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
