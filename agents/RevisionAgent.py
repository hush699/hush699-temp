from .Agent import *
from .utils import *
import json

__init__ = """"""

class RevisionAgent(Agent):
  def __init__(self, model, **kwargs):
    super().__init__("RevisionAgent", model, **kwargs)
    
  def get_agent_info(self):
    info = """This agent is responsible for revising the generated code.
    The input of this agent is
    - generated_code: the generated code
    - output_path: a path to the output directory
    - output_prefix: a prefix for the output files
    - output_suffix: a suffix for the output files
    The output of this agent is
    - prompt: the prompt for the revision
    - raw_response: the raw response from the model
    - revised_code: the revised code
    - revised_code_path: the path to the revised code
    - revised_img_path: a path to the image that the revised code generates
    - revised_pdf_path: a path to the pdf that the revised code generates
    """
    for line in info.split("\n"):
      print("|", line)
    return info
    
  def revision_prompt_assembler(self, code, judge_json=None, execution_status="success", traceback_or_none="None"):
    if judge_json is None:
      from agents.prompts.revision_prompt import code_revision_prompt
      return code_revision_prompt.format(code=code), "You are a helpful assistant."

    from agents.prompts.mm_repair_prompt import repair_system_prompt, repair_user_prompt
    prompt = repair_user_prompt.format(
      code=code,
      execution_status=execution_status,
      traceback_or_none=traceback_or_none,
      judge_json=json.dumps(judge_json, indent=2),
    )
    return prompt, repair_system_prompt
  
  def act(self, groundtruth_img_path, generated_code, output_path, output_prefix, output_suffix, judge_json=None, execution_status="success", traceback_or_none="None"):
    prompt, system_prompt = self.revision_prompt_assembler(
      generated_code,
      judge_json=judge_json,
      execution_status=execution_status,
      traceback_or_none=traceback_or_none,
    )
    temperature = self.config.get("repair_temperature") if judge_json is not None else None
    raw_response = self.t2t_generate(prompt, system_prompt=system_prompt, temperature=temperature)
    
    if "```python" in raw_response:
      revised_code = raw_response.split("```python")[1].split("```")[0].strip()
    elif "```" in raw_response:
      revised_code = raw_response.split("```")[1].split("```")[0].strip()
    else:
      revised_code = raw_response.strip()
    output_name = output_prefix + "_" + output_suffix
    revised_code_path = os.path.abspath(output_path + output_name + ".py")
    revised_img_path = os.path.abspath(output_path + output_name + ".png")
    revised_pdf_path = os.path.abspath(output_path + output_name + ".pdf")
    
    lines = revised_code.split("\n")
    lines_tb_removed = []
    for i, line in enumerate(lines):
        if "TODO" in line:
            lines_tb_removed.append(i)
    for i in sorted(lines_tb_removed, reverse=True):
        lines.pop(i)
    revised_code = "\n".join(lines)
        
    run_code_generate(revised_code, revised_code_path.split(".")[0])
    revised_combined_image_path = os.path.abspath(output_path + output_name + "_comparison.png")
    combine_images(groundtruth_img_path, revised_img_path, revised_combined_image_path)
        
    return prompt, raw_response, revised_code, revised_code_path, revised_img_path, revised_pdf_path, revised_combined_image_path
  
  
