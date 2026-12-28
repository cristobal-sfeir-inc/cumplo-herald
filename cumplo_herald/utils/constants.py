"""Runtime constants and environment-variable bindings for cumplo-herald."""

import json
import os

from dotenv import load_dotenv

load_dotenv()

# Basics
IS_TESTING = bool(os.getenv("IS_TESTING"))
LOG_FORMAT = "\n [%(levelname)s] %(message)s"

# Cumplo
CUMPLO_ACCOUNT_URL = os.getenv("CUMPLO_ACCOUNT_URL", "https://inversionistas.cumplo.cl")

# Cloud Tasks
IFTTT_QUEUE = os.getenv("IFTTT_QUEUE", "ifttt")
WEBHOOK_QUEUE = os.getenv("WEBHOOK_QUEUE", "webhooks")

# Twilio. These are required: without them the service must not start
TWILIO_AUTH_TOKEN = os.environ["TWILIO_AUTH_TOKEN"]
TWILIO_ACCOUNT_SID = os.environ["TWILIO_ACCOUNT_SID"]
TWILIO_SENDER_PHONE_NUMBER = os.environ["TWILIO_SENDER_PHONE_NUMBER"]
TWILIO_MESSAGING_SERVICE_SID = os.environ["TWILIO_MESSAGING_SERVICE_SID"]
TWILIO_CONTENT_SID: dict[str, str] = json.loads(os.environ["TWILIO_CONTENT_SID"])
TWILIO_STATUS_URL = os.environ["TWILIO_STATUS_URL"]
