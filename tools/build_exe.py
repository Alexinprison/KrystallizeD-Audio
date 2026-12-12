"""Compatibility entry point. Windows releases now use a portable folder."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tools.build_windows import main
    main()
