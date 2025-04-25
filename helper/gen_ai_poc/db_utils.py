import sqlite3

def connect_db(db_path="imdb.db"):
    conn = sqlite3.connect(db_path)
    return conn

def run_query(conn, query):
    cursor = conn.cursor()
    cursor.execute(query)
    rows = cursor.fetchall()
    columns = [description[0] for description in cursor.description]
    results = [dict(zip(columns, row)) for row in rows]
    return results