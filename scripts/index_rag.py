"""Index approved policy notes and selected MongoDB shipping documents into pgvector."""
from src.ai import index_rag
if __name__=='__main__':print(index_rag())
