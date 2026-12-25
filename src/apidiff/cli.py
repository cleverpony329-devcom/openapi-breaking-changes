"""Command line: api-diff OLD NEW."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from .compare import breaking_changes


def load(path: Path) -> dict[str, Any]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))  # JSON is valid YAML
    if not isinstance(document, dict) or not str(document.get("openapi", "")).startswith("3."):
        raise ValueError(f"{path} is not an OpenAPI 3 file")
    return document


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="api-diff", description="Find breaking API changes.")
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args(argv)
    try:
        changes = breaking_changes(load(args.old), load(args.new))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for change in changes:
        print(f"BREAKING  {change}")
    print(f"{len(changes)} breaking change(s) found" if changes else "No breaking changes found")
    return 1 if changes else 0


if __name__ == "__main__":
    sys.exit(main())
