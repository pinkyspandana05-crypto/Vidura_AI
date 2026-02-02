# quick_debug_retrieval.py
from src.retriever import Retriever
import logging

logging.basicConfig(level=logging.INFO)
r = Retriever()
query = "Human-Machine Teaming"  # User's query about HMT
results = r.get_relevant_chunks_with_scores(query, top_k=15)

print(f"Query: {query}")
print(f"Number of results: {len(results)}")
print("TOP-K results:")
for i, (doc, score) in enumerate(results):
    print(f"{i+1}. score={score:.4f} file={doc.metadata.get('file_name')} chunk_id={doc.metadata.get('chunk_id')}")
    print("---- snippet ----")
    print(doc.page_content[:1000].replace("\n"," ") + "\n")
    print("------------------\n")
