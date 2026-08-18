"""Configuración centralizada de logging para toda la aplicación.

Expone un único punto de entrada, :func:`get_logger`, que configura de
forma perezosa (una sola vez) un logger raíz ``voicerecord`` con salida a
archivo rotativo y a consola, y devuelve loggers hijos namespaced por
módulo (``voicerecord.audio.capture``, ``voicerecord.ui.recorder``, ...).
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

_LOG_DIR = Path.home() / ".voicerecord" / "logs"
_LOG_FILE = _LOG_DIR / "voicerecord.log"
_ROOT_LOGGER_NAME = "voicerecord"
_MAX_BYTES = 2_000_000
_BACKUP_COUNT = 5

_configured = False


def _configure_root_logger() -> None:
    """Configura el logger raíz una única vez (idempotente)."""
    global _configured
    if _configured:
        return

    root = logging.getLogger(_ROOT_LOGGER_NAME)
    root.setLevel(logging.DEBUG)
    root.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    try:
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            _LOG_FILE,
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    except OSError:
        # Si no se puede escribir en disco (permisos, disco lleno, etc.)
        # continuamos solo con salida por consola en lugar de fallar.
        pass

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    _configured = True


def get_logger(name: str) -> logging.Logger:
    """Devuelve un logger namespaced bajo la jerarquía ``voicerecord``.

    Args:
        name: Nombre del módulo solicitante, típicamente ``__name__``.

    Returns:
        Instancia de :class:`logging.Logger` lista para usar.
    """
    _configure_root_logger()
    return logging.getLogger(f"{_ROOT_LOGGER_NAME}.{name}")
