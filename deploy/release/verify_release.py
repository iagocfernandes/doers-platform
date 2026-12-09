#!/usr/bin/env python3
"""Verify a git archive export against a release.json."""

import argparse
from pathlib import Path
import sys

from release_manifest import ReleaseError, load, verify_tree


class VerifyArguments(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "RELEASE_ARGUMENTS\n")


def main(argv=None):
    parser = VerifyArguments(description=__doc__)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--tree", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        release = load(args.release)
        verify_tree(release, args.tree)
    except ReleaseError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"RELEASE_OK {release['commit']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
