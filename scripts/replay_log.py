"""Replay a rep debug log.   python scripts/replay_log.py [file]   (default: the newest one)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import replog  # noqa: E402

files = [Path(sys.argv[1])] if len(sys.argv) > 1 else sorted(replog.FOLDER.glob("reps-*.jsonl"))
if not files:
    sys.exit("No logs found. Start the app with GYM_REP_LOG=1 and use the camera first.")
print(files[-1])
for key, value in replog.summarise(files[-1]).items():
    print(f"{key:<20} {value}")
