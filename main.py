import os
import time
import json
import logging
from pathlib import Path
from dotenv import load_dotenv
from flask import Flask, request, jsonify, send_file, Response, stream_template, send_from_directory

# Load environment variables FIRST (before any other imports that need them)
# Use override=True to replace any existing env vars with .env values
env_path = Path(__file__).parent / ".env"
load_dotenv(env_path, override=True)

# Import from your modules
from src.retriever import Retriever
from config import Config
from routes import routes  # Import the Blueprint
os.environ["CHROMA_TELEMETRY"] = "false"
# Configure logging
logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

# Initialize config
config = Config()

# Create Flask app
app = Flask(__name__)
app.secret_key = os.environ.get("SESSION_SECRET", "dev-secret-key")

# Register the Blueprint
app.register_blueprint(routes)

# Instantiate retriever once
retriever = Retriever()

@app.route('/')
def index():
    """Serve the frontend index.html."""
    return send_file(config.STATIC_DIR / "index.html")

@app.route('/static/<path:filename>')
def static_files(filename):
    """Serve static files."""
    return send_from_directory(str(config.STATIC_DIR), filename)

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint."""
    try:
        stats = retriever.get_stats()
        return jsonify({
            "status": "healthy",
            "retriever_stats": stats,
            "timestamp": time.time()
        })
    except Exception as e:
        return jsonify({
            "status": "unhealthy",
            "error": str(e),
            "timestamp": time.time()
        }), 500

@app.route('/stats', methods=['GET'])
def get_stats():
    """Get system statistics."""
    try:
        stats = retriever.get_stats()
        return jsonify(stats)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/reindex', methods=['POST'])
def trigger_reindex():
    """Trigger document reindexing."""
    try:
        # Import here to avoid circular imports
        from setup_pipeline import setup_rag_pipeline
        
        logger.info("[reindex] Starting document reindexing...")
        result = setup_rag_pipeline(force_reindex=True)
        
        return jsonify({
            "message": "Reindexing completed successfully",
            "documents_processed": result.get("documents_processed", 0),
            "chunks_created": result.get("chunks_created", 0)
        })
    except Exception as e:
        logger.error(f"[reindex] Error: {e}")
        return jsonify({"error": f"Reindexing failed: {str(e)}"}), 500

if __name__ == "__main__":
    # Check if documents are indexed
    try:
        stats = retriever.get_stats()
        if stats.get('total_documents', 0) == 0:
            logger.warning(
                "No documents found in vector store. "
                "Run 'python setup_pipeline.py' first to index your documents."
            )
    except Exception as e:
        logger.error(f"Error checking retriever stats: {e}")
    
    logger.info(f"Starting Flask server on {config.HOST}:{config.PORT}")
    app.run(host=config.HOST, port=config.PORT, debug=True)