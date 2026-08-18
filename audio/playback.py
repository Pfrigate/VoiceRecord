"""Reproducción de archivos WAV para revisar tomas grabadas."""

from __future__ import annotations

import threading
from collections.abc import Callable

import sounddevice as sd
import soundfile as sf

from utils.logger import get_logger

logger = get_logger(__name__)


class AudioPlaybackError(RuntimeError):
    """Error al reproducir un archivo de audio."""


class AudioPlayback:
    """Reproduce archivos WAV de forma asíncrona en el dispositivo de salida."""

    def __init__(self, device_index: int | None = None) -> None:
        """Inicializa el reproductor.

        Args:
            device_index: Índice del dispositivo de salida (``None`` = por
                defecto del sistema).
        """
        self._device_index = device_index
        self._lock = threading.Lock()
        self._is_playing = False

    @property
    def is_playing(self) -> bool:
        """Indica si hay una reproducción en curso."""
        with self._lock:
            return self._is_playing

    def play(self, path: str, on_finished: Callable[[], None] | None = None) -> None:
        """Inicia la reproducción asíncrona del archivo WAV en ``path``.

        Args:
            path: Ruta del archivo WAV a reproducir.
            on_finished: Callback opcional invocado cuando termina la
                reproducción (se ejecuta en un hilo secundario).

        Raises:
            AudioPlaybackError: Si el archivo no puede leerse o reproducirse.
        """
        try:
            data, samplerate = sf.read(path, dtype="float32", always_2d=True)
        except (OSError, RuntimeError) as exc:
            logger.error("No se pudo leer el archivo de audio %s: %s", path, exc)
            raise AudioPlaybackError(str(exc)) from exc

        try:
            sd.play(data, samplerate=samplerate, device=self._device_index)
        except sd.PortAudioError as exc:
            logger.error("No se pudo iniciar la reproducción: %s", exc)
            raise AudioPlaybackError(str(exc)) from exc

        with self._lock:
            self._is_playing = True

        threading.Thread(
            target=self._wait_and_notify, args=(on_finished,), name="PlaybackWaitThread", daemon=True
        ).start()

    def _wait_and_notify(self, on_finished: Callable[[], None] | None) -> None:
        """Espera a que termine la reproducción y notifica al callback."""
        sd.wait()
        with self._lock:
            self._is_playing = False
        if on_finished is not None:
            try:
                on_finished()
            except Exception:  # noqa: BLE001 - no dejar morir el hilo por un callback roto
                logger.exception("Error en el callback on_finished de reproducción")

    def stop(self) -> None:
        """Detiene inmediatamente cualquier reproducción en curso."""
        sd.stop()
        with self._lock:
            self._is_playing = False
