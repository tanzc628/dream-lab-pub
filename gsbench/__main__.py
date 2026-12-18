"""Command line entry point."""
import argparse
from pathlib import Path

from .compare import compare
from .demo import demo


def main():
    cli = argparse.ArgumentParser(description="Compare Gaussian edits in shared camera views.")
    commands = cli.add_subparsers(dest="command", required=True)
    example = commands.add_parser("demo", help="Create a synthetic scene and its report")
    example.add_argument("folder", type=Path, help="New folder")
    run = commands.add_parser("compare", help="Render variants and create an offline HTML report")
    run.add_argument("--cameras", required=True, type=Path, help="Camera JSON array")
    run.add_argument("--original", required=True, type=Path, help="Original Gaussian PLY")
    run.add_argument("--candidate", required=True, type=Path, action="append",
                     help="Candidate Gaussian PLY. Repeat for more candidates.")
    run.add_argument("--edited", type=Path, help="Optional Gaussian reconstructed from the completed scene")
    run.add_argument("--targets", required=True, type=Path, help="Directory of target RGB PNGs")
    run.add_argument("--masks", type=Path, help="Optional directory of grayscale PNG masks")
    run.add_argument("--out", required=True, type=Path, help="New report folder")
    args = cli.parse_args()
    try:
        if args.command == "demo":
            result = demo(args.folder)
        else:
            result = compare(args.cameras, args.original, args.candidate, args.edited,
                             args.targets, args.out, args.masks)
    except (OSError, ValueError, TypeError, KeyError, FloatingPointError) as error:
        cli.error(str(error))
    print(result)


if __name__ == "__main__":
    main()
