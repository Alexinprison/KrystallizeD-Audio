"""Start from a source checkout without changing how relative media paths resolve."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from krystallized.__main__ import main


if __name__ == "__main__":
    # Explorer passes a dropped file as the only argument.
    if len(sys.argv) == 2 and Path(sys.argv[1]).is_file():
        sys.argv.insert(1, "gui")
    sys.exit(main())
