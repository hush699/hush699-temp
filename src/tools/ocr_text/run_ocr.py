"""Run OCR on bbox detections and export enriched JSON in-repo."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parents[3]
TMP_DIR = PROJECT_ROOT / ".tmp"
CACHE_ROOT = PROJECT_ROOT / ".cache" / "ocr"
EASYOCR_DIR = CACHE_ROOT / "easyocr"
TORCH_DIR = CACHE_ROOT / "torch"

for path in (TMP_DIR, CACHE_ROOT, EASYOCR_DIR, TORCH_DIR):
    path.mkdir(parents=True, exist_ok=True)

os.environ["TMP"] = str(TMP_DIR)
os.environ["TEMP"] = str(TMP_DIR)
os.environ["TMPDIR"] = str(TMP_DIR)
os.environ["TORCH_HOME"] = str(TORCH_DIR)
os.environ["EASYOCR_MODULE_PATH"] = str(EASYOCR_DIR)
os.environ["TORCHINDUCTOR_CACHE_DIR"] = str(TORCH_DIR / "inductor")

import easyocr  # noqa: E402


VERTICAL_LABELS = {"y_title", "ylabel"}
ROTATIONS_BY_LABEL = {
    "y_title": [0, 90, 270],
    "ylabel": [0, 90, 270],
}


def parse_args() -> argparse.Namespace:
    """Parse CLI args for OCR enrichment."""
    parser = argparse.ArgumentParser(
        description="Run OCR on chart-element bounding boxes and export enriched JSON."
    )
    parser.add_argument("--image", required=True, help="Path to the source image.")
    parser.add_argument(
        "--detections-json",
        required=True,
        help="Path to bbox detection JSON.",
    )
    parser.add_argument(
        "--output-json",
        required=True,
        help="Path to save OCR-enriched JSON.",
    )
    parser.add_argument(
        "--save-crops-dir",
        default="",
        help="Optional directory for saving cropped image patches.",
    )
    parser.add_argument(
        "--languages",
        nargs="+",
        default=["en"],
        help="EasyOCR language list.",
    )
    parser.add_argument(
        "--expand",
        type=float,
        default=0.01,
        help="Extra normalized padding added around each bbox.",
    )
    parser.add_argument(
        "--min-text-confidence",
        type=float,
        default=0.0,
        help="Minimum average OCR confidence to keep text; lower scores become empty strings.",
    )
    return parser.parse_args()


def load_json(path: Path) -> dict[str, Any]:
    """Load one JSON object from file."""
    return json.loads(path.read_text(encoding="utf-8"))


def denormalize_box(
    box: list[float],
    width: int,
    height: int,
    expand: float,
) -> tuple[int, int, int, int]:
    """Convert normalized xyxy bbox to clipped pixel box with optional expansion."""
    x0, y0, x1, y1 = box
    x_pad = (x1 - x0) * expand + expand
    y_pad = (y1 - y0) * expand + expand
    x0 = max(0.0, x0 - x_pad)
    y0 = max(0.0, y0 - y_pad)
    x1 = min(1.0, x1 + x_pad)
    y1 = min(1.0, y1 + y_pad)
    left = max(0, min(width - 1, int(round(x0 * width))))
    top = max(0, min(height - 1, int(round(y0 * height))))
    right = max(left + 1, min(width, int(round(x1 * width))))
    bottom = max(top + 1, min(height, int(round(y1 * height))))
    return left, top, right, bottom


def crop_image(
    image: Image.Image,
    box: list[float],
    expand: float,
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Crop one bbox region from source image."""
    width, height = image.size
    pixel_box = denormalize_box(box, width, height, expand)
    return image.crop(pixel_box), pixel_box


def rotate_image(image: Image.Image, angle: int) -> Image.Image:
    """Rotate image for OCR retry angles."""
    if angle == 0:
        return image
    return image.rotate(angle, expand=True)


def normalize_text(text: str) -> str:
    """Normalize OCR text into one-line format."""
    return " ".join(text.replace("\n", " ").split())


