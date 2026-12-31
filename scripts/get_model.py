"""Download the MediaPipe pose model (about 6 MB) into models/.

    python scripts/get_model.py

The app can also do this from the Live workout page with the "Download pose model" button.
If your network blocks the download, save this file by hand as models/pose_landmarker_lite.task:
https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analysis  # noqa: E402

if analysis.MODEL_PATH.exists():
    print(f"Already there: {analysis.MODEL_PATH}")
else:
    print(f"Downloading to {analysis.MODEL_PATH} ...")
    analysis.download_model()
    print("Done.")
