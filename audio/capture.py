"""Captura de audio en tiempo real desde un dispositivo de entrada a WAV.

El pipeline de captura se reparte en dos hilos para mantener el callback de
audio (gestionado por PortAudio) lo más liviano posible:

1. El callback de PortAudio copia cada bloque entrante en dos colas
   acotadas y retorna de inmediato, sin realizar I/O.
2. Un hilo escritor dedicado (:meth:`AudioCapture._writer_loop`) consume
   una de las colas y persiste los bloques en disco como WAV PCM sin
   compresión, usando :mod:`soundfile`.

La interfaz de usuario lee la segunda cola (``ui_queue``) a su propio ritmo
(aprox. cada 250 ms) para refrescar forma de onda, espectrograma y
medidores sin tocar nunca el hilo de audio directamente.
"""

from __future__ import annotations

import dataclasses
import queue
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd
import soundfile as sf

from utils.config import RecordingSettings
from utils.logger import get_logger

logger = get_logger(__name__)

_BIT_DEPTH_TO_SUBTYPE = {16: "PCM_16", 24: "PCM_24", 32: "PCM_32"}

#: Duración objetivo de cada bloque entregado por el callback de audio.
_BLOCK_DURATION_SECONDS = 0.05

#: Frecuencias candidatas usadas para sondear la frecuencia máxima soportada
#: por un dispositivo (PortAudio no expone este dato directamente).
_CANDIDATE_SAMPLE_RATES = (8_000, 16_000, 22_050, 32_000, 44_100, 48_000, 96_000, 192_000)


@dataclasses.dataclass(slots=True, frozen=True)
class DeviceInfo:
    """Metadatos de un dispositivo de entrada de audio disponible."""

    index: int
    name: str
    max_input_channels: int
    default_samplerate: float
    max_supported_samplerate: float


class AudioCaptureError(RuntimeError):
    """Error al iniciar o durante la captura de audio."""


