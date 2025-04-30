import streamlit as st
import sqlite3
from chroma_client import get_chroma_client
from query_engine import generate_sql_or_followup
from typing import List

# --- Page configuration ---
st.set_page_config(page_title="🧠 SQL Chatbot with Follow-ups", layout="wide")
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

st.sidebar.write("✅ Selected Tables:", selected_tables)

# --- Initialize chat history ---
if "messages" not in st.session_state:
    st.session_state.messages = []

# --- Chat UI ---
st.write("---")
st.subheader("Ask a question in plain English:")

user_input = st.chat_input("Type your question...")

# --- Display existing chat messages ---
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# --- Process user input ---
if user_input:
    # Add user message
    st.session_state.messages.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    # Handle empty table selection
    if not selected_tables:
        assistant_message = "❌ Please select at least one table from the sidebar."
    else:
        # Pass chat history to engine (only user messages, optionally add assistant ones)
        chat_history = [msg["content"] for msg in st.session_state.messages if msg["role"] == "user"]

        try:
            response_type, response = generate_sql_or_followup(user_input, selected_tables, chat_history)
            if response_type == "sql":
                assistant_message = f"```sql\n{response.sql_query}\n```\n\n**Explanation:** {response.explanation}"
            elif response_type == "followup":
                assistant_message = f"{response.explanation}"
            else:
                assistant_message = f"⚠️ Error: {response}"
        except Exception as e:
            assistant_message = f"❌ An error occurred: {e}"

    # Add assistant message
    st.session_state.messages.append({"role": "assistant", "content": assistant_message})
    with st.chat_message("assistant"):
        st.markdown(assistant_message)