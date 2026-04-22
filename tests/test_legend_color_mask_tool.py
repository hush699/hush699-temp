"""Tests for legend color masking tool behavior."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from src.tools.legend_color_mask_tool import LegendColorMaskTool


class LegendColorMaskToolTest(unittest.TestCase):
    """Validate bbox-scoped target color masking."""

    def test_run_masks_only_target_pixels(self) -> None:
        """Tool should mask target-color pixels and preserve other colors."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "chart.png"
            output_dir = temp_path / "tool_history"

            image = np.full((12, 12, 3), fill_value=240, dtype=np.uint8)
            image[3:9, 3:6, :] = np.array([10, 200, 10], dtype=np.uint8)
            image[3:9, 6:9, :] = np.array([200, 20, 20], dtype=np.uint8)
            Image.fromarray(image).save(image_path)

            tool = LegendColorMaskTool()
            result = tool.run(
                image_path=str(image_path),
                bbox_xyxy_norm=[0.25, 0.25, 0.75, 0.75],
                target_color_rgb=[10, 200, 10],
                output_dir=str(output_dir),
                label="legend_region",
                color_tolerance=20.0,
            )

            masked = np.array(Image.open(result.masked_image_path).convert("RGB"))
            x0, y0, x1, y1 = result.bbox_xyxy_pixel
            roi = masked[y0:y1, x0:x1]
            left_half = roi[:, : (x1 - x0) // 2]
            right_half = roi[:, (x1 - x0) // 2 :]

            self.assertTrue(np.all(left_half == np.array([240, 240, 240], dtype=np.uint8)))
            self.assertTrue(np.all(right_half == np.array([200, 20, 20], dtype=np.uint8)))
            self.assertEqual(result.background_color_rgb, [240, 240, 240])
            self.assertGreaterEqual(result.target_matched_pixel_count, 1)
            self.assertGreater(result.replaced_pixel_count, 0)
            self.assertGreater(result.replaced_pixel_ratio, 0.0)
            self.assertLessEqual(result.replaced_pixel_ratio, 1.0)
            self.assertTrue(Path(result.mask_path).exists())
            self.assertTrue(Path(result.roi_before_path).exists())
            self.assertTrue(Path(result.roi_after_path).exists())
            self.assertTrue(Path(result.masked_image_path).exists())
            self.assertTrue(Path(result.summary_json_path).exists())

    def test_run_respects_explicit_background_color(self) -> None:
        """Tool should use provided background_rgb when explicitly set."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "chart.png"
            output_dir = temp_path / "tool_history"

            image = np.full((8, 8, 3), fill_value=255, dtype=np.uint8)
            image[2:6, 2:6, :] = np.array([120, 10, 10], dtype=np.uint8)
            Image.fromarray(image).save(image_path)

            tool = LegendColorMaskTool()
            result = tool.run(
                image_path=str(image_path),
                bbox_xyxy_norm=[0.25, 0.25, 0.75, 0.75],
                target_color_rgb=[120, 10, 10],
                output_dir=str(output_dir),
                background_rgb=[0, 0, 0],
            )

            masked = np.array(Image.open(result.masked_image_path).convert("RGB"))
            x0, y0, x1, y1 = result.bbox_xyxy_pixel
            roi = masked[y0:y1, x0:x1]
            self.assertTrue(np.all(roi == np.array([0, 0, 0], dtype=np.uint8)))
            self.assertEqual(result.background_color_rgb, [0, 0, 0])

    def test_run_rejects_invalid_bbox(self) -> None:
        """Tool should fail for malformed or out-of-range bbox values."""
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "chart.png"
            Image.new("RGB", (16, 16), color=(255, 255, 255)).save(image_path)
            tool = LegendColorMaskTool()

            with self.assertRaises(ValueError):
                tool.run(
                    image_path=str(image_path),
                    bbox_xyxy_norm=[0.1, 0.2, 0.3],
                    target_color_rgb=[1, 2, 3],
                    output_dir=temp_dir,
                )
            with self.assertRaises(ValueError):
                tool.run(
                    image_path=str(image_path),
                    bbox_xyxy_norm=[-0.1, 0.2, 0.8, 0.9],
                    target_color_rgb=[1, 2, 3],
                    output_dir=temp_dir,
                )

    def test_run_supports_target_color_range_matching(self) -> None:
        """Tool should mask all colors within provided RGB range."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "chart.png"
            output_dir = temp_path / "tool_history"

            image = np.full((10, 10, 3), fill_value=255, dtype=np.uint8)
            image[2:8, 2:4, :] = np.array([80, 90, 210], dtype=np.uint8)
            image[2:8, 4:6, :] = np.array([110, 120, 235], dtype=np.uint8)
            image[2:8, 6:8, :] = np.array([210, 30, 30], dtype=np.uint8)
            Image.fromarray(image).save(image_path)

            tool = LegendColorMaskTool()
            result = tool.run(
                image_path=str(image_path),
                bbox_xyxy_norm=[0.2, 0.2, 0.8, 0.8],
                target_color_rgb=[100, 110, 220],
                target_color_range_rgb={"low": [70, 70, 180], "high": [140, 150, 255]},
                output_dir=str(output_dir),
                background_rgb=[255, 255, 255],
                keep_axis=False,
            )

            masked = np.array(Image.open(result.masked_image_path).convert("RGB"))
            x0, y0, x1, y1 = result.bbox_xyxy_pixel
            roi = masked[y0:y1, x0:x1]
            self.assertTrue(np.all(roi[:, :2] == np.array([255, 255, 255], dtype=np.uint8)))
            self.assertTrue(np.all(roi[:, 2:4] == np.array([255, 255, 255], dtype=np.uint8)))
            self.assertTrue(np.all(roi[:, 4:6] == np.array([210, 30, 30], dtype=np.uint8)))
            self.assertEqual(result.target_color_range_rgb, {"low": [70, 70, 180], "high": [140, 150, 255]})

    def test_run_preserves_axis_like_dark_gray_pixels(self) -> None:
        """Tool should keep dark low-saturation axis-like pixels when keep_axis=True."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "chart.png"
            output_dir = temp_path / "tool_history"

            image = np.full((16, 16, 3), fill_value=255, dtype=np.uint8)
            image[8, 2:14, :] = np.array([30, 30, 30], dtype=np.uint8)
            image[2:14, 4, :] = np.array([35, 35, 35], dtype=np.uint8)
            image[4:12, 8:12, :] = np.array([90, 100, 220], dtype=np.uint8)
            image[4:12, 12:14, :] = np.array([220, 60, 60], dtype=np.uint8)
            Image.fromarray(image).save(image_path)

            tool = LegendColorMaskTool()
            result = tool.run(
                image_path=str(image_path),
                bbox_xyxy_norm=[0.0, 0.0, 1.0, 1.0],
                target_color_rgb=[95, 105, 225],
                color_tolerance=20.0,
                output_dir=str(output_dir),
                background_rgb=[255, 255, 255],
                keep_axis=True,
            )

            masked = np.array(Image.open(result.masked_image_path).convert("RGB"))
            axis_row = masked[8, 2:8]
            self.assertTrue(np.all(axis_row.mean(axis=1) < 60))
            self.assertTrue(np.all((axis_row.max(axis=1) - axis_row.min(axis=1)) <= 10))
            self.assertTrue(np.all(masked[2:14, 4] == np.array([35, 35, 35], dtype=np.uint8)))
            self.assertTrue(np.all(masked[4:12, 12:14] == np.array([220, 60, 60], dtype=np.uint8)))
            self.assertTrue(np.all(masked[4:12, 8:12] == np.array([255, 255, 255], dtype=np.uint8)))
            self.assertEqual(result.axis_preserved_pixel_count, 0)

    def test_run_masks_multiple_exact_colors(self) -> None:
        """Tool should mask multiple exact RGB colors in one run."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "chart.png"
            output_dir = temp_path / "tool_history"

            image = np.full((10, 10, 3), fill_value=255, dtype=np.uint8)
            image[2:8, 2:4, :] = np.array([20, 20, 220], dtype=np.uint8)
            image[2:8, 4:6, :] = np.array([30, 30, 230], dtype=np.uint8)
            image[2:8, 6:8, :] = np.array([220, 20, 20], dtype=np.uint8)
            Image.fromarray(image).save(image_path)

            tool = LegendColorMaskTool()
            result = tool.run(
                image_path=str(image_path),
                bbox_xyxy_norm=[0.2, 0.2, 0.8, 0.8],
                target_color_rgb=[20, 20, 220],
                target_colors_rgb=[[30, 30, 230]],
                output_dir=str(output_dir),
                background_rgb=[255, 255, 255],
                color_tolerance=0.0,
                keep_axis=False,
            )

            masked = np.array(Image.open(result.masked_image_path).convert("RGB"))
            x0, y0, x1, y1 = result.bbox_xyxy_pixel
            roi = masked[y0:y1, x0:x1]
            self.assertTrue(np.all(roi[:, :2] == np.array([255, 255, 255], dtype=np.uint8)))
            self.assertTrue(np.all(roi[:, 2:4] == np.array([255, 255, 255], dtype=np.uint8)))
            self.assertTrue(np.all(roi[:, 4:6] == np.array([220, 20, 20], dtype=np.uint8)))
            self.assertEqual(result.target_colors_rgb, [[20, 20, 220], [30, 30, 230]])

    def test_run_masks_multiple_color_ranges(self) -> None:
        """Tool should mask colors matched by multiple RGB ranges."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "chart.png"
            output_dir = temp_path / "tool_history"

            image = np.full((10, 12, 3), fill_value=255, dtype=np.uint8)
            image[2:8, 2:4, :] = np.array([80, 90, 210], dtype=np.uint8)
            image[2:8, 4:6, :] = np.array([110, 120, 235], dtype=np.uint8)
            image[2:8, 6:8, :] = np.array([220, 60, 60], dtype=np.uint8)
            image[2:8, 8:10, :] = np.array([240, 90, 90], dtype=np.uint8)
            Image.fromarray(image).save(image_path)

            tool = LegendColorMaskTool()
            result = tool.run(
                image_path=str(image_path),
                bbox_xyxy_norm=[2 / 12, 0.2, 10 / 12, 0.8],
                target_color_rgb=None,
                target_color_ranges_rgb=[
                    {"low": [70, 70, 180], "high": [140, 150, 255]},
                    {"low": [210, 40, 40], "high": [255, 110, 110]},
                ],
                output_dir=str(output_dir),
                background_rgb=[255, 255, 255],
                keep_axis=False,
            )

            masked = np.array(Image.open(result.masked_image_path).convert("RGB"))
            x0, y0, x1, y1 = result.bbox_xyxy_pixel
            roi = masked[y0:y1, x0:x1]
            self.assertTrue(np.all(roi[:, :2] == np.array([255, 255, 255], dtype=np.uint8)))
            self.assertTrue(np.all(roi[:, 2:4] == np.array([255, 255, 255], dtype=np.uint8)))
            self.assertTrue(np.all(roi[:, 4:6] == np.array([255, 255, 255], dtype=np.uint8)))
            self.assertTrue(np.all(roi[:, 6:8] == np.array([255, 255, 255], dtype=np.uint8)))
            self.assertEqual(
                result.target_color_ranges_rgb,
                [
                    {"low": [70, 70, 180], "high": [140, 150, 255]},
                    {"low": [210, 40, 40], "high": [255, 110, 110]},
                ],
            )


if __name__ == "__main__":
    unittest.main()
