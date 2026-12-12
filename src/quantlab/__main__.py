"""Command-line entry point."""

from argparse import ArgumentParser
from importlib.metadata import version


def main() -> None:
    parser = ArgumentParser(
        prog="quantlab",
        description="QuantLab Sprint 0. Research specification and synthetic reference data.",
    )
    parser.add_argument("--version", action="version", version=version("quantlab"))
    parser.parse_args()
    parser.print_help()


if __name__ == "__main__":
    main()
