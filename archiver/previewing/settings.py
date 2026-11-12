"""Sizes and switches for preview making."""
import os

PREVIEW_PX, THUMB_PX = 1600, 480
ANALYZE = os.environ.get("ANALYZE_ENABLED", "true") == "true"
VIDEO_PREVIEWS = os.environ.get("VIDEO_PREVIEWS", "true") == "true"
# RECENT=true: these photos are only previewed for the app, not archived (they're still in iCloud)
RECENT = os.environ.get("RECENT", "false") == "true"
MAX_VIDEO_SECONDS = int(os.environ.get("MAX_VIDEO_SECONDS", "1800"))
IMAGE_EXT = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".gif", ".tif", ".tiff", ".webp", ".dng"}
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".avi", ".3gp"}
