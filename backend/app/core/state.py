from typing import Set
from fastapi import WebSocket

# Global Service Instances
# These are initialized in main.py but held here for easy access across the app
config_manager = None
camera = None
storage = None
detector = None
baggage_detector = None
uploader = None
monitoring = None
duplicate_sync = None
duplicate_backfill = None
current_pic: str | None = None

# For real-time broadcasting
connected_clients: Set[WebSocket] = set()
