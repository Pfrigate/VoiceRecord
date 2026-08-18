"""Estimación de relación señal/ruido (SNR) y ruido de fondo en tiempo real.

El enfoque usado es intencionalmente ligero: no requiere un segmento de
"solo ruido" grabado a priori (poco práctico en una app interactiva), sino
que estima el piso de ruido y el nivel de señal a partir de percentiles de
la energía de bloques recientes. Se asume que, en una grabación de voz
típica, una fracción de los bloques corresponde a silencios/ruido de fondo
(percentil bajo) y otra fracción a voz activa (percentil alto).
"""

from __future__ import annotations

import collections
import dataclasses

import numpy as np

from audio.dsp import EPS, dbfs
from utils.logger import get_logger

logger = get_logger(__name__)


@dataclasses.dataclass(slots=True, frozen=True)
class SNRResult:
    """Resultado de una estimación de SNR."""

    snr_db: float
    noise_floor_dbfs: float
    signal_level_dbfs: float


class SNRCalculator:
    """Estima la SNR de forma incremental a partir de energías por bloque."""

    def __init__(
        self,
        history_size: int = 400,
        noise_percentile: float = 10.0,
        signal_percentile: float = 90.0,
    ) -> None:
        """Inicializa el calculador de SNR.

        Args:
            history_size: Número de bloques recientes a conservar para la
                estimación (ventana deslizante).
            noise_percentile: Percentil usado para aproximar el piso de
                ruido (bajo = más conservador).
            signal_percentile: Percentil usado para aproximar el nivel de
                señal (alto = más conservador).
        """
        self._history: collections.deque[float] = collections.deque(maxlen=history_size)
        self._noise_percentile = noise_percentile
        self._signal_percentile = signal_percentile

    def reset(self) -> None:
        """Descarta el historial acumulado (por ejemplo, al iniciar una nueva toma)."""
        self._history.clear()

    def update(self, frame_rms: float) -> SNRResult:
        """Incorpora el RMS de un nuevo bloque y devuelve la SNR estimada.

        Args:
            frame_rms: RMS lineal (0-1) del bloque más reciente.

        Returns:
            Estimación actualizada de SNR, piso de ruido y nivel de señal.
        """
        self._history.append(max(frame_rms, EPS))
        energies = np.fromiter(self._history, dtype=np.float64, count=len(self._history))

        noise_rms = float(np.percentile(energies, self._noise_percentile))
        signal_rms = float(np.percentile(energies, self._signal_percentile))

        noise_dbfs = dbfs(noise_rms)
        signal_dbfs = dbfs(signal_rms)

        return SNRResult(
            snr_db=signal_dbfs - noise_dbfs,
            noise_floor_dbfs=noise_dbfs,
            signal_level_dbfs=signal_dbfs,
        )
