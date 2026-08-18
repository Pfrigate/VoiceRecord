"""Panel de configuración: selección de dispositivo y parámetros de grabación."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from audio.capture import DeviceInfo
from utils.config import AppConfig, BitDepth, ChannelMode, SampleRate

_SAMPLE_RATES: list[int] = [int(r) for r in SampleRate]
_BIT_DEPTHS: list[int] = [int(b) for b in BitDepth]

_LABEL_COLOR = "#9CA3AF"


class SettingsPanel:
    """Encapsula todos los controles de configuración de grabación y calidad."""

    def __init__(
        self,
        config: AppConfig,
        devices: list[DeviceInfo],
        on_device_change: Callable[[int], None] | None = None,
    ) -> None:
        """Construye el panel a partir de la configuración y dispositivos dados.

        Args:
            config: Configuración inicial (valores por defecto de los controles).
            devices: Dispositivos de entrada disponibles.
            on_device_change: Callback invocado con el nuevo índice de
                dispositivo cuando el usuario cambia la selección.
        """
        self._config = config
        self._devices: dict[int, DeviceInfo] = {d.index: d for d in devices}
        self._on_device_change = on_device_change

        default_device = (
            config.recording.device_index
            if config.recording.device_index in self._devices
            else (devices[0].index if devices else None)
        )

        self.device_dropdown = ft.Dropdown(
            label="Dispositivo",
            width=340,
            options=[ft.dropdown.Option(str(d.index), d.name) for d in devices],
            value=str(default_device) if default_device is not None else None,
            on_change=self._handle_device_change,
        )
        self.device_info_text = ft.Text("", size=11, color=_LABEL_COLOR)

        self.samplerate_dropdown = ft.Dropdown(
            label="Frecuencia (Hz)",
            width=160,
            options=[ft.dropdown.Option(str(rate)) for rate in _SAMPLE_RATES],
            value=str(config.recording.sample_rate),
        )
        self.bitdepth_dropdown = ft.Dropdown(
            label="Bits",
            width=120,
            options=[ft.dropdown.Option(str(bits)) for bits in _BIT_DEPTHS],
            value=str(config.recording.bit_depth),
        )
        self.channels_dropdown = ft.Dropdown(
            label="Canal",
            width=150,
            options=[
                ft.dropdown.Option(str(int(ChannelMode.MONO)), "Mono"),
                ft.dropdown.Option(str(int(ChannelMode.STEREO)), "Estéreo"),
            ],
            value=str(config.recording.channels),
        )

        self.max_duration_field = ft.TextField(
            label="Duración máxima (s)",
            width=170,
            value=str(config.recording.max_duration_seconds),
        )
        self.output_dir_field = ft.TextField(
            label="Carpeta de almacenamiento",
            width=440,
            value=config.recording.output_directory,
        )
        self.filename_pattern_field = ft.TextField(
            label="Nombre de archivo (usa {timestamp})",
            width=300,
            value=config.recording.filename_pattern,
        )

        self.clipping_threshold_field = ft.TextField(
            label="Umbral de clipping",
            width=170,
            value=str(config.thresholds.clipping_threshold),
        )
        self.min_rms_field = ft.TextField(
            label="RMS mínimo (dBFS)",
            width=170,
            value=str(config.thresholds.min_rms_dbfs),
        )
        self.min_snr_field = ft.TextField(
            label="SNR mínimo (dB)",
            width=170,
            value=str(config.thresholds.min_snr_db),
        )

        self._update_device_info()

    # ------------------------------------------------------------------
    # Eventos internos
    # ------------------------------------------------------------------

    def _handle_device_change(self, e: ft.ControlEvent) -> None:
        """Refresca la info del dispositivo y notifica al callback externo."""
        self._update_device_info()
        if self._on_device_change is not None and self.device_dropdown.value is not None:
            self._on_device_change(int(self.device_dropdown.value))

    def _update_device_info(self) -> None:
        """Actualiza la línea informativa (canales, frecuencias) del dispositivo activo."""
        if self.device_dropdown.value is None:
            self.device_info_text.value = "No hay dispositivos de entrada disponibles"
            return
        device = self._devices.get(int(self.device_dropdown.value))
        if device is None:
            self.device_info_text.value = ""
            return
        self.device_info_text.value = (
            f"Canales soportados: {device.max_input_channels} · "
            f"Frecuencia predeterminada: {device.default_samplerate:.0f} Hz · "
            f"Frecuencia máxima: {device.max_supported_samplerate:.0f} Hz"
        )

    # ------------------------------------------------------------------
    # Construcción de layout
    # ------------------------------------------------------------------

    def build(self) -> ft.Control:
        """Construye y devuelve el layout completo del panel."""
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row([self.device_dropdown], wrap=True),
                    self.device_info_text,
                    ft.Row(
                        [self.samplerate_dropdown, self.bitdepth_dropdown, self.channels_dropdown],
                        wrap=True,
                        spacing=12,
                    ),
                    ft.Divider(color="#2A2A2A"),
                    ft.Row(
                        [self.max_duration_field, self.filename_pattern_field],
                        wrap=True,
                        spacing=12,
                    ),
                    self.output_dir_field,
                    ft.Row(
                        [self.clipping_threshold_field, self.min_rms_field, self.min_snr_field],
                        wrap=True,
                        spacing=12,
                    ),
                ],
                spacing=10,
            ),
            padding=14,
            bgcolor="#1A1A1A",
            border_radius=10,
        )

    # ------------------------------------------------------------------
    # Lectura de valores
    # ------------------------------------------------------------------

    def read_recording_settings(self) -> tuple[int | None, int, int, int]:
        """Lee del formulario ``(device_index, sample_rate, bit_depth, channels)``."""
        device_index = int(self.device_dropdown.value) if self.device_dropdown.value else None
        sample_rate = int(self.samplerate_dropdown.value or SampleRate.SR_16000)
        bit_depth = int(self.bitdepth_dropdown.value or BitDepth.BITS_16)
        channels = int(self.channels_dropdown.value or ChannelMode.MONO)
        return device_index, sample_rate, bit_depth, channels

    def read_thresholds(self) -> tuple[float, float, float]:
        """Lee del formulario ``(clipping_threshold, min_rms_dbfs, min_snr_db)``."""
        clipping = self._parse_float(
            self.clipping_threshold_field.value, self._config.thresholds.clipping_threshold
        )
        min_rms = self._parse_float(self.min_rms_field.value, self._config.thresholds.min_rms_dbfs)
        min_snr = self._parse_float(self.min_snr_field.value, self._config.thresholds.min_snr_db)
        return clipping, min_rms, min_snr

    def read_misc(self) -> tuple[float, str, str]:
        """Lee del formulario ``(max_duration_seconds, output_directory, filename_pattern)``."""
        max_duration = self._parse_float(
            self.max_duration_field.value, self._config.recording.max_duration_seconds
        )
        output_dir = self.output_dir_field.value or self._config.recording.output_directory
        pattern = self.filename_pattern_field.value or self._config.recording.filename_pattern
        return max_duration, output_dir, pattern

    @staticmethod
    def _parse_float(raw_value: str | None, fallback: float) -> float:
        """Convierte un texto a ``float``, devolviendo ``fallback`` si no es válido."""
        try:
            return float(raw_value) if raw_value is not None else fallback
        except ValueError:
            return fallback
