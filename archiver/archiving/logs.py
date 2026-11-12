"""Log lines as `<UTC time> [<account>] message`, without the AWS libraries' chatter."""
import logging
import os
import sys
import time

logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                    format=f"%(asctime)s [{os.environ.get('ACCOUNT_ID', '?')}] %(message)s", datefmt="%Y-%m-%dT%H:%M:%SZ")
logging.Formatter.converter = time.gmtime
for noisy in ("botocore", "boto3", "urllib3", "s3transfer"):
    logging.getLogger(noisy).setLevel(logging.WARNING)

log = logging.getLogger("keepsake")
