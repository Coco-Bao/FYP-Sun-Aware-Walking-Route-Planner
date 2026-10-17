"""Repository entry point for offline route-height direct-sun exposure."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sunroute.shadow import main

if __name__ == "__main__":
    main()
