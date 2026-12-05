import sys
import os
from pathlib import Path

# Automatically ensure backend folder is in Python search path
BACKEND_DIR = Path(__file__).resolve().parent / "backend"
if not BACKEND_DIR.exists():
    BACKEND_DIR = Path(__file__).resolve().parent / "roottrace" / "backend"

sys.path.insert(0, str(BACKEND_DIR))
os.chdir(str(BACKEND_DIR))

if __name__ == "__main__":
    import uvicorn
    print("\n" + "=" * 60)
    print("  🚀 RootTrace FastAPI Backend Starting...")
    print("  🌐 API URL:  http://127.0.0.1:8000")
    print("  📖 API Docs: http://127.0.0.1:8000/api/docs")
    print("=" * 60 + "\n")
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)

