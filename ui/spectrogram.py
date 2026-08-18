"""Widget de visualización de espectrograma en tiempo real."""

from __future__ import annotations

import base64
import io

import flet as ft
import matplotlib

matplotlib.use("Agg")  # backend no interactivo, seguro para hilos secundarios

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from audio.dsp import compute_spectrogram
from utils.logger import get_logger

logger = get_logger(__name__)

_BACKGROUND_COLOR = "#121212"

#: Muestras mínimas necesarias para calcular una FFT con sentido.
_MIN_SAMPLES = 256


class SpectrogramView:
    """Renderiza un espectrograma de magnitud logarítmica como imagen Flet."""

    def __init__(self, width: int = 900, height: int = 200) -> None:
        """Crea el widget con el tamaño (en píxeles) indicado.

        Args:
            width: Ancho del gráfico, en píxeles.
            height: Alto del gráfico, en píxeles.
        """
        self._figure, self._axes = plt.subplots(
            figsize=(width / 100, height / 100), dpi=100
        )
        self._reset_axes()
        self.image = ft.Image(width=width, height=height, fit=ft.ImageFit.CONTAIN)
        self.image.src_base64 = self._render_to_base64()

    def _reset_axes(self) -> None:
        """Restaura el estilo (tema oscuro, sin ejes) tras cada `clear()`."""
        self._figure.patch.set_facecolor(_BACKGROUND_COLOR)
        self._axes.set_facecolor(_BACKGROUND_COLOR)
        self._axes.axis("off")
        self._figure.subplots_adjust(left=0, right=1, top=1, bottom=0)

    def update(self, samples: np.ndarray, sample_rate: int) -> None:
        """Recalcula y redibuja el espectrograma para el buffer dado.

        Args:
            samples: Señal mono en punto flotante (ventana reciente de
                audio, típicamente 2-4 segundos).
            sample_rate: Frecuencia de muestreo de ``samples``, en Hz.
        """
        self._axes.clear()
        self._reset_axes()
        if samples.size >= _MIN_SAMPLES:
            freqs, times, magnitude_db = compute_spectrogram(samples, sample_rate)
            self._axes.pcolormesh(times, freqs, magnitude_db, shading="auto", cmap="magma")
        self.image.src_base64 = self._render_to_base64()

    def clear(self) -> None:
        """Limpia el gráfico (por ejemplo, al descartar una toma)."""
        self._axes.clear()
        self._reset_axes()
        self.image.src_base64 = self._render_to_base64()

    def _render_to_base64(self) -> str:
        """Serializa la figura actual a PNG y la codifica en base64."""
        buffer = io.BytesIO()
        self._figure.savefig(buffer, format="png", facecolor=self._figure.get_facecolor())
        buffer.seek(0)
        return base64.b64encode(buffer.read()).decode("ascii")
