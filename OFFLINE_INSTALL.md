# Offline Installation Guide

## Prerequisites

**IMPORTANT:** `llama_cpp_python==0.3.16` requires C++ build tools to compile from source.

### Windows Build Tools Required:
1. **Visual Studio Build Tools** (or Visual Studio with C++ workload)
   - Download: https://visualstudio.microsoft.com/downloads/
   - Select "Desktop development with C++" workload
   - OR install just the Build Tools: https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022

2. **CMake** (included in packages, but system CMake may be needed)
   - The `cmake` Python package is in `packages/`, but you may also need system CMake
   - Download: https://cmake.org/download/

## Offline Installation Steps

### Step 1: Activate your virtual environment
```powershell
.\venv\Scripts\Activate.ps1
```

### Step 2: Install all packages from local packages folder
```powershell
pip install --no-index --find-links=packages/ -r requirements.txt
```

### Step 3: If `llama_cpp_python` fails to build

**Option A: Skip llama_cpp_python (if not needed)**
```powershell
pip install --no-index --find-links=packages/ -r requirements.txt --ignore-installed llama_cpp_python
```

**Option B: Install build tools and retry**
1. Install Visual Studio Build Tools (see Prerequisites above)
2. Restart your terminal/PowerShell
3. Run the installation command again

**Option C: Install without llama_cpp_python**
Create a temporary requirements file:
```powershell
Get-Content requirements.txt | Where-Object { $_ -notmatch "llama_cpp_python" } | Out-File requirements_no_llama.txt -Encoding utf8
pip install --no-index --find-links=packages/ -r requirements_no_llama.txt
```

## Package Summary

- **Total packages downloaded:** 210 files
- **Build dependencies included:** scikit-build-core, cmake, ninja, pyproject-metadata, pathspec, distlib, tomli-w
- **Source distributions:** llama_cpp_python, langdetect, PyPika, wikipedia (require compilation)

## Troubleshooting

### Error: "scikit-build-core not found"
✅ **Fixed:** Already downloaded in `packages/`

### Error: "CMake not found"
- The `cmake` Python package is in `packages/`
- If system CMake is required, install from https://cmake.org/download/

### Error: "C++ compiler not found"
- Install Visual Studio Build Tools (see Prerequisites)
- Restart terminal after installation

### Error: "llama_cpp_python build failed"
- Ensure Visual Studio Build Tools are installed
- Check that C++ compiler is available: `cl` command should work
- Try installing build tools first, then retry

## Verification

After installation, verify key packages:
```powershell
python -c "import langchain; import chromadb; import sentence_transformers; print('Core packages OK')"
```

If llama_cpp_python is installed:
```powershell
python -c "import llama_cpp; print('llama_cpp_python OK')"
```
