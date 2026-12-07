# api/config/llm_client.py
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()  # reads .env in project root

api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    raise RuntimeError("GEMINI_API_KEY not set — check your .env file")

# Per-request timeout (CT-4.2). Without one, a call the provider accepts but
# never answers (seen when the model is overloaded) blocks forever: the
# retry/backoff logic only runs on errors. A timeout turns it into an error,
# which the callers already retry or fall back from. LLM_TIMEOUT_S overrides.
LLM_TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "90"))

client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=int(LLM_TIMEOUT_S * 1000)))

# model tiers per CT-0.2.8 decision
COUNTERFACTUAL_MODEL = "gemini-3.5-flash-lite"   # CT-2.1.2, high-volume replay
EXPLANATION_MODEL = "gemini-3.6-flash"           # CT-3.2.2, explanation quality
