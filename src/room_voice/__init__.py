"""A room microphone for a home server: waits for a wake word, listens, and speaks the answer."""

import os

__version__ = "0.2.0"

os.environ["ORT_DISABLE_TELEMETRY"] = "1"
"""ONNX Runtime reports to Microsoft since version 1.29 unless this is set before it is loaded. Nothing leaves the room."""
