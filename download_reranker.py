from sentence_transformers import CrossEncoder
import os

# Download the model
print("Downloading BAAI/bge-reranker-base...")
model = CrossEncoder('BAAI/bge-reranker-base', local_files_only=False)
print("Model downloaded successfully!")