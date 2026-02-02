#!/usr/bin/env python3
"""
Enhanced setup script to index documents for the RAG pipeline with validation and optimization.
Supports incremental / append-only indexing based on file modification times.
"""

import logging
from pathlib import Path
from config import Config
from src.document_loader import DocumentLoader
from src.semantic_chunker import SemanticChunker
from src.embedding_manager import EmbeddingManager
from src.vector_store import VectorStore
import time
from typing import Dict, Any
import json
import os

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers for incremental indexing
# ---------------------------------------------------------------------------

def get_ingestion_metadata_path(config: Config) -> Path:
    """Return the path to the ingestion metadata JSON file."""
    index_dir = Path(config.VECTOR_DB_DIR)
    index_dir.mkdir(parents=True, exist_ok=True)
    return index_dir / "ingestion_metadata.json"


def load_ingestion_metadata(config: Config) -> Dict[str, float]:
    """
    Load ingestion metadata mapping source_path -> last_modified_time.
    If file does not exist, return empty dict.
    """
    meta_path = get_ingestion_metadata_path(config)
    if not meta_path.exists():
        logger.info("No ingestion metadata file found (first run or legacy index).")
        return {}
    try:
        with meta_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        # Ensure all values are floats
        return {k: float(v) for k, v in data.items()}
    except Exception as e:
        logger.warning(f"Failed to load ingestion metadata: {e}. Treating as empty.")
        return {}


