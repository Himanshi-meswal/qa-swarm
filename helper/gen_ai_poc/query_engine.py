# query_engine.py

import google.generativeai as genai
from pydantic import BaseModel, ValidationError
from typing import List
import json
import re
import os

# Initialize Gemini client
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel('gemini-1.5-pro-latest')

# --- Define STRICT Pydantic Schema ---
class SQLAnswer(BaseModel):
    query: str
    explanation: str

def clean_json(text: str) -> str:
    """Extract JSON object from messy LLM output."""
    try:
        json_pattern = r'\{.*?\}'
        match = re.search(json_pattern, text, re.DOTALL)
        if match:
            return match.group(0)
    except Exception as e:
        print(f"Error cleaning JSON: {e}")
    return text

def generate_sql_from_question(question: str, selected_tables: List[str]) -> SQLAnswer:
    tables_str = ", ".join(selected_tables)

    prompt = f"""
You are an expert SQL assistant.

Given:
- Selected Tables: {tables_str}
- User Question: {question}

Task:
Generate an SQLite-compatible SQL query that answers the question **using the given tables**.
Respond ONLY with a STRICT JSON object like:

{{
  "query": "<SQL query>",
  "explanation": "<brief explanation>"
}}

Rules:
- DO NOT add extra text outside the JSON.
- Only respond with pure JSON.
- Keep the SQL query as accurate and safe as possible.
"""

    # --- Gemini Response ---
    response = model.generate_content(
        prompt,
        generation_config={"temperature": 0.3}
    )

    raw_output = response.text
    json_cleaned = clean_json(raw_output)

    # --- Pydantic Strict Validation ---
    try:
        parsed_dict = json.loads(json_cleaned)
        sql_answer = SQLAnswer(**parsed_dict)  # Strict check using Pydantic
        return sql_answer
    except (json.JSONDecodeError, ValidationError) as e:
        raise ValueError(f"❌ Error parsing Gemini output into strict SQLAnswer format: {e}")