class AudioCapture:
    """Captura audio desde un dispositivo de entrada y lo transmite a WAV."""

    def __init__(self, settings: RecordingSettings) -> None:
        """Inicializa la captura con los parámetros dados (aún no arranca).

        Args:
            settings: Parámetros de grabación (dispositivo, frecuencia,
                bits, canales).
        """
        self._settings = settings
        self._stream: sd.InputStream | None = None
        self._sound_file: sf.SoundFile | None = None

        self._write_queue: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=200)
        self._ui_queue: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=50)

        self._writer_thread: threading.Thread | None = None
        self._stop_event = threading.Event()

        self._is_recording = False
        self._start_time: float | None = None
        self._bytes_written = 0
        self._bytes_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Descubrimiento de dispositivos
    # ------------------------------------------------------------------

    @staticmethod
    def list_input_devices() -> list[DeviceInfo]:
        """Enumera los dispositivos de entrada de audio disponibles.

        Returns:
            Lista de :class:`DeviceInfo`, una por cada dispositivo con al
            menos un canal de entrada.
        """
        devices: list[DeviceInfo] = []
        try:
            raw_devices = sd.query_devices()
        except sd.PortAudioError as exc:
            logger.error("No se pudieron enumerar los dispositivos de audio: %s", exc)
            return devices

        for index, device in enumerate(raw_devices):
            if device.get("max_input_channels", 0) <= 0:
                continue
            max_rate = AudioCapture._probe_max_samplerate(index, device)
            devices.append(
                DeviceInfo(
                    index=index,
                    name=device.get("name", f"Dispositivo {index}"),
                    max_input_channels=int(device["max_input_channels"]),
                    default_samplerate=float(device.get("default_samplerate", 44_100.0)),
                    max_supported_samplerate=max_rate,
                )
            )
        return devices

    @staticmethod
    def _probe_max_samplerate(index: int, device: dict[str, Any]) -> float:
        """Sondea la frecuencia de muestreo más alta que acepta el dispositivo."""
        best = float(device.get("default_samplerate", 44_100.0))
        channels = max(1, int(device.get("max_input_channels", 1)))
        for rate in _CANDIDATE_SAMPLE_RATES:
            try:
                sd.check_input_settings(device=index, channels=channels, samplerate=rate)
            except Exception:  # noqa: BLE001 - sondeo best-effort, cualquier fallo = no soportado
                continue
            best = max(best, float(rate))
        return best

    # ------------------------------------------------------------------
    # Propiedades de estado
    # ------------------------------------------------------------------

    @property
    def is_recording(self) -> bool:
        """Indica si la captura está actualmente en curso."""
        return self._is_recording

    @property
    def elapsed_seconds(self) -> float:
        """Tiempo transcurrido desde el inicio de la grabación, en segundos."""
        if self._start_time is None:
            return 0.0
        return time.monotonic() - self._start_time

    @property
    def bytes_written(self) -> int:
        """Bytes de audio escritos en disco hasta el momento."""
        with self._bytes_lock:
            return self._bytes_written

    @property
    def ui_queue(self) -> "queue.Queue[np.ndarray]":
        """Cola de bloques de audio destinada a la actualización de la interfaz."""
        return self._ui_queue

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------

    def start(self, output_path: Path) -> None:
        """Inicia la grabación hacia ``output_path`` con los parámetros configurados.

        Args:
            output_path: Ruta del archivo WAV a crear.

        Raises:
            AudioCaptureError: Si el flujo de audio o el archivo no pueden abrirse.
        """
        if self._is_recording:
            raise AudioCaptureError("Ya hay una grabación en curso")

        settings = self._settings
        subtype = _BIT_DEPTH_TO_SUBTYPE.get(settings.bit_depth)
        if subtype is None:
            raise AudioCaptureError(f"Profundidad de bits no soportada: {settings.bit_depth}")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        blocksize = max(1, int(settings.sample_rate * _BLOCK_DURATION_SECONDS))

        try:
            self._sound_file = sf.SoundFile(
                str(output_path),
                mode="w",
                samplerate=settings.sample_rate,
                channels=settings.channels,
                subtype=subtype,
                format="WAV",
            )
            self._stream = sd.InputStream(
                samplerate=settings.sample_rate,
                channels=settings.channels,
                dtype="float32",
                blocksize=blocksize,
                device=settings.device_index,
                callback=self._audio_callback,
            )
        except (sd.PortAudioError, OSError) as exc:
            logger.error("No se pudo abrir el flujo de audio: %s", exc)
            self._cleanup_failed_start()
            raise AudioCaptureError(str(exc)) from exc

        self._stop_event.clear()
        self._bytes_written = 0
        self._writer_thread = threading.Thread(
            target=self._writer_loop, name="AudioWriterThread", daemon=True
        )
        self._writer_thread.start()

        try:
            self._stream.start()
        except sd.PortAudioError as exc:
            logger.error("No se pudo iniciar el flujo de audio: %s", exc)
            self._stop_event.set()
            self._cleanup_failed_start()
            raise AudioCaptureError(str(exc)) from exc

        self._is_recording = True
        self._start_time = time.monotonic()
        logger.info(
            "Grabación iniciada -> %s (%s Hz, %s bits, %s canal(es))",
            output_path,
            settings.sample_rate,
            settings.bit_depth,
            settings.channels,
        )

    def stop(self) -> None:
        """Detiene la grabación y vuelca a disco cualquier audio pendiente."""
        if not self._is_recording:
            return
        self._is_recording = False

        try:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        except sd.PortAudioError as exc:
            logger.warning("Error al detener el flujo de audio: %s", exc)
        finally:
            self._stream = None

        self._stop_event.set()
        if self._writer_thread is not None:
            self._writer_thread.join(timeout=5.0)
            self._writer_thread = None

        if self._sound_file is not None:
            self._sound_file.close()
            self._sound_file = None

        logger.info("Grabación detenida (%d bytes escritos)", self.bytes_written)

    def _cleanup_failed_start(self) -> None:
        """Libera recursos parcialmente inicializados tras un fallo en :meth:`start`."""
        if self._sound_file is not None:
            self._sound_file.close()
            self._sound_file = None
        self._stream = None

    # ------------------------------------------------------------------
    # Hilos internos
    # ------------------------------------------------------------------

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: Any,
        status: sd.CallbackFlags,
    ) -> None:
        """Callback de PortAudio: copia el bloque a las colas, sin bloquear.

        Se ejecuta en el hilo nativo gestionado por PortAudio; no debe
        realizar I/O ni operaciones costosas.
        """
        if status:
            logger.debug("Flags de estado del stream de entrada: %s", status)

        block = indata.copy()

        try:
            self._write_queue.put_nowait(block)
        except queue.Full:
            # Esta cola nunca debe perder datos en condiciones normales
            # (el hilo escritor la drena continuamente); si ocurre, es una
            # señal real de pérdida de audio grabado.
            logger.error("Cola de escritura llena: se descartaron muestras de audio grabado")

        try:
            self._ui_queue.put_nowait(block)
        except queue.Full:
            # La cola de UI sí puede perder el bloque más antiguo: solo
            # alimenta visualización, no el archivo final.
            try:
                self._ui_queue.get_nowait()
                self._ui_queue.put_nowait(block)
            except queue.Empty:
                pass

    def _writer_loop(self) -> None:
        """Consume bloques de ``_write_queue`` y los persiste en el archivo WAV."""
        while not (self._stop_event.is_set() and self._write_queue.empty()):
            try:
                block = self._write_queue.get(timeout=0.2)
            except queue.Empty:
                continue

            try:
                if self._sound_file is not None:
                    self._sound_file.write(block)
                    # block.size = frames * canales; se cuenta el tamaño real
                    # en disco (según la profundidad PCM configurada), no el
                    # tamaño del buffer float32 de origen.
                    pcm_bytes = block.size * (self._settings.bit_depth // 8)
                    with self._bytes_lock:
                        self._bytes_written += pcm_bytes
            except (OSError, RuntimeError) as exc:
                logger.error("Fallo al escribir bloque de audio: %s", exc)