def save_ingestion_metadata(config: Config, metadata: Dict[str, float]) -> None:
    """Persist ingestion metadata mapping source_path -> last_modified_time."""
    meta_path = get_ingestion_metadata_path(config)
    try:
        with meta_path.open("w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2)
        logger.info(f"Updated ingestion metadata at: {meta_path}")
    except Exception as e:
        logger.error(f"Failed to save ingestion metadata: {e}")


def get_doc_source_key(doc) -> str:
    """
    Extract a stable source key for a document.
    Prefer a full path if available; fall back to file_name.
    """
    meta = getattr(doc, "metadata", {}) or {}
    # Common patterns in LangChain loaders
    source = meta.get("source") or meta.get("file_path")
    if source:
        return os.path.abspath(str(source))
    # Fallback: use file_name (might be less precise)
    file_name = meta.get("file_name")
    if file_name:
        # Assume it's relative to documents dir; keep as-is
        return file_name
    # Last resort: use something deterministic
    return str(meta)


# ---------------------------------------------------------------------------
# Quality utilities (your existing code, unchanged)
# ---------------------------------------------------------------------------

def validate_chunk_quality(chunked_documents) -> Dict[str, Any]:
    """Validate the quality of generated chunks."""
    if not chunked_documents:
        return {"status": "error", "message": "No chunks generated"}
    
    chunk_sizes = [len(doc.page_content) for doc in chunked_documents]
    semantic_chunks = sum(1 for doc in chunked_documents 
                         if doc.metadata.get('chunk_method') == 'semantic_enhanced')
    
    validation_results = {
        "total_chunks": len(chunked_documents),
        "semantic_enhanced_chunks": semantic_chunks,
        "fallback_chunks": len(chunked_documents) - semantic_chunks,
        "avg_chunk_size": sum(chunk_sizes) / len(chunk_sizes),
        "min_chunk_size": min(chunk_sizes),
        "max_chunk_size": max(chunk_sizes),
        "semantic_ratio": semantic_chunks / len(chunked_documents) if chunked_documents else 0
    }
    
    quality_issues = []
    
    tiny_chunks = sum(1 for size in chunk_sizes if size < 100)
    if tiny_chunks > len(chunk_sizes) * 0.1:
        quality_issues.append(f"{tiny_chunks} chunks are very small (< 100 chars)")
    
    huge_chunks = sum(1 for size in chunk_sizes if size > 2000)
    if huge_chunks > 0:
        quality_issues.append(f"{huge_chunks} chunks are very large (> 2000 chars)")
    
    if validation_results["semantic_ratio"] < 0.5:
        quality_issues.append("Low semantic chunking success rate - most chunks used fallback method")
    
    validation_results["quality_issues"] = quality_issues
    validation_results["quality_score"] = max(0, 100 - len(quality_issues) * 20)
    
    return validation_results


def test_retrieval_quality(vector_store: VectorStore, embedding_manager: EmbeddingManager) -> Dict[str, Any]:
    """Test retrieval quality with sample queries."""
    test_queries = [
        "What is the main topic of this document?",
        "Can you summarize the key points?",
        "What are the most important findings?",
        "How does this relate to the methodology?"
    ]
    
    retrieval_results = {
        "queries_tested": len(test_queries),
        "successful_retrievals": 0,
        "avg_results_per_query": 0,
        "avg_similarity_score": 0
    }
    
    total_results = 0
    total_score = 0
    
    for query in test_queries:
        try:
            results = vector_store.similarity_search(query, k=5)
            if results:
                retrieval_results["successful_retrievals"] += 1
                total_results += len(results)
                scores = [score for _, score in results]
                if scores:
                    total_score += sum(scores) / len(scores)
        except Exception as e:
            logger.warning(f"Test query failed: {e}")
    
    if retrieval_results["successful_retrievals"] > 0:
        retrieval_results["avg_results_per_query"] = total_results / retrieval_results["successful_retrievals"]
        retrieval_results["avg_similarity_score"] = total_score / retrieval_results["successful_retrievals"]
    
    return retrieval_results


# ---------------------------------------------------------------------------
# Main setup function with incremental indexing
# ---------------------------------------------------------------------------

def setup_rag_pipeline(force_reindex: bool = False, validate_quality: bool = True) -> dict:
    """Set up the enhanced RAG pipeline by indexing documents with quality validation."""
    
    start_time = time.time()
    logger.info("🚀 Starting Enhanced RAG Pipeline Setup...")
    config = Config()
    
    # Initialize components
    logger.info("Initializing enhanced components...")
    
    embedding_manager = EmbeddingManager(
        model_name=config.EMBEDDING_MODEL,
        device=config.EMBEDDING_DEVICE
    )
    
    vector_store = VectorStore(
        db_path=config.VECTOR_DB_DIR,
        collection_name=config.COLLECTION_NAME,
        embedding_manager=embedding_manager
    )
    
    # Determine current index state
    current_count = vector_store.get_collection_count()
    ingestion_metadata = load_ingestion_metadata(config)
    
    # If force reindex, clear everything and reprocess all docs
    if force_reindex and current_count > 0:
        logger.info("🔄 Force reindexing - clearing existing documents and metadata")
        vector_store.clear_collection()
        ingestion_metadata = {}  # reset
    
    # Load documents from disk
    logger.info("📚 Loading documents...")
    document_loader = DocumentLoader(config.DOCUMENTS_DIR)
    documents = document_loader.load_documents()
    
    if not documents:
        logger.error("❌ No documents found in the documents directory")
        logger.info(f"Please add documents to: {config.DOCUMENTS_DIR}")
        return {
            "status": "error",
            "reason": "no_documents_found",
            "documents_processed": 0
        }
    
    # Group docs by source key
    docs_by_source: Dict[str, list] = {}
    for doc in documents:
        source_key = get_doc_source_key(doc)
        docs_by_source.setdefault(source_key, []).append(doc)
    
    # Decide which sources are new or modified
    new_or_modified_sources = set()
    for source_key, doc_list in docs_by_source.items():
        # Try to find underlying file path to check mtime
        # For most loaders, source_key will already be an absolute path
        file_path = Path(source_key)
        mtime = None
        if file_path.exists():
            mtime = file_path.stat().st_mtime
        
        last_ingested = ingestion_metadata.get(source_key)
        
        if last_ingested is None:
            # New file
            new_or_modified_sources.add(source_key)
        else:
            # Existing file: if we have mtime and it's newer, mark as modified
            if mtime is not None and mtime > last_ingested:
                new_or_modified_sources.add(source_key)
    
    # If not force_reindex and index is non-empty, but no new/modified docs → skip heavy work
    if current_count > 0 and not force_reindex and not new_or_modified_sources:
        logger.info(f"✅ Vector store already contains {current_count} documents")
        logger.info("📊 Current index statistics:")
        stats = vector_store.get_collection_stats()
        for key, value in stats.items():
            logger.info(f"   - {key}: {value}")
        
        if validate_quality:
            logger.info("🧪 Testing retrieval quality...")
            retrieval_test = test_retrieval_quality(vector_store, embedding_manager)
            logger.info("📈 Retrieval test results:")
            for key, value in retrieval_test.items():
                logger.info(f"   - {key}: {value}")
        else:
            retrieval_test = None
        
        logger.info("No new or modified documents detected; index is up to date.")
        return {
            "status": "skipped",
            "reason": "no_new_or_modified_documents",
            "document_count": current_count,
            "index_stats": stats,
            "retrieval_test": retrieval_test
        }
    
    # Filter documents down to only new/modified sources if not full reindex
    if not force_reindex:
        documents_to_index = []
        for source_key, doc_list in docs_by_source.items():
            if source_key in new_or_modified_sources:
                documents_to_index.extend(doc_list)
        logger.info(
            f"📂 Incremental indexing: {len(new_or_modified_sources)} new/modified sources, "
            f"{len(documents_to_index)} document fragments/pages to process."
        )
    else:
        documents_to_index = documents
        logger.info(
            f"📂 Full reindex: processing all sources ({len(docs_by_source)}), "
            f"{len(documents_to_index)} document fragments/pages."
        )
    
    if not documents_to_index:
        logger.info("No documents selected for indexing after filtering; nothing to do.")
        return {
            "status": "skipped",
            "reason": "no_documents_selected",
            "documents_processed": 0
        }
    
    # Log document sources summary
    source_files = {}
    for doc in documents_to_index:
        file_name = doc.metadata.get('file_name', get_doc_source_key(doc))
        source_files[file_name] = source_files.get(file_name, 0) + 1
    
    logger.info("📄 Documents selected for indexing:")
    for file_name, count in source_files.items():
        logger.info(f"   - {file_name}: {count} pages/sections")
    
    # Apply enhanced semantic chunking
    logger.info("🧠 Applying enhanced semantic chunking...")
    config = Config()  # re-use config
    semantic_chunker = SemanticChunker(
        embedding_manager=embedding_manager,
        similarity_threshold=config.SIMILARITY_THRESHOLD,
        chunk_size=config.CHUNK_SIZE,
        chunk_overlap=config.CHUNK_OVERLAP
    )
    
    chunked_documents = semantic_chunker.chunk_documents(documents_to_index)
    
    # Validate chunk quality
    if validate_quality:
        logger.info("🔍 Validating chunk quality...")
        validation_results = validate_chunk_quality(chunked_documents)
        
        logger.info("📊 Chunk quality analysis:")
        logger.info(f"   - Total chunks: {validation_results['total_chunks']}")
        logger.info(f"   - Semantic enhanced: {validation_results['semantic_enhanced_chunks']}")
        logger.info(f"   - Average chunk size: {validation_results['avg_chunk_size']:.0f} chars")
        logger.info(f"   - Semantic ratio: {validation_results['semantic_ratio']:.1%}")
        logger.info(f"   - Quality score: {validation_results['quality_score']}/100")
        
        if validation_results["quality_issues"]:
            logger.warning("⚠️ Quality issues detected:")
            for issue in validation_results["quality_issues"]:
                logger.warning(f"   - {issue}")
        else:
            logger.info("✅ No quality issues detected")
    else:
        validation_results = None
    
    # Add to vector store
    logger.info("💾 Adding documents to enhanced vector store...")
    vector_store.add_documents(chunked_documents)
    
    # Update ingestion metadata for all new/modified sources
    for source_key in new_or_modified_sources if not force_reindex else docs_by_source.keys():
        file_path = Path(source_key)
        if file_path.exists():
            ingestion_metadata[source_key] = file_path.stat().st_mtime
        else:
            # If no actual file, just mark as ingested with current time
            ingestion_metadata[source_key] = time.time()
    save_ingestion_metadata(config, ingestion_metadata)
    
    # Final stats
    final_count = vector_store.get_collection_count()
    final_stats = vector_store.get_collection_stats()
    
    retrieval_test = None
    if validate_quality:
        logger.info("🧪 Testing retrieval quality...")
        retrieval_test = test_retrieval_quality(vector_store, embedding_manager)
    
    setup_time = time.time() - start_time
    
    logger.info("✅ Enhanced RAG Pipeline setup completed successfully!")
    logger.info(f"⏱️ Setup time: {setup_time:.1f} seconds")
    logger.info(f"📊 Final Summary:")
    logger.info(f"   - Documents processed (selected for indexing): {len(documents_to_index)}")
    logger.info(f"   - Chunks created: {len(chunked_documents)}")
    logger.info(f"   - Final document count in vector store: {final_count}")
    logger.info(f"   - Unique source files in index (approx): {final_stats.get('unique_sources', 'unknown')}")
    logger.info(f"   - Average chunk size: {final_stats.get('avg_chunk_size', 'unknown')} chars")
    
    if retrieval_test:
        logger.info("📈 Retrieval quality:")
        logger.info(f"   - Successful queries: {retrieval_test['successful_retrievals']}/{retrieval_test['queries_tested']}")
        logger.info(f"   - Average similarity score: {retrieval_test['avg_similarity_score']:.3f}")
    
    result = {
        "status": "success",
        "documents_processed": len(documents_to_index),
        "chunks_created": len(chunked_documents),
        "final_count": final_count,
        "setup_time": setup_time,
        "index_stats": final_stats
    }
    
    if validate_quality:
        result["chunk_validation"] = validation_results
        result["retrieval_test"] = retrieval_test
    
    return result


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def main():
    """Main entry point for the enhanced setup script."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Setup Enhanced RAG Pipeline")
    parser.add_argument(
        "--force-reindex", 
        action="store_true", 
        help="Force reindexing even if documents already exist"
    )
    parser.add_argument(
        "--no-validation",
        action="store_true",
        help="Skip quality validation steps for faster setup"
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging"
    )
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    try:
        result = setup_rag_pipeline(
            force_reindex=args.force_reindex,
            validate_quality=not args.no_validation
        )
        
        if result["status"] == "error":
            logger.error("❌ Setup failed!")
            exit(1)
        elif result["status"] == "skipped":
            logger.info("💡 Tip: Your enhanced FastAPI server is ready to run!")
        else:
            logger.info("💡 You can now start your FastAPI server with enhanced retrieval!")
            logger.info("🎯 The improved chunking and retrieval should reduce hallucinations")
            
    except KeyboardInterrupt:
        logger.info("❌ Setup interrupted by user")
        exit(1)
    except Exception as e:
        logger.error(f"❌ Setup failed with error: {e}")
        import traceback
        logger.debug(traceback.format_exc())
        exit(1)

if __name__ == "__main__":
    main()
