import streamlit as st
from db_utils import connect_db, run_query
from gen_sql import generate_sql

st.title("🎬 GenAI IMDB SQL Query App")

question = st.text_input("Ask a question about IMDB movies:")

if st.button("Generate SQL and Run"):
    if question:
        sql_query = generate_sql(question)
        st.code(sql_query, language="sql")

        conn = connect_db()
        results = run_query(conn, sql_query)

        if results:
            st.success("Query Results:")
            st.dataframe(results)
        else:
            st.warning("No results found!")
    else:
        st.error("Please enter a question.")