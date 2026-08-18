"""Controlador principal: orquesta captura, análisis y widgets de la interfaz.

:class:`RecorderController` es el pegamento entre el pipeline de audio
(:mod:`audio.capture`, :mod:`audio.analysis`, :mod:`audio.snr`,
:mod:`audio.playback`) y los widgets Flet (:mod:`ui.waveform`,
:mod:`ui.spectrogram`, :mod:`ui.meters`, :mod:`ui.settings`). Implementa
una máquina de estados simple (Inactivo → Grabando → Revisión) y refresca
la interfaz desde un hilo secundario dedicado, sin bloquear nunca el hilo
principal de Flet.
"""

from __future__ import annotations

import queue
import threading
import time
from datetime import datetime
from pathlib import Path

import flet as ft
import numpy as np

from audio.analysis import AudioAnalyzer, BlockMetrics, QualityLevel
from audio.capture import AudioCapture, AudioCaptureError, DeviceInfo
from audio.playback import AudioPlayback, AudioPlaybackError
from audio.snr import SNRCalculator, SNRResult
from ui.meters import MetersPanel
from ui.settings import SettingsPanel
from ui.spectrogram import SpectrogramView
from ui.waveform import WaveformView
from utils.config import AppConfig, QualityThresholds, RecordingSettings, save_config
from utils.logger import get_logger

logger = get_logger(__name__)

#: Intervalo objetivo de refresco de la interfaz durante la grabación.
_UI_REFRESH_INTERVAL_SECONDS = 0.25

#: Ventana de historial mostrada en la forma de onda.
_WAVEFORM_HISTORY_SECONDS = 4.0

#: Ventana de historial usada para calcular el espectrograma.
_SPECTROGRAM_HISTORY_SECONDS = 3.0

_STATUS_COLOR = "#E0E0E0"


