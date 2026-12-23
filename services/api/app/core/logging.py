import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from traceback import extract_tb


def place_of(error: BaseException) -> str:
    """Kind and place of an error, without its text, which may quote what the learner wrote."""
    frames = extract_tb(error.__traceback__)
    own = [frame for frame in frames if "site-packages" not in frame.filename and "asyncio" not in frame.filename]
    last = (own or frames)[-1:]
    return type(error).__name__ + "".join(f" in {Path(f.filename).name}:{f.lineno} ({f.name})" for f in last)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[1]:
            payload["error"] = place_of(record.exc_info[1])
        extra = getattr(record, "extra_payload", None)
        if extra:
            payload.update(extra)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)
