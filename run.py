import os
from pathlib import Path

from dotenv import load_dotenv

from app import create_app

load_dotenv(Path(__file__).resolve().parent / ".env")

app = create_app()

if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "false").strip().lower() in ("1", "true", "yes")
    app.run(
        host=os.getenv("FLASK_HOST", "127.0.0.1"),
        port=int(os.getenv("FLASK_PORT", "5000")),
        debug=debug,
    )
