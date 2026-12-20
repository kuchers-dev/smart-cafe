import json
import logging


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "timestamp": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        if record.exc_info and record.exc_info[0]:
            data["exception"] = record.exc_info[0].__name__

        return json.dumps(
            data,
            ensure_ascii=False,
        )


class ServerFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info:
            record.msg = "Server exception"
            record.args = ()
            record.exc_info = None
            record.exc_text = None

        return "?" not in record.getMessage()


def configure_logging(level: str) -> None:
    logger = logging.getLogger("app")

    handler = logging.StreamHandler()

    handler.setFormatter(JsonFormatter())

    logger.handlers = [handler]

    logger.setLevel(level)

    logger.propagate = False

    logging.getLogger("uvicorn.access").disabled = True

    server = logging.getLogger("uvicorn.error")

    if not any(
        isinstance(f, ServerFilter)
        for f in server.filters
    ):
        server.addFilter(ServerFilter())