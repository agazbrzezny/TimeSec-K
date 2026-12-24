"""Import path set-up shared by the scripts in this directory.

The analysis modules live one level up, in tool/. Importing this module first
lets a script be started directly, e.g. ``python3 tool/experiments/reproduce_kp.py``.
"""

import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]

if str(TOOL) not in sys.path:
    sys.path.insert(0, str(TOOL))
