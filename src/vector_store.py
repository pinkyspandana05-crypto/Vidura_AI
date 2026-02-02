# vector_store.py
from typing import List, Optional, Tuple, Dict, Any
from pathlib import Path
import chromadb
from chromadb.config import Settings
from langchain_core.documents import Document
from src.embedding_manager import EmbeddingManager
import logging
import uuid
import json

logger = logging.getLogger(__name__)

class VectorStore:
    """Enhanced vector storage and retrieval using ChromaDB with advanced filtering."""
    
    def __init__(self, db_path: Path, collection_name: str, embedding_manager: EmbeddingManager):
        self.db_path = db_path
        self.collection_name = collection_name
        self.embedding_manager = embedding_manager
        
        self.client = chromadb.PersistentClient(
            path=str(db_path),
            settings=Settings(anonymized_telemetry=False)
        )
        
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"}
        )
        
        logger.info(f"Enhanced vector store initialized with {self.collection.count()} documents")
    
    def _prepare_metadata(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """Prepare metadata for ChromaDB storage (handles type restrictions)."""
        prepared = {}
        
        for key, value in metadata.items():
            if value is None:
                continue
            elif isinstance(value, (str, int, float, bool)):
                prepared[key] = value
            elif isinstance(value, list):
                # Convert list to JSON string for storage
                prepared[f"{key}_json"] = json.dumps(value)
            else:
                # Convert other types to string
                prepared[key] = str(value)
        
        return prepared
    
    def add_documents(self, documents: List[Document], batch_size: int = 100) -> None:
        """Add documents to the vector store with batching for better performance."""
        if not documents:
            logger.warning("No documents to add")
            return
        
        logger.info(f"Adding {len(documents)} documents in batches of {batch_size}")
        
        for i in range(0, len(documents), batch_size):
            batch = documents[i:i + batch_size]
            
            texts = [doc.page_content for doc in batch]
            metadatas = [self._prepare_metadata(doc.metadata) for doc in batch]
            
            logger.info(f"Generating embeddings for batch {i//batch_size + 1}/{(len(documents)-1)//batch_size + 1}...")
            embeddings = self.embedding_manager.embed_texts(texts)
            
            ids = [str(uuid.uuid4()) for _ in batch]
            
            try:
                self.collection.add(
                    embeddings=embeddings,
                    documents=texts,
                    metadatas=metadatas,
                    ids=ids
                )
                logger.info(f"Added batch of {len(batch)} documents to vector store")
            except Exception as e:
                logger.error(f"Error adding batch to vector store: {e}")
                raise
        
        logger.info(f"Successfully added all {len(documents)} documents to vector store")
    
    def similarity_search(
        self,
        query: str,
        k: int = 5,
        where: Optional[Dict] = None,
        score_threshold: Optional[float] = None
    ) -> List[Tuple[Document, float]]:
        """
        Enhanced similarity search with better filtering and scoring.
        
        Args:
            query: The search query string.
            k: Number of results to return.
            where: Optional metadata filter, e.g., {"file_name": {"$eq": "mydoc.pdf"}}
            score_threshold: Minimum similarity score to include results
        """
        try:
            query_embedding = self.embedding_manager.embed_query(query)
            
            # Retrieve more candidates if we're applying score threshold
            search_k = k * 2 if score_threshold else k
            
            results = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=search_k,
                where=where,
                include=['documents', 'metadatas', 'distances']
            )
            
            documents_with_scores = []
            if results['documents'] and results['documents'][0]:
                for text, metadata, distance in zip(
                    results['documents'][0],
                    results['metadatas'][0],
                    results['distances'][0]
                ):
                    # Convert distance to similarity score
                    score = 1 - distance
                    
                    # Apply score threshold if specified
                    if score_threshold and score < score_threshold:
                        continue
                    
                    doc = Document(page_content=text, metadata=metadata)
                    documents_with_scores.append((doc, score))
            
            # Sort by score and limit to k
            documents_with_scores.sort(key=lambda x: x[1], reverse=True)
            documents_with_scores = documents_with_scores[:k]
            
            logger.info(f"Found {len(documents_with_scores)} similar documents (threshold: {score_threshold})")
            return documents_with_scores
            
        except Exception as e:
            logger.error(f"Error during similarity search: {e}")
            raise
    
    def search_by_metadata(
        self,
        metadata_filter: Dict[str, Any],
        limit: Optional[int] = None
    ) -> List[Document]:
        """Search documents by metadata only."""
        try:
            results = self.collection.get(
                where=metadata_filter,
                limit=limit,
                include=['documents', 'metadatas']
            )
            
            documents = []
            if results['documents']:
                for text, metadata in zip(results['documents'], results['metadatas']):
                    doc = Document(page_content=text, metadata=metadata)
                    documents.append(doc)
            
            logger.info(f"Found {len(documents)} documents matching metadata filter")
            return documents
            
        except Exception as e:
            logger.error(f"Error during metadata search: {e}")
            return []
    
    def get_document_by_id(self, doc_id: str) -> Optional[Document]:
        """Retrieve a specific document by its ID."""
        try:
            results = self.collection.get(
                ids=[doc_id],
                include=['documents', 'metadatas']
            )
            
            if results['documents'] and results['documents'][0]:
                doc = Document(
                    page_content=results['documents'][0],
                    metadata=results['metadatas'][0]
                )
                return doc
            
            return None
            
        except Exception as e:
            logger.error(f"Error retrieving document by ID {doc_id}: {e}")
            return None
    
    def get_adjacent_chunks(
        self,
        file_name: str,
        chunk_id: int,
        context_size: int = 1
    ) -> List[Document]:
        """Get adjacent chunks from the same document for context expansion."""
        try:
            # Search for chunks with adjacent IDs
            adjacent_ids = []
            for i in range(max(0, chunk_id - context_size), chunk_id + context_size + 1):
                if i != chunk_id:  # Don't include the original chunk
                    adjacent_ids.append(i)
            
            documents = []
            for adj_id in adjacent_ids:
                where_filter = {
                    "file_name": {"$eq": file_name},
                    "chunk_id": {"$eq": adj_id}
                }
                
                results = self.collection.get(
                    where=where_filter,
                    limit=1,
                    include=['documents', 'metadatas']
                )
                
                if results['documents']:
                    doc = Document(
                        page_content=results['documents'][0],
                        metadata=results['metadatas'][0]
                    )
                    documents.append(doc)
            
            # Sort by chunk_id to maintain order
            documents.sort(key=lambda x: x.metadata.get('chunk_id', 0))
            
            logger.info(f"Found {len(documents)} adjacent chunks for {file_name} chunk {chunk_id}")
            return documents
            
        except Exception as e:
            logger.error(f"Error getting adjacent chunks: {e}")
            return []
    
    def get_collection_stats(self) -> Dict[str, Any]:
        """Get detailed statistics about the collection."""
        try:
            total_count = self.collection.count()
            
            if total_count == 0:
                return {
                    'total_documents': 0,
                    'unique_sources': 0,
                    'chunk_methods': {},
                    'avg_chunk_size': 0
                }
            
            # Sample some documents to get statistics
            sample_size = min(100, total_count)
            results = self.collection.get(
                limit=sample_size,
                include=['metadatas']
            )
            
            # Analyze metadata
            unique_sources = set()
            chunk_methods = {}
            chunk_sizes = []
            
            for metadata in results['metadatas']:
                source = metadata.get('file_name', 'unknown')
                unique_sources.add(source)
                
                method = metadata.get('chunk_method', 'unknown')
                chunk_methods[method] = chunk_methods.get(method, 0) + 1
                
                size = metadata.get('chunk_size')
                if size:
                    chunk_sizes.append(size)
            
            avg_chunk_size = sum(chunk_sizes) / len(chunk_sizes) if chunk_sizes else 0
            
            return {
                'total_documents': total_count,
                'unique_sources': len(unique_sources),
                'chunk_methods': chunk_methods,
                'avg_chunk_size': round(avg_chunk_size, 2),
                'sample_analyzed': sample_size
            }
            
        except Exception as e:
            logger.error(f"Error getting collection stats: {e}")
            return {'error': str(e)}
    
    def hybrid_search(
        self,
        query: str,
        k: int = 5,
        keyword_weight: float = 0.6,
        semantic_weight: float = 0.6,
        where: Optional[Dict] = None
    ) -> List[Tuple[Document, float]]:
        """
        Perform hybrid search combining keyword and semantic similarity.
        
        Args:
            query: Search query
            k: Number of results
            keyword_weight: Weight for keyword matching
            semantic_weight: Weight for semantic similarity
            where: Optional metadata filter
        """
        try:
            # First get semantic results
            semantic_results = self.similarity_search(query, k * 2, where)
            
            if not semantic_results:
                return []
            
            # Calculate keyword scores
            query_words = set(query.lower().split())
            hybrid_results = []
            
            for doc, semantic_score in semantic_results:
                # Simple keyword matching score
                doc_words = set(doc.page_content.lower().split())
                keyword_overlap = len(query_words.intersection(doc_words)) / len(query_words)
                
                # Combine scores
                hybrid_score = (semantic_weight * semantic_score + 
                              keyword_weight * keyword_overlap)
                
                hybrid_results.append((doc, hybrid_score))
            
            # Sort by hybrid score and return top k
            hybrid_results.sort(key=lambda x: x[1], reverse=True)
            return hybrid_results[:k]
            
        except Exception as e:
            logger.error(f"Error during hybrid search: {e}")
            return []
    
    def get_collection_count(self) -> int:
        """Get the number of documents in the collection."""
        return self.collection.count()
    
    def clear_collection(self) -> None:
        """Clear all documents from the collection."""
        try:
            self.client.delete_collection(self.collection_name)
            self.collection = self.client.create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"}
            )
            logger.info("Collection cleared successfully")
        except Exception as e:
            logger.error(f"Error clearing collection: {e}")
            raise
    
    def delete_documents_by_source(self, file_name: str) -> int:
        """Delete all documents from a specific source file."""
        try:
            # Get all document IDs for this source
            results = self.collection.get(
                where={"file_name": {"$eq": file_name}},
                include=['documents']
            )
            
            if not results['ids']:
                logger.info(f"No documents found for source: {file_name}")
                return 0
            
            # Delete the documents
            self.collection.delete(ids=results['ids'])
            deleted_count = len(results['ids'])
            
            logger.info(f"Deleted {deleted_count} documents from source: {file_name}")
            return deleted_count
            
        except Exception as e:
            logger.error(f"Error deleting documents from source {file_name}: {e}")
            raise
    
    def update_document_metadata(self, doc_id: str, new_metadata: Dict[str, Any]) -> bool:
        """Update metadata for a specific document."""
        try:
            prepared_metadata = self._prepare_metadata(new_metadata)
            
            # ChromaDB doesn't support direct metadata updates, so we need to get the document first
            results = self.collection.get(
                ids=[doc_id],
                include=['documents', 'embeddings']
            )
            
            if not results['documents']:
                logger.warning(f"Document {doc_id} not found for metadata update")
                return False
            
            # Delete and re-add with new metadata
            self.collection.delete(ids=[doc_id])
            self.collection.add(
                ids=[doc_id],
                documents=results['documents'],
                embeddings=results['embeddings'],
                metadatas=[prepared_metadata]
            )
            
            logger.info(f"Updated metadata for document {doc_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error updating metadata for document {doc_id}: {e}")
            return False
