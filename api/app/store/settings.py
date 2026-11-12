"""Where things are (from the Lambda's environment)."""
import os

REGION = os.environ.get("AWS_REGION", "ap-southeast-2")
PROJECT = os.environ.get("PROJECT", "keepsake")
TABLE = os.environ.get("TABLE", "keepsake-photos")
ARCHIVE_BUCKET = os.environ.get("ARCHIVE_BUCKET", "")
VECTOR_BUCKET = os.environ.get("VECTOR_BUCKET", "")
VECTOR_INDEX = os.environ.get("VECTOR_INDEX", "photos")
FACES_INDEX = os.environ.get("FACES_INDEX", "faces")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "jinaai/jina-clip-v1")
MODELS_DIR = os.environ.get("MODELS_DIR", "/opt/models")
DEFAULT_HOUSEHOLD = os.environ.get("DEFAULT_HOUSEHOLD", "home")
