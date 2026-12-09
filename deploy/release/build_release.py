#!/usr/bin/env python3
"""Write a new release.json for a local Git commit."""

import argparse
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from release_manifest import ReleaseError, build, dump


def write_new(path, content):
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".release-") as temporary:
            temporary.write(content.encode("utf-8"))
            temporary.flush()
            os.fchmod(temporary.fileno(), 0o644)
            os.fsync(temporary.fileno())
            # Publish the completed file atomically while requiring a new name.
            os.link(temporary.name, path)
    except FileExistsError:
        raise ReleaseError("RELEASE_OUTPUT_EXISTS") from None
    except OSError:
        raise ReleaseError("RELEASE_OUTPUT_ERROR") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--panel-image", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        if os.path.lexists(args.output):
            raise ReleaseError("RELEASE_OUTPUT_EXISTS")
        write_new(args.output, dump(build(args.repo, args.commit, args.panel_image)))
    except ReleaseError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
