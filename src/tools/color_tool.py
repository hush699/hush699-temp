"""Local mask-color extraction tool."""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from src.execution.logging_utils import get_logger, log_kv


class ColorTool:
    """Extract dominant and mean color from a masked region."""

    def __init__(self) -> None:
        """Initialize tool logger."""
        self.logger = get_logger(__name__)

    def run(
        self,
        image_path: str,
        mask_path: str,
        mode: str = "distribution_ratio",
        top_k: int = 10,
        quantize: bool = False,
        quantize_bin_size: int = 16,
    ) -> dict[str, Any]:
        """Compute masked-region color summary and return structured output."""
        image = np.array(Image.open(image_path).convert("RGB"))
        mask = np.array(Image.open(mask_path).convert("L"))
        selected = image[mask > 0]
        sample_pixel_count = int(selected.shape[0])
        unique_color_count = 0
        color_distribution_hex: list[dict[str, Any]] = []
        quantize_enabled = bool(quantize) or "quantized" in mode.lower()
        bin_size = max(2, min(128, int(quantize_bin_size)))
        if sample_pixel_count > 0:
            if quantize_enabled:
                # Bucket colors to reduce anti-aliased near-duplicates before ratio computation.
                quantized = (selected.astype(np.int32) // bin_size) * bin_size + (bin_size // 2)
                selected = np.clip(quantized, 0, 255).astype(np.uint8)
            unique, counts = np.unique(selected, axis=0, return_counts=True)
            unique_color_count = int(unique.shape[0])
            order = np.argsort(-counts)
            limit = max(1, int(top_k))
            for idx in order[:limit]:
                rgb = [int(value) for value in unique[int(idx)].tolist()]
                pixel_count = int(counts[int(idx)])
                ratio = float(pixel_count / sample_pixel_count)
                color_distribution_hex.append(
                    {
                        "hex": self._rgb_to_hex(rgb),
                        "ratio": ratio,
                    }
                )
        result = {
            "image_path": image_path,
            "mask_path": mask_path,
            "mode": mode,
            "sample_pixel_count": sample_pixel_count,
            "quantization_enabled": quantize_enabled,
            "quantize_bin_size": bin_size,
            "unique_color_count": unique_color_count,
            "color_distribution_hex": color_distribution_hex,
        }
        log_kv(
            self.logger,
            "color_tool_completed",
            image_path=image_path,
            mask_path=mask_path,
        )
        return result

    def run_dual(
        self,
        image_path: str,
        mask_path: str,
        top_k: int = 40,
        quantize_bin_size: int = 16,
    ) -> dict[str, Any]:
        """Run raw + quantized extraction and return merged color candidates."""
        raw_result = self.run(
            image_path=image_path,
            mask_path=mask_path,
            mode="distribution_ratio",
            top_k=top_k,
            quantize=False,
            quantize_bin_size=quantize_bin_size,
        )
        quantized_result = self.run(
            image_path=image_path,
            mask_path=mask_path,
            mode="distribution_ratio_quantized",
            top_k=top_k,
            quantize=True,
            quantize_bin_size=quantize_bin_size,
        )

        merged: dict[str, dict[str, Any]] = {}
        for source_name, source_payload in (
            ("distribution_ratio", raw_result),
            ("distribution_ratio_quantized", quantized_result),
        ):
            distribution = source_payload.get("color_distribution_hex", [])
            if not isinstance(distribution, list):
                continue
            for item in distribution:
                if not isinstance(item, dict):
                    continue
                hex_value = str(item.get("hex", "")).strip().upper()
                if not hex_value:
                    continue
                ratio_raw = item.get("ratio", 0.0)
                try:
                    ratio = float(ratio_raw)
                except (TypeError, ValueError):
                    ratio = 0.0
                record = merged.setdefault(
                    hex_value,
                    {
                        "hex": hex_value,
                        "ratio_raw": 0.0,
                        "ratio_quantized": 0.0,
                        "score": 0.0,
                        "support_methods": [],
                    },
                )
                if source_name == "distribution_ratio":
                    record["ratio_raw"] = max(float(record.get("ratio_raw", 0.0)), ratio)
                else:
                    record["ratio_quantized"] = max(float(record.get("ratio_quantized", 0.0)), ratio)
                support = record.get("support_methods", [])
                if not isinstance(support, list):
                    support = []
                if source_name not in support:
                    support.append(source_name)
                record["support_methods"] = support
                record["score"] = max(
                    float(record.get("score", 0.0)),
                    float(record.get("ratio_raw", 0.0)),
                    float(record.get("ratio_quantized", 0.0)),
                )

        color_candidates = sorted(
            merged.values(),
            key=lambda item: float(item.get("score", 0.0)),
            reverse=True,
        )
        sample_pixel_count = int(
            max(
                int(raw_result.get("sample_pixel_count", 0)),
                int(quantized_result.get("sample_pixel_count", 0)),
            )
        )
        result = {
            "image_path": image_path,
            "mask_path": mask_path,
            "mode": "dual_distribution",
            "sample_pixel_count": sample_pixel_count,
            "quantization_enabled": True,
            "quantize_bin_size": int(quantize_bin_size),
            "unique_color_count": int(len(color_candidates)),
            "color_candidates": color_candidates,
            "color_distribution_hex": [
                {
                    "hex": str(item.get("hex", "")),
                    "ratio": float(item.get("score", 0.0)),
                }
                for item in color_candidates
            ],
            "extraction_methods": {
                "distribution_ratio": raw_result,
                "distribution_ratio_quantized": quantized_result,
            },
        }
        log_kv(
            self.logger,
            "color_tool_dual_completed",
            image_path=image_path,
            mask_path=mask_path,
            candidate_count=len(color_candidates),
        )
        return result

    @staticmethod
    def _rgb_to_hex(rgb: list[int]) -> str:
        """Convert RGB triplet into upper-case hex color string."""
        r, g, b = rgb
        return f"#{r:02X}{g:02X}{b:02X}"
