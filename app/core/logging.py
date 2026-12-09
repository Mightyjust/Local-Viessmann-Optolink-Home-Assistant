"""Logging setup. Goes to stdout (journald under systemd, which handles rotation/limits)."""
from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%dT%H:%M:%S")
        )
        root.addHandler(handler)
    # never log request headers/tokens from the HTTP server
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def audit_logger(path: Path) -> logging.Logger:
    """Small rotating file (max ~1 MB total) for write audit records; also goes to the root log."""
    return _rotating_logger("audit", path)


def journal_logger(path: Path) -> logging.Logger:
    """State-change journal (pumps, burner, modes): one short line per change, tiny rotating file."""
    logger = _rotating_logger("journal", path)
    logger.propagate = False
    return logger


def _rotating_logger(name: str, path: Path) -> logging.Logger:
    logger = logging.getLogger(name)
    path = Path(path)
    for h in list(logger.handlers):
        if isinstance(h, logging.handlers.RotatingFileHandler):
            if Path(h.baseFilename) == path.resolve():
                return logger
            logger.removeHandler(h)
            h.close()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(path, maxBytes=512_000, backupCount=1, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%dT%H:%M:%S"))
        logger.addHandler(fh)
    except OSError:
        logger.warning("log file %s not writable, using main log only", path)
    return logger
