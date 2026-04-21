"""Command-line entry point for batch chart generation runs."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from src.execution.code_runner import CodeRunner
from src.execution.logging_utils import get_logger, log_kv
from src.modules.code_generator import CodeGenerator
from src.schemas.core import GenerationRequest


@dataclass(slots=True)
class BatchRunItem:
    """One batch item execution result."""

    image: str
    success: bool
    saved_code_path: str = ""
    rendered_image_path: str = ""
    comparison_image_path: str = ""
    error: str = ""


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for batch runs."""
    parser = argparse.ArgumentParser(description="Run ChartCraft generation in batch mode.")
    parser.add_argument(
        "--dataset",
        required=True,
        help="Folder name under data/ that contains source PNG files.",
    )
    parser.add_argument(
        "--exp",
        required=True,
        help="Experiment name used for the output subdirectory.",
    )
    parser.add_argument(
        "--images",
        nargs="*",
        default=None,
        help="Optional explicit PNG filenames. If omitted, files are auto-discovered.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Maximum number of auto-discovered images when --images is omitted.",
    )
    parser.add_argument(
        "--chart-spec",
        default="",
        help="Optional chart specification string passed to each run.",
    )
    parser.add_argument(
        "--user-goal",
        default="",
        help="Optional user goal string passed to each run.",
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="Stop the batch immediately after the first failure.",
    )
    return parser


def _resolve_images(dataset_name: str, explicit_images: list[str] | None, limit: int) -> list[str]:
    """Resolve image filenames from explicit list or dataset auto-discovery."""
    if explicit_images:
        return [Path(image_name).name for image_name in explicit_images]

    dataset_dir = Path("data") / dataset_name
    if not dataset_dir.exists():
        raise FileNotFoundError(f"Dataset folder not found: {dataset_dir}")
    if not dataset_dir.is_dir():
        raise NotADirectoryError(f"Dataset path is not a folder: {dataset_dir}")

    discovered = sorted(
        path.name for path in dataset_dir.glob("*.png") if path.is_file()
    )
    if not discovered:
        raise FileNotFoundError(f"No PNG files found under: {dataset_dir}")

    return discovered[: max(1, limit)]


def main() -> int:
    """Run multiple generation+rendering jobs and persist a batch summary."""
    args = build_parser().parse_args()
    logger = get_logger(__name__)
    images = _resolve_images(args.dataset, args.images, args.limit)

    generator = CodeGenerator()
    code_runner = CodeRunner()
    items: list[BatchRunItem] = []

    log_kv(
        logger,
        "batch_run_started",
        dataset=args.dataset,
        experiment=args.exp,
        image_count=len(images),
    )

    for image_name in images:
        try:
            generated = generator.run(
                GenerationRequest(
                    chart_spec=args.chart_spec,
                    user_goal=args.user_goal,
                    dataset_name=args.dataset,
                    source_png_name=image_name,
                    experiment_name=args.exp,
                )
            )
            execution = code_runner.run(generated)
            items.append(
                BatchRunItem(
                    image=image_name,
                    success=True,
                    saved_code_path=generated.saved_code_path,
                    rendered_image_path=execution.rendered_image_path,
                    comparison_image_path=execution.comparison_image_path,
                )
            )
            log_kv(logger, "batch_item_completed", image=image_name, success=True)
        except Exception as exc:  # noqa: BLE001
            items.append(
                BatchRunItem(
                    image=image_name,
                    success=False,
                    error=str(exc),
                )
            )
            log_kv(logger, "batch_item_failed", image=image_name, error=str(exc))
            if args.fail_fast:
                break

    success_count = sum(1 for item in items if item.success)
    failed_count = len(items) - success_count
    summary_payload = {
        "dataset": args.dataset,
        "experiment_name": args.exp,
        "requested_count": len(images),
        "executed_count": len(items),
        "success_count": success_count,
        "failed_count": failed_count,
        "items": [asdict(item) for item in items],
    }

    summary_path = Path("output") / args.exp / "batch_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(summary_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps(summary_payload, ensure_ascii=False, indent=2))
    print(f"Saved batch summary to: {summary_path}")
    log_kv(
        logger,
        "batch_run_completed",
        success_count=success_count,
        failed_count=failed_count,
        summary_path=str(summary_path),
    )
    return 0 if failed_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
