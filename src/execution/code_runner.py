"""Execution helper for running generated chart code and capturing rendered output."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from src.execution.logging_utils import get_logger, log_kv
from src.schemas.core import CodeExecutionResult, CodeGeneratorOutput


class CodeRunner:
    """Execute generated Python code and save a rendered chart image."""

    def __init__(self) -> None:
        """Initialize the code runner."""
        self.logger = get_logger(__name__)

    def run(self, generator_output: CodeGeneratorOutput) -> CodeExecutionResult:
        """Execute generated code in a subprocess and capture rendered output."""
        code_path = Path(generator_output.saved_code_path).resolve()
        output_dir = code_path.parent
        png_stem = code_path.stem.removeprefix("direct_") or code_path.stem
        rendered_path = output_dir / f"direct_{png_stem}.png"
        comparison_path = output_dir / f"comparison_{png_stem}.png"

        command = [
            sys.executable,
            "-c",
            self._build_wrapper_script(),
            str(code_path),
            str(rendered_path),
            str(output_dir),
        ]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            cwd=output_dir,
        )
        success = completed.returncode == 0 and rendered_path.exists()
        comparison_result_path = ""
        if success:
            try:
                self._save_comparison_image(
                    source_image_path=Path(generator_output.source_image_path),
                    rendered_image_path=rendered_path,
                    comparison_image_path=comparison_path,
                )
                comparison_result_path = str(comparison_path)
            except Exception as exc:
                log_kv(
                    self.logger,
                    "comparison_image_failed",
                    source_image_path=generator_output.source_image_path,
                    rendered_image_path=str(rendered_path),
                    error=str(exc),
                )
        result = CodeExecutionResult(
            success=success,
            rendered_image_path=str(rendered_path),
            comparison_image_path=comparison_result_path,
            stdout=completed.stdout,
            stderr=completed.stderr,
            return_code=completed.returncode,
        )
        log_kv(
            self.logger,
            "code_runner_completed",
            success=success,
            rendered_image_path=result.rendered_image_path,
            comparison_image_path=result.comparison_image_path,
            return_code=result.return_code,
        )
        return result

    def _save_comparison_image(
        self,
        source_image_path: Path,
        rendered_image_path: Path,
        comparison_image_path: Path,
    ) -> None:
        """Save a side-by-side comparison image with gt on the left and generated on the right."""
        gt_image = Image.open(source_image_path).convert("RGBA")
        rendered_image = Image.open(rendered_image_path).convert("RGBA")

        margin = 32
        gap = 32
        title_height = 48
        panel_padding = 16
        resample = getattr(Image, "Resampling", Image).LANCZOS
        background_color = (255, 255, 255, 255)

        panel_width = max(gt_image.width, rendered_image.width)
        panel_height = max(gt_image.height, rendered_image.height)
        canvas_width = (panel_width * 2) + gap + (margin * 2) + (panel_padding * 4)
        canvas_height = panel_height + title_height + (margin * 2) + (panel_padding * 2)

        canvas = Image.new("RGBA", (canvas_width, canvas_height), background_color)
        draw = ImageDraw.Draw(canvas)
        font = ImageFont.load_default()

        gt_panel_x = margin
        rendered_panel_x = margin + panel_width + gap + (panel_padding * 2)
        panel_y = margin + title_height
        gt_x = gt_panel_x + panel_padding
        rendered_x = rendered_panel_x + panel_padding
        image_y = panel_y + panel_padding

        draw.rectangle(
            [
                gt_panel_x,
                panel_y,
                gt_panel_x + panel_width + (panel_padding * 2),
                panel_y + panel_height + (panel_padding * 2),
            ],
            outline=(220, 220, 220, 255),
            width=2,
        )
        draw.rectangle(
            [
                rendered_panel_x,
                panel_y,
                rendered_panel_x + panel_width + (panel_padding * 2),
                panel_y + panel_height + (panel_padding * 2),
            ],
            outline=(220, 220, 220, 255),
            width=2,
        )

        gt_display = self._fit_image_to_box(gt_image, panel_width, panel_height, resample)
        rendered_display = self._fit_image_to_box(
            rendered_image,
            panel_width,
            panel_height,
            resample,
        )

        gt_offset_x = gt_x + (panel_width - gt_display.width) // 2
        gt_offset_y = image_y + (panel_height - gt_display.height) // 2
        rendered_offset_x = rendered_x + (panel_width - rendered_display.width) // 2
        rendered_offset_y = image_y + (panel_height - rendered_display.height) // 2

        canvas.paste(gt_display, (gt_offset_x, gt_offset_y), gt_display)
        canvas.paste(rendered_display, (rendered_offset_x, rendered_offset_y), rendered_display)

        gt_title = "GT"
        generated_title = "Generated"
        gt_title_box = draw.textbbox((0, 0), gt_title, font=font)
        generated_title_box = draw.textbbox((0, 0), generated_title, font=font)
        gt_title_x = gt_panel_x + panel_padding + max(
            (panel_width - (gt_title_box[2] - gt_title_box[0])) // 2,
            0,
        )
        generated_title_x = rendered_x + max(
            (panel_width - (generated_title_box[2] - generated_title_box[0])) // 2,
            0,
        )
        title_y = margin + max((title_height - (gt_title_box[3] - gt_title_box[1])) // 2, 0)

        draw.text((gt_title_x, title_y), gt_title, fill=(0, 0, 0, 255), font=font)
        draw.text(
            (generated_title_x, title_y),
            generated_title,
            fill=(0, 0, 0, 255),
            font=font,
        )

        canvas.convert("RGB").save(comparison_image_path)

    def _fit_image_to_box(
        self,
        image: Image.Image,
        box_width: int,
        box_height: int,
        resample: int,
    ) -> Image.Image:
        """Resize an image to fit inside a target box while preserving aspect ratio."""
        scale = min(box_width / image.width, box_height / image.height)
        new_width = max(1, int(round(image.width * scale)))
        new_height = max(1, int(round(image.height * scale)))
        return image.resize((new_width, new_height), resample=resample)

    def _build_wrapper_script(self) -> str:
        """Return the inline wrapper used to execute generated chart code safely."""
        return """
import glob
import os
import runpy
import shutil
import sys

code_path, rendered_path, output_dir = sys.argv[1:4]
os.environ.setdefault("MPLBACKEND", "Agg")
before_pngs = set(glob.glob(os.path.join(output_dir, "*.png")))
runpy.run_path(code_path, run_name="__main__")

saved = False
try:
    import matplotlib.pyplot as plt
    if plt.get_fignums():
        plt.gcf().savefig(rendered_path, bbox_inches="tight")
        saved = True
except Exception:
    pass

if not saved:
    after_pngs = sorted(
        set(glob.glob(os.path.join(output_dir, "*.png"))) - before_pngs
    )
    candidates = [path for path in after_pngs if os.path.abspath(path) != os.path.abspath(rendered_path)]
    if not candidates:
        candidates = [
            path
            for path in sorted(glob.glob(os.path.join(output_dir, "*.png")))
            if os.path.abspath(path) != os.path.abspath(rendered_path)
        ]
    if candidates:
        shutil.copyfile(candidates[-1], rendered_path)
        saved = True

if not saved:
    raise SystemExit("No rendered PNG was produced by generated code.")
"""