class RecorderController:
    """Conecta la captura/análisis de audio con los widgets Flet."""

    def __init__(self, page: ft.Page, config: AppConfig, devices: list[DeviceInfo]) -> None:
        """Inicializa el controlador y todos sus sub-widgets.

        Args:
            page: Página Flet activa (necesaria para ``page.update()``).
            config: Configuración inicial de la aplicación.
            devices: Dispositivos de entrada disponibles.
        """
        self._page = page
        self._config = config

        self.settings_panel = SettingsPanel(config, devices, on_device_change=self._on_device_change)
        self.waveform_view = WaveformView()
        self.spectrogram_view = SpectrogramView()
        self.meters_panel = MetersPanel()

        self._capture: AudioCapture | None = None
        self._playback = AudioPlayback()
        self._analyzer = AudioAnalyzer(clipping_threshold=config.thresholds.clipping_threshold)
        self._snr_calculator = SNRCalculator()

        self._staging_path: Path | None = None
        self._final_path: Path | None = None
        self._sample_rate: int = config.recording.sample_rate

        self._update_thread: threading.Thread | None = None
        self._stop_ui_thread = threading.Event()
        self._waveform_buffer: np.ndarray = np.zeros(0, dtype=np.float32)

        self._build_controls()

    # ------------------------------------------------------------------
    # Construcción de controles y layout
    # ------------------------------------------------------------------

    def _build_controls(self) -> None:
        """Crea botones y textos de estado (aún sin ubicar en el layout)."""
        self.record_button = ft.ElevatedButton(
            "● Grabar", on_click=self._handle_record, bgcolor="#DC2626", color="white"
        )
        self.stop_button = ft.ElevatedButton("■ Detener", on_click=self._handle_stop, disabled=True)
        self.play_button = ft.ElevatedButton("▶ Reproducir", on_click=self._handle_play, disabled=True)
        self.delete_button = ft.ElevatedButton("🗑 Eliminar", on_click=self._handle_delete, disabled=True)
        self.save_button = ft.ElevatedButton("💾 Guardar", on_click=self._handle_save, disabled=True)

        self.status_text = ft.Text("Estado: Inactivo", size=14, color=_STATUS_COLOR)
        self.elapsed_text = ft.Text("Tiempo: 00:00", size=14, color=_STATUS_COLOR)
        self.filesize_text = ft.Text("Tamaño: 0 KB", size=14, color=_STATUS_COLOR)

    def build(self) -> ft.Control:
        """Construye y devuelve el layout completo de la página."""
        controls_row = ft.Row(
            [self.record_button, self.stop_button, self.play_button, self.delete_button, self.save_button],
            spacing=12,
            wrap=True,
        )
        status_row = ft.Row([self.status_text, self.elapsed_text, self.filesize_text], spacing=24, wrap=True)

        return ft.Column(
            controls=[
                self.settings_panel.build(),
                ft.Divider(color="#2A2A2A"),
                controls_row,
                status_row,
                ft.Divider(color="#2A2A2A"),
                ft.Text("Forma de onda", size=14, weight=ft.FontWeight.BOLD, color=_STATUS_COLOR),
                ft.Container(self.waveform_view.image, bgcolor="#121212", border_radius=8),
                ft.Text("Espectrograma", size=14, weight=ft.FontWeight.BOLD, color=_STATUS_COLOR),
                ft.Container(self.spectrogram_view.image, bgcolor="#121212", border_radius=8),
                ft.Divider(color="#2A2A2A"),
                ft.Container(self.meters_panel.control, padding=14, bgcolor="#1A1A1A", border_radius=10),
            ],
            spacing=14,
            scroll=ft.ScrollMode.AUTO,
        )

    # ------------------------------------------------------------------
    # Lectura de configuración desde el formulario
    # ------------------------------------------------------------------

    def _current_recording_settings(self) -> RecordingSettings:
        """Construye ``RecordingSettings`` a partir de los valores actuales del formulario."""
        device_index, sample_rate, bit_depth, channels = self.settings_panel.read_recording_settings()
        max_duration, output_dir, pattern = self.settings_panel.read_misc()
        return RecordingSettings(
            device_index=device_index,
            sample_rate=sample_rate,
            bit_depth=bit_depth,
            channels=channels,
            max_duration_seconds=max_duration,
            output_directory=output_dir,
            filename_pattern=pattern,
        )

    def _current_thresholds(self) -> QualityThresholds:
        """Construye ``QualityThresholds`` combinando el formulario con la config base."""
        clipping, min_rms, min_snr = self.settings_panel.read_thresholds()
        base = self._config.thresholds
        return QualityThresholds(
            clipping_threshold=clipping,
            min_rms_dbfs=min_rms,
            max_rms_dbfs=base.max_rms_dbfs,
            min_snr_db=min_snr,
            max_silence_seconds=base.max_silence_seconds,
            max_background_noise_dbfs=base.max_background_noise_dbfs,
        )

    def _on_device_change(self, device_index: int) -> None:
        """Callback invocado cuando el usuario cambia el dispositivo de entrada."""
        logger.info("Dispositivo de entrada seleccionado: índice %d", device_index)
        self._page.update()

    # ------------------------------------------------------------------
    # Manejadores de botones
    # ------------------------------------------------------------------

    def _handle_record(self, _: ft.ControlEvent) -> None:
        """Inicia una nueva grabación."""
        if self._capture is not None and self._capture.is_recording:
            return

        settings = self._current_recording_settings()
        thresholds = self._current_thresholds()

        self._analyzer = AudioAnalyzer(clipping_threshold=thresholds.clipping_threshold)
        self._snr_calculator = SNRCalculator()
        self._sample_rate = settings.sample_rate
        self._waveform_buffer = np.zeros(0, dtype=np.float32)
        self.meters_panel.reset()

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        try:
            filename = settings.filename_pattern.format(timestamp=timestamp)
        except (KeyError, IndexError):
            filename = f"voice_{timestamp}"
        self._staging_path = Path(settings.output_directory) / f"{filename}.tmp.wav"
        self._final_path = Path(settings.output_directory) / f"{filename}.wav"

        self._capture = AudioCapture(settings)
        try:
            self._capture.start(self._staging_path)
        except AudioCaptureError as exc:
            logger.error("No se pudo iniciar la grabación: %s", exc)
            self.status_text.value = f"Estado: ❌ Error al iniciar ({exc})"
            self._page.update()
            return

        self.status_text.value = "Estado: 🔴 Grabando"
        self._refresh_button_states()
        self._page.update()

        self._stop_ui_thread.clear()
        self._update_thread = threading.Thread(
            target=self._ui_update_loop, name="UIUpdateThread", daemon=True
        )
        self._update_thread.start()

    def _handle_stop(self, _: ft.ControlEvent) -> None:
        """Detiene la grabación en curso y pasa al estado de revisión."""
        if self._capture is None or not self._capture.is_recording:
            return

        self._capture.stop()
        self._stop_ui_thread.set()
        if self._update_thread is not None:
            self._update_thread.join(timeout=2.0)
            self._update_thread = None

        self.status_text.value = "Estado: ⏸ Detenido (revise antes de guardar)"
        self._refresh_button_states()
        self._page.update()

    def _handle_play(self, _: ft.ControlEvent) -> None:
        """Reproduce la toma actualmente en revisión."""
        if self._staging_path is None or not self._staging_path.exists():
            return
        try:
            self._playback.play(str(self._staging_path), on_finished=self._on_playback_finished)
            self.status_text.value = "Estado: ▶ Reproduciendo"
            self._page.update()
        except AudioPlaybackError as exc:
            self.status_text.value = f"Estado: ❌ Error al reproducir ({exc})"
            self._page.update()

    def _on_playback_finished(self) -> None:
        """Callback ejecutado (en un hilo secundario) al terminar la reproducción."""
        self.status_text.value = "Estado: ⏸ Detenido (revise antes de guardar)"
        try:
            self._page.update()
        except Exception:  # noqa: BLE001 - la página pudo haberse cerrado
            logger.debug("No se pudo actualizar la página tras finalizar la reproducción")

    def _handle_delete(self, _: ft.ControlEvent) -> None:
        """Descarta la toma en revisión sin guardarla."""
        if self._staging_path is not None and self._staging_path.exists():
            try:
                self._staging_path.unlink()
            except OSError as exc:
                logger.warning("No se pudo eliminar el archivo temporal: %s", exc)

        self._staging_path = None
        self._final_path = None
        self.waveform_view.clear()
        self.spectrogram_view.clear()
        self.meters_panel.reset()

        self.status_text.value = "Estado: Inactivo"
        self.elapsed_text.value = "Tiempo: 00:00"
        self.filesize_text.value = "Tamaño: 0 KB"
        self._refresh_button_states()
        self._page.update()

    def _handle_save(self, _: ft.ControlEvent) -> None:
        """Confirma la toma en revisión, renombrándola a su nombre final."""
        if self._staging_path is None or self._final_path is None:
            return
        if not self._staging_path.exists():
            logger.warning("El archivo temporal no existe; no se puede guardar")
            return

        try:
            self._staging_path.replace(self._final_path)
        except OSError as exc:
            logger.error("No se pudo guardar la grabación: %s", exc)
            self.status_text.value = f"Estado: ❌ Error al guardar ({exc})"
            self._page.update()
            return

        save_config(self._config)
        logger.info("Grabación guardada en %s", self._final_path)
        self.status_text.value = f"Estado: ✅ Guardado en {self._final_path.name}"
        self._staging_path = None
        self._final_path = None
        self._refresh_button_states()
        self._page.update()

    def _refresh_button_states(self) -> None:
        """Habilita/deshabilita botones según el estado actual de la máquina de estados."""
        is_recording = self._capture is not None and self._capture.is_recording
        has_staged_take = self._staging_path is not None and self._staging_path.exists()

        self.record_button.disabled = is_recording or has_staged_take
        self.stop_button.disabled = not is_recording
        self.play_button.disabled = is_recording or not has_staged_take
        self.delete_button.disabled = is_recording or not has_staged_take
        self.save_button.disabled = is_recording or not has_staged_take

    # ------------------------------------------------------------------
    # Bucle de actualización de interfaz (hilo secundario)
    # ------------------------------------------------------------------

    def _ui_update_loop(self) -> None:
        """Consume la cola de UI de la captura y refresca los widgets periódicamente."""
        assert self._capture is not None
        ui_queue = self._capture.ui_queue

        last_refresh = 0.0
        last_metrics: BlockMetrics | None = None
        last_snr: SNRResult | None = None

        while not self._stop_ui_thread.is_set() or not ui_queue.empty():
            try:
                block = ui_queue.get(timeout=0.1)
            except queue.Empty:
                if self._stop_ui_thread.is_set():
                    break
                continue

            mono = block if block.ndim == 1 else block.mean(axis=1)
            last_metrics = self._analyzer.analyze_block(mono, self._sample_rate)
            last_snr = self._snr_calculator.update(last_metrics.rms)

            self._append_to_waveform_buffer(mono)

            now = time.monotonic()
            if now - last_refresh >= _UI_REFRESH_INTERVAL_SECONDS:
                last_refresh = now
                if not self._refresh_ui(last_metrics, last_snr):
                    return  # se alcanzó la duración máxima; el hilo ya terminó su trabajo

        try:
            self._refresh_ui(last_metrics, last_snr, final=True)
        except Exception:  # noqa: BLE001 - no dejar morir el hilo por un error de renderizado
            logger.exception("Error durante el refresco final de la interfaz")

    def _append_to_waveform_buffer(self, mono: np.ndarray) -> None:
        """Añade muestras al buffer de forma de onda, recortando el historial antiguo."""
        self._waveform_buffer = np.concatenate([self._waveform_buffer, mono])
        max_samples = int(_WAVEFORM_HISTORY_SECONDS * self._sample_rate)
        if self._waveform_buffer.size > max_samples:
            self._waveform_buffer = self._waveform_buffer[-max_samples:]

    def _refresh_ui(
        self,
        metrics: BlockMetrics | None,
        snr_result: SNRResult | None,
        final: bool = False,
    ) -> bool:
        """Actualiza todos los widgets visuales con el estado más reciente.

        Returns:
            ``False`` si la grabación se detuvo automáticamente por haber
            alcanzado la duración máxima (el llamador no debe seguir
            iterando), ``True`` en caso contrario.
        """
        thresholds = self._current_thresholds()

        self.waveform_view.update(self._waveform_buffer)
        spectro_window = int(_SPECTROGRAM_HISTORY_SECONDS * self._sample_rate)
        self.spectrogram_view.update(self._waveform_buffer[-spectro_window:], self._sample_rate)

        if metrics is not None:
            self.meters_panel.update_levels(
                rms_dbfs=self._analyzer.session.rms_dbfs,
                peak_dbfs=self._analyzer.session.peak_dbfs,
                current_dbfs=metrics.rms_dbfs,
            )
            self.meters_panel.update_clipping(self._analyzer.session.clipped_samples)

        if snr_result is not None:
            self.meters_panel.update_snr(snr_result.snr_db, snr_result.noise_floor_dbfs)
            quality = self._evaluate_quality(snr_result.snr_db, thresholds)
            self.meters_panel.update_quality(quality)
            warnings = self._build_warnings(snr_result, thresholds)
            self.meters_panel.update_warnings(warnings)

        self._update_status_counters()

        if not final and self._capture is not None and self._capture.is_recording:
            max_duration = self._current_recording_settings().max_duration_seconds
            if self._capture.elapsed_seconds >= max_duration:
                logger.info("Duración máxima alcanzada; deteniendo grabación automáticamente")
                self._auto_stop()
                return False

        self._safe_page_update()
        return True

    def _update_status_counters(self) -> None:
        """Actualiza los textos de tiempo transcurrido y tamaño de archivo."""
        if self._capture is None:
            return
        elapsed = self._capture.elapsed_seconds
        minutes, seconds = divmod(int(elapsed), 60)
        self.elapsed_text.value = f"Tiempo: {minutes:02d}:{seconds:02d}"

        size_kb = self._capture.bytes_written / 1024
        self.filesize_text.value = f"Tamaño: {size_kb:,.0f} KB"

    def _auto_stop(self) -> None:
        """Detiene la grabación automáticamente al alcanzar la duración máxima."""
        if self._capture is not None and self._capture.is_recording:
            self._capture.stop()
        self._stop_ui_thread.set()
        self.status_text.value = "Estado: ⏸ Duración máxima alcanzada"
        self._refresh_button_states()
        self._safe_page_update()

    def _safe_page_update(self) -> None:
        """Llama a ``page.update()`` tolerando que la página ya no esté disponible."""
        try:
            self._page.update()
        except Exception:  # noqa: BLE001 - la ventana pudo haberse cerrado
            logger.debug("No se pudo actualizar la página (posiblemente ya cerrada)")

    # ------------------------------------------------------------------
    # Evaluación de calidad
    # ------------------------------------------------------------------

    def _evaluate_quality(self, snr_db: float, thresholds: QualityThresholds) -> QualityLevel:
        """Deriva un nivel de calidad global a partir de las métricas de sesión."""
        session = self._analyzer.session
        if session.clipped_samples > 0:
            return QualityLevel.POOR
        if snr_db < thresholds.min_snr_db:
            return QualityLevel.POOR if snr_db < thresholds.min_snr_db - 10 else QualityLevel.FAIR
        if session.rms_dbfs < thresholds.min_rms_dbfs or session.rms_dbfs > thresholds.max_rms_dbfs:
            return QualityLevel.FAIR
        if snr_db >= thresholds.min_snr_db + 15:
            return QualityLevel.EXCELLENT
        return QualityLevel.GOOD

    def _build_warnings(self, snr_result: SNRResult, thresholds: QualityThresholds) -> list[str]:
        """Construye la lista de advertencias activas según las métricas actuales."""
        warnings: list[str] = []
        session = self._analyzer.session

        if session.clipped_samples > 0:
            warnings.append(f"Clipping detectado ({session.clipped_samples} muestras saturadas)")
        if session.rms_dbfs < thresholds.min_rms_dbfs:
            warnings.append("Nivel de grabación demasiado bajo")
        if session.rms_dbfs > thresholds.max_rms_dbfs:
            warnings.append("Nivel de grabación demasiado alto")
        if snr_result.snr_db < thresholds.min_snr_db:
            warnings.append(
                f"SNR bajo el umbral configurado ({snr_result.snr_db:.1f} dB < {thresholds.min_snr_db:.1f} dB)"
            )
        if snr_result.noise_floor_dbfs > thresholds.max_background_noise_dbfs:
            warnings.append("Nivel de ruido ambiente elevado")
        if session.max_consecutive_silence >= thresholds.max_silence_seconds:
            warnings.append(f"Silencio prolongado detectado ({session.max_consecutive_silence:.1f} s)")

        return warnings

    # ------------------------------------------------------------------
    # Cierre de la aplicación
    # ------------------------------------------------------------------

    def shutdown(self) -> None:
        """Detiene cualquier captura/reproducción activa antes de cerrar la app."""
        self._stop_ui_thread.set()
        if self._capture is not None and self._capture.is_recording:
            self._capture.stop()
        self._playback.stop()
        if self._update_thread is not None:
            self._update_thread.join(timeout=2.0)
