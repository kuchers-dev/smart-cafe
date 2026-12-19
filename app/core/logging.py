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

        if record.exc_info:
            data["exception"] = self.formatException(record.exc_info)

        return json.dumps(
            data,
            ensure_ascii=False,
        )


def configure_logging(level: str) -> None:
    logger = logging.getLogger("app")

    handler = logging.StreamHandler()

    handler.setFormatter(JsonFormatter())

    logger.handlers = [handler]

    logger.setLevel(level)

    logger.propagate = False