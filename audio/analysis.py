"""Análisis de calidad de audio en tiempo real (RMS, pico, dBFS, clipping).

Este módulo separa dos niveles de métrica:

- :class:`BlockMetrics`: valores instantáneos de un único bloque de audio
  (útil para el VU meter y para decisiones en tiempo real).
- :class:`SessionMetrics`: valores acumulados desde el inicio de la toma
  actual (útil para evaluar la calidad global de la grabación).
"""

from __future__ import annotations

import dataclasses
from enum import Enum

import numpy as np

from audio.dsp import EPS, dbfs, to_mono
from utils.logger import get_logger

logger = get_logger(__name__)


class QualityLevel(str, Enum):
    """Nivel de calidad subjetivo global de una grabación."""

    EXCELLENT = "Excelente"
    GOOD = "Buena"
    FAIR = "Regular"
    POOR = "Mala"

    @property
    def emoji(self) -> str:
        """Emoji asociado al nivel, para mostrar en la interfaz."""
        return {
            QualityLevel.EXCELLENT: "🟢",
            QualityLevel.GOOD: "🟡",
            QualityLevel.FAIR: "🟠",
            QualityLevel.POOR: "🔴",
        }[self]


@dataclasses.dataclass(slots=True, frozen=True)
class BlockMetrics:
    """Métricas calculadas para un único bloque de audio."""

    rms: float
    peak: float
    rms_dbfs: float
    peak_dbfs: float
    clipped_samples: int
    is_clipping: bool
    is_silent: bool


@dataclasses.dataclass(slots=True)
class SessionMetrics:
    """Métricas acumuladas a lo largo de toda una sesión de grabación."""

    total_samples: int = 0
    sum_squares: float = 0.0
    peak: float = 0.0
    clipped_samples: int = 0
    silence_seconds: float = 0.0
    max_consecutive_silence: float = 0.0
    _current_silence_run: float = dataclasses.field(default=0.0, init=False, repr=False)

    @property
    def average_energy(self) -> float:
        """Energía promedio (potencia media) de toda la sesión."""
        if self.total_samples == 0:
            return 0.0
        return self.sum_squares / self.total_samples

    @property
    def rms(self) -> float:
        """RMS acumulado de toda la sesión."""
        return float(np.sqrt(self.average_energy + EPS))

    @property
    def rms_dbfs(self) -> float:
        """RMS acumulado, en dBFS."""
        return dbfs(self.rms)

    @property
    def peak_dbfs(self) -> float:
        """Pico máximo detectado en toda la sesión, en dBFS."""
        return dbfs(self.peak)


class AudioAnalyzer:
    """Calcula métricas de calidad en tiempo real y las acumula por sesión."""

    def __init__(
        self,
        clipping_threshold: float = 0.98,
        silence_threshold_dbfs: float = -50.0,
    ) -> None:
        """Inicializa el analizador.

        Args:
            clipping_threshold: Amplitud absoluta a partir de la cual una
                muestra se considera saturada.
            silence_threshold_dbfs: Nivel RMS por debajo del cual un bloque
                se considera silencio.
        """
        self._clipping_threshold = clipping_threshold
        self._silence_threshold_dbfs = silence_threshold_dbfs
        self.session = SessionMetrics()

    def reset(self) -> None:
        """Reinicia las métricas acumuladas (por ejemplo, al iniciar una nueva toma)."""
        self.session = SessionMetrics()

    def analyze_block(self, block: np.ndarray, sample_rate: int) -> BlockMetrics:
        """Analiza un bloque de audio y actualiza las métricas de sesión.

        Args:
            block: Bloque de audio mono o multicanal, en punto flotante
                ``[-1, 1]``.
            sample_rate: Frecuencia de muestreo del bloque, en Hz.

        Returns:
            Métricas instantáneas calculadas para este bloque.
        """
        mono = to_mono(block)
        rms = float(np.sqrt(np.mean(np.square(mono)) + EPS)) if mono.size else 0.0
        peak = float(np.max(np.abs(mono))) if mono.size else 0.0
        clipped = int(np.sum(np.abs(mono) >= self._clipping_threshold))
        rms_db = dbfs(rms)
        is_silent = rms_db < self._silence_threshold_dbfs

        self._update_session(mono, peak, clipped, is_silent, sample_rate)

        return BlockMetrics(
            rms=rms,
            peak=peak,
            rms_dbfs=rms_db,
            peak_dbfs=dbfs(peak),
            clipped_samples=clipped,
            is_clipping=clipped > 0,
            is_silent=is_silent,
        )

    def _update_session(
        self,
        mono: np.ndarray,
        peak: float,
        clipped: int,
        is_silent: bool,
        sample_rate: int,
    ) -> None:
        """Actualiza los acumuladores de :attr:`session` con un nuevo bloque."""
        session = self.session
        session.total_samples += mono.size
        session.sum_squares += float(np.sum(np.square(mono)))
        session.peak = max(session.peak, peak)
        session.clipped_samples += clipped

        block_duration = mono.size / sample_rate if sample_rate else 0.0
        if is_silent:
            session._current_silence_run += block_duration
            session.silence_seconds += block_duration
            session.max_consecutive_silence = max(
                session.max_consecutive_silence, session._current_silence_run
            )
        else:
            session._current_silence_run = 0.0
