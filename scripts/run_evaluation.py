#!/usr/bin/env python3
"""CLI entrypoint for held-out multi-seed evaluation and sensitivity suite."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from quote_platform.core.config import Round1Config
from quote_platform.evaluation.runner import evaluate_seeds, run_sensitivity_suite


def _git_commit() -> str | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        )
        return proc.stdout.strip() or None
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Project QUOTE Phase 1 evaluation.")
    parser.add_argument("--seed-start", type=int, default=10000)
    parser.add_argument("--seeds", type=int, default=200)
    parser.add_argument("--sensitivity-seed-start", type=int, default=20000)
    parser.add_argument("--sensitivity-seeds", type=int, default=30)
    parser.add_argument("--out", type=Path, default=Path("outputs/phase1_eval.json"))
    args = parser.parse_args()

    base_config = Round1Config()
    eval_seeds = range(args.seed_start, args.seed_start + args.seeds)
    sens_seeds = range(
        args.sensitivity_seed_start,
        args.sensitivity_seed_start + args.sensitivity_seeds,
    )

    report = {
        "metadata": {
            "python_version": sys.version,
            "config_hash": base_config.config_hash(),
            "git_commit": _git_commit(),
        },
        "held_out_evaluation": evaluate_seeds(base_config, eval_seeds),
        "sensitivity_suite": run_sensitivity_suite(base_config, sens_seeds),
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote evaluation report to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
