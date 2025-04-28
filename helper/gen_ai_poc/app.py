# app.py

import streamlit as st
import sqlite3
import chromadb
import os
from dotenv import load_dotenv
from typing import List
from query_engine import generate_sql_from_question

# --- Load environment variables ---
load_dotenv()

# --- Connect to ChromaDB ---
chroma_client = chromadb.PersistentClient(path="./chroma_northwind_full/")

# --- Initialize Streamlit Session State ---
if "messages" not in st.session_state:
    st.session_state.messages = []

# --- Streamlit App UI ---
st.set_page_config(page_title="🧠 SQL Chatbot over ChromaDB", layout="wide")
st.title("🧠 Natural Language to SQL Chatbot (ChromaDB)")

# --- Sidebar: Select tables ---
conn = sqlite3.connect('Northwind.db')
cursor = conn.cursor()
cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
available_tables = [table[0] for table in cursor.fetchall() if table[0] != "sqlite_sequence"]
conn.close()

st.sidebar.header("Select Table(s)")
selected_tables = st.sidebar.multiselect(
    "Pick one or more tables to generate SQL over:",
    available_tables
)

if selected_tables:
    st.sidebar.success("✅ Selected Tables:")
    st.sidebar.json(selected_tables)

# --- Main Chat Area ---
st.write("---")
st.subheader("Ask a question in plain English:")

user_input = st.chat_input("Type your question...")

# Show existing chat history
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# --- When user sends a new input ---
if user_input:
    # Add user message
    st.session_state.messages.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    if not selected_tables:
        assistant_message = "❌ Please select at least one table from the sidebar before asking a question."
    else:
        try:
            sql_answer = generate_sql_from_question(user_input, selected_tables)
            assistant_message = f"```sql\n{sql_answer.query}\n```\n\n**Explanation:** {sql_answer.explanation}"
        except Exception as e:
            assistant_message = f"❌ Error generating SQL query: {str(e)}"

    # Add assistant message
    st.session_state.messages.append({"role": "assistant", "content": assistant_message})
    with st.chat_message("assistant"):
        st.markdown(assistant_message)