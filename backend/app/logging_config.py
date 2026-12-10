"""Application logging setup.

Only the root logger is touched: uvicorn configures its own "uvicorn*" loggers with
propagate=False, so they keep their handlers and format and are never duplicated.
"""

import logging

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_HANDLER_NAME = "app-root"


def _parse_level(level: str) -> int:
    levels = logging.getLevelNamesMapping()
    name = level.strip().upper()
    if name not in levels:
        raise ValueError(f"invalid log level {level!r}; expected one of {sorted(levels)}")
    return levels[name]


def setup_logging(level: str) -> None:
    """Configure the root logger. Idempotent: the app handler is added only once.

    Other root handlers (e.g. pytest's log capture) are left in place.
    """
    root = logging.getLogger()
    root.setLevel(_parse_level(level))
    if any(handler.get_name() == _HANDLER_NAME for handler in root.handlers):
        return
    handler = logging.StreamHandler()
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root.addHandler(handler)
