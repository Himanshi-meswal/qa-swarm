from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain.output_parsers import PydanticOutputParser
from langchain_chroma import Chroma
from pydantic import BaseModel
from typing import List, Tuple, Union
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# --- Pydantic models ---
class SQLResponse(BaseModel):
    sql_query: str
    explanation: str

class FollowUpResponse(BaseModel):
    explanation: str

# --- Initialize Gemini LLM ---
llm = ChatGoogleGenerativeAI(
    model="models/gemini-1.5-pro-latest",
    temperature=0.2,
    google_api_key=os.getenv("GOOGLE_API_KEY")
)

# --- LangChain parsers ---
sql_parser = PydanticOutputParser(pydantic_object=SQLResponse)
followup_parser = PydanticOutputParser(pydantic_object=FollowUpResponse)

# --- ChromaDB Setup ---
embedding = GoogleGenerativeAIEmbeddings(
    model="models/embedding-001",
    google_api_key=os.getenv("GOOGLE_API_KEY")
)
chroma = Chroma(persist_directory="./chroma_northwind_full_hf/", embedding_function=embedding)
retriever = chroma.as_retriever()

# --- Prompts ---
def classify_question_prompt(question: str) -> str:
    return f"""
Classify the user input strictly into one of the following:
- 'sql' : if the user is asking for an SQL query generation.
- 'followup' : if the user is asking about previous queries, explanations, validations.

User input: "{question}"

Respond only with 'sql' or 'followup'.
"""

def generate_sql_prompt(question: str, tables: List[str]) -> str:
    tables_text = ", ".join(tables)
    format_instructions = sql_parser.get_format_instructions()
    return f"""
You are an expert SQL assistant.
The user question is about the tables: {tables_text}.
Generate an SQL query based on the question.
{format_instructions}

Question: {question}
"""

def generate_followup_prompt_with_context(question: str, context: str, chat_history: str) -> str:
    format_instructions = followup_parser.get_format_instructions()
    return f"""
You are a helpful assistant.

Chat history:
{chat_history}

Context:
{context}

Question: {question}
{format_instructions}
"""

# --- Main function ---
def generate_sql_or_followup(
    question: str,
    selected_tables: List[str],
    chat_history: List[str]
) -> Tuple[str, Union[SQLResponse, FollowUpResponse, str]]:

    try:
        classification_prompt = classify_question_prompt(question)
        classification = llm.invoke(classification_prompt).content.strip().lower()

        if classification == "sql":
            sql_prompt = generate_sql_prompt(question, selected_tables)
            output = llm.invoke(sql_prompt)
            return "sql", sql_parser.parse(output.content)

        elif classification == "followup":
            relevant_docs = retriever.invoke(question)
            rag_context = "\n".join(doc.page_content for doc in relevant_docs)
            chat_hist = "\n".join([f"User: {msg}" for msg in chat_history])

            followup_prompt = generate_followup_prompt_with_context(question, rag_context, chat_hist)
            output = llm.invoke(followup_prompt)
            return "followup", followup_parser.parse(output.content)

        else:
            return "error", f"❌ Invalid classification: {classification}"

    except Exception as e:
        return "error", f"❌ Failed: {str(e)}"