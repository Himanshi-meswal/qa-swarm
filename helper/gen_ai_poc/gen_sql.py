import os
from dotenv import load_dotenv
import google.generativeai as genai
from pydantic import BaseModel
from embedding_utils import load_faiss, model
import numpy as np

load_dotenv()
genai.configure(api_key=os.getenv("GOOGLE_API_KEY"))
model_gemini = genai.GenerativeModel('models/gemini-1.5-pro-latest')

class SQLQuery(BaseModel):
    query: str

def get_similar_columns(question):
    index, metadata = load_faiss()
    question_embedding = model.encode([question])
    D, I = index.search(np.array(question_embedding, dtype='float32'), k=3)
    matched_cols = [metadata[i] for i in I[0]]
    return matched_cols

def generate_sql(question):
    matched_columns = get_similar_columns(question)
    system_prompt = f"""You are an expert SQL writer. Using columns {', '.join(matched_columns)},
generate an SQL query for the question below. Use only table 'movies'. Return only the query."""

    response = model_gemini.generate_content(system_prompt + f"\n\nQuestion: {question}")
    raw_query = response.text.strip()

    # ✅ NEW: Clean any ```sql ... ``` markdown
    if raw_query.startswith("```sql"):
        raw_query = raw_query.replace("```sql", "").replace("```", "").strip()
    elif raw_query.startswith("```"):
        raw_query = raw_query.replace("```", "").strip()

    return raw_query