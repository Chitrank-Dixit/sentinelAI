"""Headless CLI for running SentinelAI synthetic evaluation suites (SPEC-012 Profiles A & D)."""

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

from src.eval.runner import render_evaluation_report_markdown, run_evaluation_suite
from src.eval.scenarios import get_builtin_scenarios, validate_dataset_integrity
from src.llm.client import DeterministicMockModelClient
from src.schemas.evaluation import EvaluationReport, EvaluationRunConfig


def _resolve_git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return out.strip() or "unknown"
    except Exception:
        return "unknown"


async def _run_async(
    args: argparse.Namespace,
    *,
    baseline: EvaluationReport | None = None,
) -> EvaluationReport:
    scenarios = get_builtin_scenarios()
    validate_dataset_integrity(scenarios)

    if args.scenario_id:
        scenarios = [s for s in scenarios if s.scenario_id == args.scenario_id]
        if not scenarios:
            raise ValueError(f"Unknown scenario_id: {args.scenario_id}")

    config = EvaluationRunConfig(
        profile=args.profile,
        provider=args.provider,
        model_name=args.model,
        prompt_version=args.prompt_version,
        workflow_version=args.workflow_version,
        temperature=args.temperature,
        seed=args.seed,
    )
    model = DeterministicMockModelClient() if args.provider == "mock" else None
    return await run_evaluation_suite(
        scenarios,
        config=config,
        model=model,
        baseline=baseline,
        git_commit=_resolve_git_commit(),
        run_id=args.run_id,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run SentinelAI synthetic evaluation suite")
    parser.add_argument(
        "--profile",
        default="profile_a",
        choices=["profile_a", "profile_b", "profile_c", "profile_d"],
    )
    parser.add_argument("--provider", default="mock")
    parser.add_argument("--model", default="deterministic-mock-v1")
    parser.add_argument("--prompt-version", default="1.0.0")
    parser.add_argument("--workflow-version", default="1.0.0")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scenario-id", default=None)
    parser.add_argument("--baseline", default=None, help="Path to baseline EvaluationReport JSON")
    parser.add_argument(
        "--output-dir", default=None, help="Directory to write JSON and Markdown reports"
    )
    parser.add_argument("--run-id", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    baseline: EvaluationReport | None = None
    if args.baseline:
        baseline_path = Path(args.baseline)
        baseline = EvaluationReport.model_validate_json(baseline_path.read_text(encoding="utf-8"))

    report = asyncio.run(_run_async(args, baseline=baseline))
    if args.output_dir:
        out_dir = Path(args.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{report.run_id}.json").write_text(
            json.dumps(report.model_dump(mode="json"), indent=2),
            encoding="utf-8",
        )
        (out_dir / f"{report.run_id}.md").write_text(
            render_evaluation_report_markdown(report),
            encoding="utf-8",
        )

    print(render_evaluation_report_markdown(report))
    return 0 if report.gate_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
