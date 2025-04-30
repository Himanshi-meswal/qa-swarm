from langchain.prompts import PromptTemplate

sql_prompt_template = PromptTemplate(
    input_variables=["question", "tables", "history"],
    template="""
You are an expert SQL assistant.

Use the conversation history to understand any follow-up context. Then, based on the user's current question and the provided tables, generate a syntactically correct SQL query to solve the problem.

Conversation History:
{history}

Tables:
{tables}

Question:
{question}

Respond ONLY with the SQL query inside a code block like this:
```sql
SELECT ...
"""
)