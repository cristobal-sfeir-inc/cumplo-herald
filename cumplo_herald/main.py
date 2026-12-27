"""FastAPI application entry point: configures logging, middleware, and routers."""

import warnings
from http import HTTPStatus
from logging import DEBUG, ERROR, INFO, basicConfig, getLogger

import google.cloud.logging
from cumplo_common.dependencies import authenticate
from cumplo_common.middlewares import PubSubMiddleware
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from cumplo_herald.business.notifications import NotificationError
from cumplo_herald.routers import notifications, whatsapp
from cumplo_herald.utils.constants import IS_TESTING, LOG_FORMAT

getLogger("cumplo_common").setLevel(DEBUG)

logger = getLogger(__name__)


if IS_TESTING:
    basicConfig(level=INFO, format=LOG_FORMAT)
else:
    client = google.cloud.logging.Client()
    client.setup_logging(log_level=DEBUG)

# NOTE: Mute noisy third-party loggers
for module in ("google", "urllib3", "werkzeug", "twilio", "multipart"):
    getLogger(module).setLevel(ERROR)

warnings.filterwarnings("ignore", module="pydantic")

app = FastAPI()
app.add_middleware(PubSubMiddleware)

app.include_router(notifications.router, dependencies=[Depends(authenticate)])
app.include_router(whatsapp.router)


@app.exception_handler(NotificationError)
def handle_notification_error(_request: Request, error: NotificationError) -> JSONResponse:
    """Answer with an error, so that Pub/Sub tries again."""
    logger.error(str(error))
    return JSONResponse({"detail": "Some channel couldn't be notified"}, status_code=HTTPStatus.BAD_GATEWAY)
