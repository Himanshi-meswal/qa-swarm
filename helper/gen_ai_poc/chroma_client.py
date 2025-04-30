import chromadb

def get_chroma_client():
    return chromadb.PersistentClient(path="./chroma_northwind_full/")
