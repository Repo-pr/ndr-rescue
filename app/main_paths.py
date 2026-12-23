from pathlib import Path

# Where the HTML pages live (kept apart from main.py so routes can import it).
STATIC = Path(__file__).parent / "static"