def run_easyocr(
    reader: easyocr.Reader,
    image: Image.Image,
) -> tuple[str, float, list[dict[str, Any]]]:
    """Run OCR on one image patch and return merged text/confidence/spans."""
    result = reader.readtext(np.array(image), detail=1, paragraph=False)
    if not result:
        return "", 0.0, []

    texts: list[str] = []
    confidences: list[float] = []
    spans: list[dict[str, Any]] = []
    for points, text, confidence in result:
        clean = normalize_text(text)
        if not clean:
            continue
        texts.append(clean)
        confidences.append(float(confidence))
        spans.append(
            {
                "text": clean,
                "confidence": float(confidence),
                "polygon": [[float(x), float(y)] for x, y in points],
            }
        )

    if not texts:
        return "", 0.0, []

    joined = normalize_text(" ".join(texts))
    avg_conf = float(sum(confidences) / len(confidences))
    return joined, avg_conf, spans


def choose_best_ocr(
    reader: easyocr.Reader,
    crop: Image.Image,
    label: str,
) -> dict[str, Any]:
    """Try label-specific rotations and keep best OCR result."""
    best = {
        "text": "",
        "confidence": 0.0,
        "rotation": 0,
        "spans": [],
    }
    rotations = ROTATIONS_BY_LABEL.get(label, [0])
    for angle in rotations:
        candidate_img = rotate_image(crop, angle)
        text, confidence, spans = run_easyocr(reader, candidate_img)
        score = (len(text), confidence)
        best_score = (len(best["text"]), best["confidence"])
        if score > best_score:
            best = {
                "text": text,
                "confidence": confidence,
                "rotation": angle,
                "spans": spans,
            }
    return best


def main() -> None:
    """Run OCR enrichment end-to-end and print summary lines."""
    args = parse_args()
    image_path = Path(args.image).resolve()
    detections_path = Path(args.detections_json).resolve()
    output_path = Path(args.output_json).resolve()
    crops_dir = Path(args.save_crops_dir).resolve() if args.save_crops_dir else None
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if crops_dir:
        crops_dir.mkdir(parents=True, exist_ok=True)

    image = Image.open(image_path).convert("RGB")
    detections_doc = load_json(detections_path)
    detections = detections_doc.get("detections", [])

    reader = easyocr.Reader(args.languages, gpu=False, verbose=False)

    enriched: list[dict[str, Any]] = []
    for idx, detection in enumerate(detections):
        crop, pixel_box = crop_image(image, detection["box"], args.expand)
        label = detection["label"]
        ocr = choose_best_ocr(reader, crop, label)
        if ocr["confidence"] < args.min_text_confidence:
            ocr["text"] = ""

        crop_filename = ""
        if crops_dir:
            crop_filename = f"{idx:03d}_{label}.png"
            crop.save(crops_dir / crop_filename)

        enriched.append(
            {
                "id": idx,
                "label": label,
                "score": detection["score"],
                "box": detection["box"],
                "pixel_box": {
                    "left": pixel_box[0],
                    "top": pixel_box[1],
                    "right": pixel_box[2],
                    "bottom": pixel_box[3],
                },
                "orientation": "vertical" if label in VERTICAL_LABELS else "horizontal",
                "ocr": {
                    "text": ocr["text"],
                    "confidence": ocr["confidence"],
                    "rotation_applied": ocr["rotation"],
                    "spans": ocr["spans"],
                },
                "crop_file": crop_filename,
            }
        )

    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in enriched:
        grouped.setdefault(item["label"], []).append(item)

    output = {
        "image": str(image_path),
        "detections_json": str(detections_path),
        "num_detections": len(enriched),
        "languages": args.languages,
        "items": enriched,
        "grouped_by_label": grouped,
    }
    output_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"Image: {image_path}")
    print(f"Detections: {len(enriched)}")
    print(f"Output JSON: {output_path}")
    if crops_dir:
        print(f"Crops saved to: {crops_dir}")


if __name__ == "__main__":
    main()

