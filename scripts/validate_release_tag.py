#!/usr/bin/env python3
"""Validate the project's v-prefixed SemVer release tag format."""

import re
import sys

NUMERIC = r"(?:0|[1-9][0-9]*)"
NON_NUMERIC = r"[0-9]*[A-Za-z-][0-9A-Za-z-]*"
IDENTIFIER = rf"(?:{NUMERIC}|{NON_NUMERIC})"
SEMVER = re.compile(
    rf"v{NUMERIC}\.{NUMERIC}\.{NUMERIC}"
    rf"(?:-{IDENTIFIER}(?:\.{IDENTIFIER})*)?"
)


def is_release_tag(value: str) -> bool:
    return SEMVER.fullmatch(value) is not None


if __name__ == "__main__":
    if len(sys.argv) != 2 or not is_release_tag(sys.argv[1]):
        print("Expected a strict v-prefixed SemVer release tag.", file=sys.stderr)
        raise SystemExit(1)
