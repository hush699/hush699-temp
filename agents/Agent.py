from abc import ABC, abstractmethod
from .utils import *
import os

import warnings
warnings.filterwarnings("ignore")
from PIL import Image

class Agent(ABC):
  def __init__(self, name, model_name, **kwargs):
    self.name = name
    self.model_name = model_name
    self.config = kwargs
    if name == "EvaluationAgent" or name == "VerificationAgent":
      self.model = None
    else:
      self.model = self._load_model(model_name)
    print(f"{name} loaded.")
    
    
  def _load_model(self, model_name):
    import os
    from openai import OpenAI
    import dotenv

    os.environ["CUDA_VISIBLE_DEVICES"] = self.config.get("cuda_device", "0")
    if self.config.get("disable_proxy", True):
      os.environ["http_proxy"] = ""
      os.environ["https_proxy"] = ""
      os.environ["HTTP_PROXY"] = ""
      os.environ["HTTPS_PROXY"] = ""
      os.environ["NO_PROXY"] = "*"
      os.environ["no_proxy"] = "*"

    if self._uses_openai_compatible_endpoint(model_name):
      dotenv.load_dotenv()
      api_key_env = self.config.get("api_key_env")
      api_base = self.config.get("api_base")

      # Unified priority: explicit overrides > CHARTCRAFT_* > legacy env vars.
      if api_key_env:
        api_key = os.getenv(api_key_env)
      else:
        api_key = (
          os.getenv("CHARTCRAFT_MODEL_API_KEY")
          or os.getenv("OPENAI_API_KEY")
          or os.getenv("DASHSCOPE_API_KEY")
        )

      base_url = (
        api_base
        or os.getenv("CHARTCRAFT_MODEL_BASE_URL")
        or os.getenv("DASHSCOPE_BASE_URL")
        or "https://dashscope.aliyuncs.com/compatible-mode/v1"
      )
      client = OpenAI(api_key=api_key, base_url=base_url)
      return client
    
    elif model_name == "llama3_2":
      import torch
      from transformers import MllamaForConditionalGeneration, AutoProcessor
      model_id = "meta-llama/Llama-3.2-11B-Vision-Instruct"
      model = MllamaForConditionalGeneration.from_pretrained(
      model_id,
        torch_dtype=torch.bfloat16,
        device_map="auto",
      )
      processor = AutoProcessor.from_pretrained(model_id)
      return model, processor
    else:
      return None
    
  def _openai_compatible_model_names(self):
    """Return legacy model names known to work with OpenAI-compatible APIs.

    The runtime no longer restricts OpenAI-compatible calls to this list. It is
    kept for compatibility with older callers that may inspect known defaults.
    """
    return {
      "gpt-4o-2024-11-20",
      "gpt-4o",
      "qwen3.5-27b",
      "qwen3.5-plus",
      "qwen-vl-plus",
      "qwen-vl-max",
      "qwen2.5-vl-72b-instruct",
    }

  def _uses_openai_compatible_endpoint(self, model_name):
    """Decide whether a model should use the configured compatible API.

    ChartCraft controls hosted model selection through environment variables,
    so vendored agents should not hard-code an allowlist of remote model names.
    Local special-case models can still opt out here.
    """
    return model_name != "llama3_2"

  def _resolve_temperature(self, override=None):
    if override is not None:
      return override
    return self.config.get("temperature", 0.7)

  def _guess_mime_type(self, image_path):
    ext = os.path.splitext(image_path)[1].lower()
    if ext == ".png":
      return "image/png"
    if ext in {".jpg", ".jpeg"}:
      return "image/jpeg"
    if ext == ".webp":
      return "image/webp"
    return "image/jpeg"

  def t2t_generate(self, user_prompt, system_prompt="You are a helpful assistant.", temperature=None):
    
    model_name = self.model_name
    
    if self._uses_openai_compatible_endpoint(model_name):
      model = self.model
      response = model.chat.completions.create(
          model=model_name,
          messages=[
              {"role": "system", "content": system_prompt},
              {"role": "user", "content": user_prompt}
          ],
          temperature=self._resolve_temperature(temperature)
      )
      return response.choices[0].message.content.strip()
    
    elif model_name == "llama3_2":
      model, processor = self.model
      messages = [
          {"role": "system", "content": system_prompt},
          {"role": "user", "content": [
              {"type": "text", "text": user_prompt}
          ]}
      ]
      input_text = processor.apply_chat_template(messages, add_generation_prompt=True)
      inputs = processor(
          None,
          input_text,
          add_special_tokens=False,
          return_tensors="pt"
          ).to(model.device)

      output = model.generate(**inputs, max_new_tokens=1000)
      response = processor.decode(output[:, inputs["input_ids"].shape[-1]:][0], skip_special_tokens=True)
      return response.strip()
    else:
      return None
      
  def v2t_generate(self, user_prompt, image_path, system_prompt="You are a helpful assistant.", temperature=None):
      import base64
      
      with open(image_path, "rb") as image_file:
        image_url = base64.b64encode(image_file.read()).decode('utf-8')
      mime_type = self._guess_mime_type(image_path)
      model_name = self.model_name
      
      if self._uses_openai_compatible_endpoint(model_name):
        model = self.model
        response = model.chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": [
                      {"type": "text",
                       "text": user_prompt},
                      {
                          "type": "image_url",
                          "image_url": {
                              "url": f"data:{mime_type};base64,{image_url}", },
                      },
                  ]},
            ],
            temperature=self._resolve_temperature(temperature)
        )
        return response.choices[0].message.content.strip()
      elif model_name == "llama3_2":
        model, processor = self.model
        messages = [
          {"role": "system", "content": system_prompt},
          {"role": "user", "content": [
              {"type": "image"},
              {"type": "text", "text": user_prompt}
          ]}
        ]
        input_img = Image.open(image_path)
        input_text = processor.apply_chat_template(messages, add_generation_prompt=True)
        inputs = processor(
            input_img,
            input_text,
            add_special_tokens=False,
            return_tensors="pt"
        ).to(model.device)
        output = model.generate(**inputs, max_new_tokens=1000)
        response = processor.decode(output[:, inputs["input_ids"].shape[-1]:][0], skip_special_tokens=True)
        return response.strip()
      return None

  def multi_image_v2t_generate(self, user_prompt, image_paths, system_prompt="You are a helpful assistant.", temperature=None):
      import base64

      model_name = self.model_name
      if not isinstance(image_paths, list) or len(image_paths) == 0:
          raise ValueError("image_paths must be a non-empty list")

      if self._uses_openai_compatible_endpoint(model_name):
          content = [{"type": "text", "text": user_prompt}]
          for image_path in image_paths:
              with open(image_path, "rb") as image_file:
                  image_url = base64.b64encode(image_file.read()).decode("utf-8")
              mime_type = self._guess_mime_type(image_path)
              content.append(
                  {
                      "type": "image_url",
                      "image_url": {
                          "url": f"data:{mime_type};base64,{image_url}",
                      },
                  }
              )

          response = self.model.chat.completions.create(
              model=model_name,
              messages=[
                  {"role": "system", "content": system_prompt},
                  {"role": "user", "content": content},
              ],
              temperature=self._resolve_temperature(temperature),
          )
          return response.choices[0].message.content.strip()

      raise NotImplementedError(f"multi-image generation is not implemented for model {model_name}")
  
  @abstractmethod
  def act(self, *args, **kwargs):
    pass
