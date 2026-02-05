# Replace imports
import requests
# Remove: from llama_cpp import Llama

# Replace MODEL_PATH with model name
MODEL_NAME = "llama3.1:8b"  # or whatever name you used in ollama pull

# Replace _load_llama() with:
def _check_ollama() -> bool:
    """Check if Ollama is running and model is available."""
    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=5)
        if response.status_code == 200:
            models = response.json().get("models", [])
            model_names = [m.get("name", "") for m in models]
            if MODEL_NAME in model_names:
                return True
        return False
    except:
        return False

# Replace generate_stream() to use Ollama streaming API:
def generate_stream(messages: list[dict], max_tokens: int = 4096):
    """Generate streaming response using Ollama API."""
    if not _check_ollama():
        raise RuntimeError(f"Ollama not available or model '{MODEL_NAME}' not found")
    
    # Convert messages format for Ollama
    ollama_messages = messages  # Ollama uses same format
    
    # Make streaming request to Ollama
    response = requests.post(
        "http://localhost:11434/api/chat",
        json={
            "model": MODEL_NAME,
            "messages": ollama_messages,
            "stream": True,
            "options": {
                "num_predict": max_tokens,
                "temperature": 0.1,
                "top_p": 0.9
            }
        },
        stream=True,
        timeout=None
    )
    
    # Stream chunks
    for line in response.iter_lines():
        if line:
            chunk = json.loads(line)
            if "message" in chunk and "content" in chunk["message"]:
                yield chunk["message"]["content"]