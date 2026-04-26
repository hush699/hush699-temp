import json


DIMENSIONS = [
    "data_encoding",
    "axis_scaling",
    "component_positioning",
    "text_occlusion",
    "color_consistency",
    "visual_style",
    "aspect_ratio",
]

HARD_PRIORITY_ORDER = {
    "data_encoding": 0,
    "axis_scaling": 1,
    "text_occlusion": 2,
    "component_positioning": 3,
    "color_consistency": 4,
    "visual_style": 5,
    "aspect_ratio": 6,
}

DEFAULT_DIMENSION_ENTRY = {
    "status": "pass",
    "severity": 0,
    "reason": "",
    "evidence": "",
    "suggestion": "",
    "visual_evidence": "",
    "objective_evidence_used": [],
    "evidence_consistency": "insufficient",
    "confidence": 0.5,
}


def _safe_text(value):
    if value is None:
        return ""
    return str(value).strip()


def _safe_status(value):
    value = _safe_text(value).lower()
    if value in {"pass", "fail"}:
        return value
    return "pass"


def _safe_severity(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(3, value))


def _safe_confidence(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0.5
    return max(0.0, min(1.0, value))


def _safe_consistency(value):
    value = _safe_text(value).lower()
    if value in {"consistent", "conflict", "insufficient"}:
        return value
    return "insufficient"


def _safe_key_path_list(value):
    if isinstance(value, list):
        out = []
        for item in value:
            text = _safe_text(item)
            if text:
                out.append(text)
        return out
    text = _safe_text(value)
    return [text] if text else []


def extract_json_candidate(raw_text):
    raw_text = _safe_text(raw_text)
    if not raw_text:
        return "{}"
    start = raw_text.find("{")
    end = raw_text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return "{}"
    return raw_text[start:end + 1]


def parse_judge_output(raw_or_dict):
    if isinstance(raw_or_dict, dict):
        return raw_or_dict

    candidate = extract_json_candidate(raw_or_dict)
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return {}


def _extract_diagnosis_payload(parsed):
    if not isinstance(parsed, dict):
        return {}
    # Some judge models wrap the seven-dimension diagnosis under a top-level
    # "diagnosis" object instead of returning the dimensions directly.
    diagnosis = parsed.get("diagnosis")
    if isinstance(diagnosis, dict):
        return diagnosis
    # Some models return the dimension map under "evaluation".
    evaluation = parsed.get("evaluation")
    if isinstance(evaluation, dict):
        return evaluation
    return parsed


def normalize_dimension_entry(entry):
    normalized = dict(DEFAULT_DIMENSION_ENTRY)
    if isinstance(entry, dict):
        normalized["status"] = _safe_status(entry.get("status"))
        normalized["severity"] = _safe_severity(entry.get("severity"))
        normalized["reason"] = _safe_text(entry.get("reason"))
        normalized["evidence"] = _safe_text(entry.get("evidence"))
        normalized["suggestion"] = _safe_text(entry.get("suggestion"))
        normalized["visual_evidence"] = _safe_text(entry.get("visual_evidence"))
        normalized["objective_evidence_used"] = _safe_key_path_list(entry.get("objective_evidence_used"))
        normalized["evidence_consistency"] = _safe_consistency(entry.get("evidence_consistency"))
        normalized["confidence"] = _safe_confidence(entry.get("confidence"))

    if normalized["severity"] > 0 and normalized["status"] != "fail":
        normalized["status"] = "fail"
    if normalized["severity"] == 0 and normalized["status"] == "fail":
        normalized["severity"] = 1
    return normalized


def compute_decision_from_severity(diagnosis):
    dimensions = diagnosis.get("dimensions", {})
    severities = {
        key: _safe_severity(dimensions.get(key, {}).get("severity", 0))
        for key in DIMENSIONS
    }

    severe_issue = any(value == 3 for value in severities.values())
    high_issue_count = sum(1 for value in severities.values() if value >= 2)
    if (
        severe_issue
        or severities["data_encoding"] >= 2
        or severities["axis_scaling"] >= 2
        or severities["text_occlusion"] >= 2
        or high_issue_count >= 2
    ):
        return "reject"
    return "accept"


def select_repair_targets(diagnosis, max_targets=2):
    dimensions = diagnosis.get("dimensions", {})
    failed_dimensions = []
    for key in DIMENSIONS:
        entry = dimensions.get(key, DEFAULT_DIMENSION_ENTRY)
        status = _safe_status(entry.get("status"))
        severity = _safe_severity(entry.get("severity"))
        consistency = _safe_consistency(entry.get("evidence_consistency"))
        confidence = _safe_confidence(entry.get("confidence"))
        visual_evidence = _safe_text(entry.get("visual_evidence"))
        if status == "fail" or severity > 0:
            # Dual-lane gate:
            # 1) Cross-validated lane: consistent evidence + medium/high confidence.
            # 2) Visual-dominant lane: objective evidence insufficient but mismatch is severe and obvious.
            eligible_cross = severity >= 2 and confidence >= 0.75 and consistency == "consistent"
            eligible_visual = (
                severity >= 3
                and confidence >= 0.80
                and consistency == "insufficient"
                and visual_evidence != ""
            )
            eligible = eligible_cross or eligible_visual
            if not eligible:
                continue
            failed_dimensions.append(
                {
                    "dimension": key,
                    "severity": severity,
                    "confidence": confidence,
                    "evidence_consistency": consistency,
                    "instruction": _safe_text(entry.get("suggestion"))
                    or _safe_text(entry.get("reason"))
                    or f"Fix the {key.replace('_', ' ')} issue.",
                }
            )

    failed_dimensions.sort(
        key=lambda item: (-item["severity"], HARD_PRIORITY_ORDER[item["dimension"]])
    )

    repair_targets = []
    for idx, item in enumerate(failed_dimensions[:max_targets], start=1):
        repair_targets.append(
            {
                "dimension": item["dimension"],
                "priority": idx,
                "instruction": item["instruction"],
            }
        )
    return repair_targets


def normalize_judge_output(raw_or_dict, max_targets=2, validate_decision=True):
    parsed = parse_judge_output(raw_or_dict)
    diagnosis_payload = _extract_diagnosis_payload(parsed)
    normalized = {
        "overall_decision": "accept",
        "global_summary": "",
        "repair_targets": [],
        "dimensions": {},
    }

    if isinstance(parsed, dict):
        normalized["global_summary"] = _safe_text(parsed.get("global_summary"))

    parsed_dimensions = {}
    if isinstance(diagnosis_payload, dict):
        raw_dimensions = diagnosis_payload.get("dimensions")

        if isinstance(raw_dimensions, dict):
            parsed_dimensions = raw_dimensions

        elif isinstance(raw_dimensions, list):
            # Support judge outputs of the form:
            # "dimensions": [{"name": "data_encoding", ...}, ...]
            for item in raw_dimensions:
                if not isinstance(item, dict):
                    continue
                name = _safe_text(item.get("name"))
                if name in DIMENSIONS:
                    parsed_dimensions[name] = item

        else:
            # Support flat top-level form:
            # {"data_encoding": {...}, "axis_scaling": {...}, ...}
            parsed_dimensions = {
                key: diagnosis_payload.get(key, {})
                for key in DIMENSIONS
                if isinstance(diagnosis_payload.get(key), dict)
            }

    for key in DIMENSIONS:
        normalized["dimensions"][key] = normalize_dimension_entry(parsed_dimensions.get(key, {}))

    normalized["repair_targets"] = select_repair_targets(
        {"dimensions": normalized["dimensions"]},
        max_targets=max_targets,
    )

    if isinstance(parsed, dict):
        raw_targets = parsed.get("repair_targets", [])
        if isinstance(raw_targets, list) and raw_targets:
            candidate = []
            for idx, item in enumerate(raw_targets[:max_targets], start=1):
                if isinstance(item, str):
                    dimension = _safe_text(item)
                    instruction = (
                        normalized["dimensions"].get(dimension, {}).get("suggestion")
                        or normalized["dimensions"].get(dimension, {}).get("reason")
                        or f"Fix the {dimension.replace('_', ' ')} issue."
                    )
                elif isinstance(item, dict):
                    dimension = _safe_text(item.get("dimension"))
                    instruction = (
                        _safe_text(item.get("instruction"))
                        or _safe_text(item.get("description"))
                        or normalized["dimensions"].get(dimension, {}).get("suggestion")
                        or normalized["dimensions"].get(dimension, {}).get("reason")
                    )
                else:
                    continue

                if dimension not in DIMENSIONS:
                    continue

                dim_entry = normalized["dimensions"].get(dimension, DEFAULT_DIMENSION_ENTRY)
                dim_severity = _safe_severity(dim_entry.get("severity"))
                dim_confidence = _safe_confidence(dim_entry.get("confidence"))
                dim_consistency = _safe_consistency(dim_entry.get("evidence_consistency"))
                dim_visual_evidence = _safe_text(dim_entry.get("visual_evidence"))
                dim_eligible_cross = (
                    dim_severity >= 2
                    and dim_confidence >= 0.75
                    and dim_consistency == "consistent"
                )
                dim_eligible_visual = (
                    dim_severity >= 3
                    and dim_confidence >= 0.80
                    and dim_consistency == "insufficient"
                    and dim_visual_evidence != ""
                )
                if not (dim_eligible_cross or dim_eligible_visual):
                    continue

                candidate.append(
                    {
                        "dimension": dimension,
                        "priority": idx,
                        "instruction": instruction
                        or f"Fix the {dimension.replace('_', ' ')} issue.",
                    }
                )

            if candidate:
                candidate.sort(
                    key=lambda item: (
                        -normalized["dimensions"][item["dimension"]]["severity"],
                        HARD_PRIORITY_ORDER[item["dimension"]],
                    )
                )
                normalized["repair_targets"] = [
                    {
                        "dimension": item["dimension"],
                        "priority": idx,
                        "instruction": item["instruction"],
                    }
                    for idx, item in enumerate(candidate[:max_targets], start=1)
                ]

    recomputed_decision = compute_decision_from_severity(normalized)
    raw_decision = ""
    if isinstance(parsed, dict):
        raw_decision = _safe_text(parsed.get("overall_decision")) or _safe_text(parsed.get("decision"))

    if raw_decision in {"accept", "reject"} and not validate_decision:
        normalized["overall_decision"] = raw_decision
        normalized["decision_source"] = "model"
    else:
        normalized["overall_decision"] = recomputed_decision
        normalized["decision_source"] = "recomputed"

    if not normalized["global_summary"]:
        normalized["global_summary"] = (
            "The generated chart is broadly correct with only minor issues."
            if normalized["overall_decision"] == "accept"
            else "The generated chart still has visible issues that should be repaired."
        )

    return normalized
