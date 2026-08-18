"""Widgets de medidores de nivel e indicadores de calidad (VU, RMS, Peak, SNR)."""

from __future__ import annotations

import flet as ft

from audio.analysis import QualityLevel

_QUALITY_COLORS: dict[QualityLevel, str] = {
    QualityLevel.EXCELLENT: "#22C55E",
    QualityLevel.GOOD: "#EAB308",
    QualityLevel.FAIR: "#F97316",
    QualityLevel.POOR: "#EF4444",
}

#: Rango de mapeo dBFS -> fracción [0, 1] usado por el VU meter.
_METER_MIN_DBFS = -60.0
_METER_MAX_DBFS = 0.0

_TEXT_COLOR = "#E0E0E0"
_WARNING_COLOR = "#F59E0B"


def _dbfs_to_fraction(value_dbfs: float) -> float:
    """Mapea un nivel en dBFS a una fracción 0-1 para barras de progreso."""
    clamped = max(_METER_MIN_DBFS, min(_METER_MAX_DBFS, value_dbfs))
    return (clamped - _METER_MIN_DBFS) / (_METER_MAX_DBFS - _METER_MIN_DBFS)


class MetersPanel:
    """Agrupa el VU meter y los indicadores numéricos de calidad."""

    def __init__(self) -> None:
        """Construye todos los controles del panel de medidores."""
        self.vu_bar = ft.ProgressBar(value=0.0, width=320, color="#00E5A0", bgcolor="#2A2A2A")
        self.rms_text = ft.Text("RMS: -- dB", size=14, color=_TEXT_COLOR)
        self.peak_text = ft.Text("Peak: -- dB", size=14, color=_TEXT_COLOR)
        self.dbfs_text = ft.Text("Nivel: -- dBFS", size=14, color=_TEXT_COLOR)
        self.snr_text = ft.Text("SNR: -- dB", size=14, color=_TEXT_COLOR)
        self.noise_text = ft.Text("Ruido de fondo: -- dBFS", size=14, color=_TEXT_COLOR)
        self.clipping_text = ft.Text("Muestras saturadas: 0", size=14, color=_TEXT_COLOR)
        self.quality_text = ft.Text("Estado: --", size=16, weight=ft.FontWeight.BOLD, color=_TEXT_COLOR)
        self.warnings_column = ft.Column(spacing=2)

        self.control = ft.Column(
            controls=[
                ft.Text("VU Meter", size=14, weight=ft.FontWeight.BOLD, color=_TEXT_COLOR),
                self.vu_bar,
                ft.Row([self.rms_text, self.peak_text, self.dbfs_text], spacing=24, wrap=True),
                ft.Row([self.snr_text, self.noise_text, self.clipping_text], spacing=24, wrap=True),
                self.quality_text,
                self.warnings_column,
            ],
            spacing=8,
        )

    def update_levels(self, rms_dbfs: float, peak_dbfs: float, current_dbfs: float) -> None:
        """Actualiza el VU meter y los textos de RMS/Peak/nivel instantáneo.

        Args:
            rms_dbfs: RMS acumulado de la sesión, en dBFS.
            peak_dbfs: Pico máximo acumulado de la sesión, en dBFS.
            current_dbfs: Nivel RMS instantáneo del último bloque, en dBFS
                (alimenta el VU meter).
        """
        self.vu_bar.value = _dbfs_to_fraction(current_dbfs)
        self.rms_text.value = f"RMS: {rms_dbfs:.1f} dB"
        self.peak_text.value = f"Peak: {peak_dbfs:.1f} dB"
        self.dbfs_text.value = f"Nivel: {current_dbfs:.1f} dBFS"

    def update_snr(self, snr_db: float, noise_floor_dbfs: float) -> None:
        """Actualiza los textos de SNR y ruido de fondo."""
        self.snr_text.value = f"SNR: {snr_db:.1f} dB"
        self.noise_text.value = f"Ruido de fondo: {noise_floor_dbfs:.1f} dBFS"

    def update_clipping(self, clipped_samples: int) -> None:
        """Actualiza el contador de muestras saturadas."""
        self.clipping_text.value = f"Muestras saturadas: {clipped_samples}"

    def update_quality(self, level: QualityLevel) -> None:
        """Actualiza el indicador global de calidad (🟢🟡🟠🔴)."""
        self.quality_text.value = f"Estado: {level.emoji} {level.value}"
        self.quality_text.color = _QUALITY_COLORS[level]

    def update_warnings(self, warnings: list[str]) -> None:
        """Reemplaza la lista de advertencias mostradas al usuario."""
        self.warnings_column.controls = [
            ft.Text(f"⚠ {message}", size=12, color=_WARNING_COLOR) for message in warnings
        ]

    def reset(self) -> None:
        """Restaura el panel a su estado inicial (sin datos)."""
        self.vu_bar.value = 0.0
        self.rms_text.value = "RMS: -- dB"
        self.peak_text.value = "Peak: -- dB"
        self.dbfs_text.value = "Nivel: -- dBFS"
        self.snr_text.value = "SNR: -- dB"
        self.noise_text.value = "Ruido de fondo: -- dBFS"
        self.clipping_text.value = "Muestras saturadas: 0"
        self.quality_text.value = "Estado: --"
        self.quality_text.color = _TEXT_COLOR
        self.warnings_column.controls = []
