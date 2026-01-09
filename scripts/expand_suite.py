#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path

import yaml


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", required=True, help="Path to cloned repo root")
    ap.add_argument("--suite", required=True, help="Suite path (file or directory) relative to repo root")
    ap.add_argument("--out", required=True, help="Output JSON file path")
    args = ap.parse_args()

    repo = Path(args.repo_root).resolve()
    suite_path = (repo / args.suite).resolve()

    if not str(suite_path).startswith(str(repo)):
        raise SystemExit(f"Suite path escapes repo root: {suite_path}")

    cases = []

    if suite_path.is_dir():
        # Treat directory as "all case yamls inside"
        for p in sorted(suite_path.glob("*.yaml")):
            cases.append(os.path.relpath(p, repo))
    else:
        if not suite_path.exists():
            raise SystemExit(f"Suite file not found: {suite_path}")

        with open(suite_path, "r", encoding="utf-8") as f:
            suite = yaml.safe_load(f) or {}

        if "cases" not in suite or not isinstance(suite["cases"], list):
            raise SystemExit("Suite must contain a list field: cases")

        cases = suite["cases"]

    if not cases:
        raise SystemExit("No cases resolved from suite")

    outp = Path(args.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(cases), encoding="utf-8")
    print(f"Wrote {len(cases)} cases to {outp}")


if __name__ == "__main__":
    main()