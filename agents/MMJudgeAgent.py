from .Agent import *
from .mm_judge_utils import normalize_judge_output
import json


__init__ = """"""


class MMJudgeAgent(Agent):
  def __init__(self, model, **kwargs):
    super().__init__("MMJudgeAgent", model, **kwargs)

  def _build_objective_evidence_block(self, objective_evidence_json=None):
    if objective_evidence_json is None:
      return ""

    if isinstance(objective_evidence_json, str):
      stripped = objective_evidence_json.strip()
      if stripped == "":
        return ""
      try:
        parsed = json.loads(stripped)
      except Exception:
        parsed = stripped
    else:
      parsed = objective_evidence_json

    try:
      serialized = json.dumps(parsed, ensure_ascii=False, indent=2)
    except Exception:
      serialized = str(parsed)

    try:
      max_chars = int(self.config.get("objective_evidence_max_chars", 30000))
    except Exception:
      max_chars = 30000

    if max_chars > 0 and len(serialized) > max_chars:
      serialized = serialized[:max_chars] + "\n... [truncated objective evidence JSON]"

    return (
      "\n\nObjective evidence JSON (high-confidence, machine-derived facts):\n"
      + serialized
      + "\n\nEvidence grounding requirements:\n"
      + "- Use visible image evidence as primary; use objective evidence JSON as secondary support.\n"
      + "- If objective evidence conflicts with visible image evidence, trust visible image evidence.\n"
      + "- Every failed dimension must include concrete facts (numbers/text/coordinates/key names), not generic statements.\n"
      + "- When citing objective evidence, include exact key paths and values, for example: `axes.x.tick_values=[0,2,4]`.\n"
      + "- If objective evidence does not support a claim, write `No supporting entry in objective evidence JSON` and then rely on visible image evidence.\n"
      + "- Keep evidence concise but directly actionable for code editing.\n"
    )

  def judge_prompt_assembler(self, objective_evidence_json=None):
    from agents.prompts.mm_judge_prompt import judge_system_prompt, judge_user_prompt
    objective_evidence_block = self._build_objective_evidence_block(objective_evidence_json)
    return judge_system_prompt, judge_user_prompt + objective_evidence_block

  def act(self, reference_image_path, generated_image_path, objective_evidence_json=None):
    system_prompt, user_prompt = self.judge_prompt_assembler(objective_evidence_json=objective_evidence_json)
    raw_response = self.multi_image_v2t_generate(
        user_prompt,
        [reference_image_path, generated_image_path],
        system_prompt=system_prompt,
        temperature=self.config.get("judge_temperature", 0.0),
    )
    normalized = normalize_judge_output(
        raw_response,
        max_targets=int(self.config.get("max_repair_targets_per_round", 2)),
        validate_decision=bool(self.config.get("judge_validate_decision", True)),
    )

    if (
        self.config.get("judge_retry_on_bad_json", True)
        and normalized["global_summary"] == ""
        and normalized["repair_targets"] == []
        and all(
            normalized["dimensions"][key]["severity"] == 0
            for key in normalized["dimensions"]
        )
    ):
        retry_prompt = user_prompt + "\n\nReturn valid JSON only."
        raw_response = self.multi_image_v2t_generate(
            retry_prompt,
            [reference_image_path, generated_image_path],
            system_prompt=system_prompt,
            temperature=self.config.get("judge_temperature", 0.0),
        )
        normalized = normalize_judge_output(
            raw_response,
            max_targets=int(self.config.get("max_repair_targets_per_round", 2)),
            validate_decision=bool(self.config.get("judge_validate_decision", True)),
        )

    return system_prompt, user_prompt, raw_response, normalized
