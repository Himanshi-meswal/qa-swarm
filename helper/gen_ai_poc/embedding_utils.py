import os
import faiss
import json
import numpy as np
import sqlite3
from sentence_transformers import SentenceTransformer

# Load embedding model
model = SentenceTransformer('all-MiniLM-L6-v2')


def build_faiss_index(db_path="imdb.db"):
    # Ensure output folder exists
    os.makedirs("faiss_index", exist_ok=True)

    # Connect to SQLite DB
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Extract column names and types from "movies" table
    cursor.execute("PRAGMA table_info(movies)")
    columns = cursor.fetchall()
    conn.close()

    # Convert each column to string for embedding
    column_texts = [f"{col[1]} ({col[2]})" for col in columns]
    print("📦 Columns to embed:", column_texts)

    # Generate embeddings
    embeddings = model.encode(column_texts)
    dim = len(embeddings[0])

    # Create FAISS index
    index = faiss.IndexFlatL2(dim)
    index.add(np.array(embeddings).astype("float32"))

    # Save FAISS index and metadata
    faiss.write_index(index, "faiss_index/imdb_faiss.index")
    with open("faiss_index/imdb_metadata.json", "w") as f:
        json.dump(column_texts, f)

    print("✅ FAISS index and metadata created in 'faiss_index/'")


def load_faiss():
    # Load FAISS index and metadata
    index = faiss.read_index("faiss_index/imdb_faiss.index")
    with open("faiss_index/imdb_metadata.json") as f:
        metadata = json.load(f)
    return index, metadata


# Run this script directly to build index
if __name__ == "__main__":
    build_faiss_index()