# api/config/llm_client.py
import os
from dotenv import load_dotenv
from google import genai

load_dotenv()  # reads .env in project root

api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    raise RuntimeError("GEMINI_API_KEY not set — check your .env file")

client = genai.Client(api_key=api_key)

# model tiers per CT-0.2.8 decision
COUNTERFACTUAL_MODEL = "gemini-3.5-flash-lite"   # CT-2.1.2, high-volume replay
EXPLANATION_MODEL = "gemini-3.6-flash"           # CT-3.2.2, explanation quality
