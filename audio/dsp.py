"""Funciones puras de procesamiento digital de señales (DSP).

Este módulo no mantiene estado ni depende de hardware de audio: todas las
funciones son deterministas y fáciles de probar de forma aislada.
"""

from __future__ import annotations

import numpy as np
from scipy import signal

from utils.logger import get_logger

logger = get_logger(__name__)

#: Valor mínimo usado para evitar log(0) / división por cero.
EPS = 1e-12


def to_mono(block: np.ndarray) -> np.ndarray:
    """Reduce un bloque potencialmente multicanal a un único canal (mono).

    Args:
        block: Array 1-D (ya mono) o 2-D ``(frames, canales)``.

    Returns:
        Array 1-D con el promedio de los canales de entrada.
    """
    if block.ndim == 1:
        return block
    return block.mean(axis=1)


def dbfs(value: float) -> float:
    """Convierte una amplitud lineal (0-1) a decibelios relativos a full-scale.

    Args:
        value: Amplitud lineal, normalmente RMS o pico en el rango [0, 1].

    Returns:
        Nivel en dBFS (0 dBFS = full scale).
    """
    return float(20.0 * np.log10(max(value, EPS)))


def float_to_int_pcm(block: np.ndarray, bit_depth: int) -> np.ndarray:
    """Convierte muestras ``float32`` en ``[-1, 1]`` a PCM entero con signo.

    Args:
        block: Muestras en punto flotante, rango esperado ``[-1, 1]``.
        bit_depth: Profundidad de bit destino (16, 24 o 32).

    Returns:
        Array de enteros con signo en el tipo apropiado para ``bit_depth``.

    Raises:
        ValueError: Si ``bit_depth`` no está soportado.
    """
    clipped = np.clip(block, -1.0, 1.0)
    if bit_depth == 16:
        return (clipped * 32_767.0).astype(np.int16)
    if bit_depth == 24:
        # 24 bits se transporta habitualmente en un contenedor int32.
        return (clipped * 8_388_607.0).astype(np.int32)
    if bit_depth == 32:
        return (clipped * 2_147_483_647.0).astype(np.int32)
    raise ValueError(f"Profundidad de bits no soportada: {bit_depth}")


def rolling_window_rms(samples: np.ndarray, frame_size: int) -> np.ndarray:
    """Calcula el RMS por ventanas no solapadas de tamaño ``frame_size``.

    Args:
        samples: Señal mono de entrada.
        frame_size: Tamaño de cada ventana, en muestras.

    Returns:
        Array 1-D con el RMS de cada ventana completa. Si ``samples`` es
        más corto que ``frame_size``, devuelve un único valor con el RMS de
        toda la señal disponible.
    """
    if frame_size <= 0:
        raise ValueError("frame_size debe ser positivo")

    n_frames = samples.size // frame_size
    if n_frames == 0:
        return np.array([np.sqrt(np.mean(np.square(samples)) + EPS)])

    trimmed = samples[: n_frames * frame_size].reshape(n_frames, frame_size)
    return np.sqrt(np.mean(np.square(trimmed), axis=1) + EPS)


def compute_spectrogram(
    samples: np.ndarray,
    sample_rate: int,
    window_size: int = 1024,
    hop_size: int = 256,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Calcula un espectrograma de magnitud en dB con ventana de Hann.

    Args:
        samples: Señal mono de entrada.
        sample_rate: Frecuencia de muestreo, en Hz.
        window_size: Tamaño de ventana FFT, en muestras.
        hop_size: Salto entre ventanas consecutivas, en muestras.

    Returns:
        Tupla ``(frecuencias, tiempos, magnitud_db)`` como en
        :func:`scipy.signal.spectrogram`.
    """
    if samples.size < window_size:
        samples = np.pad(samples, (0, window_size - samples.size))

    freqs, times, magnitude = signal.spectrogram(
        samples,
        fs=sample_rate,
        window="hann",
        nperseg=window_size,
        noverlap=max(0, window_size - hop_size),
        scaling="spectrum",
        mode="magnitude",
    )
    magnitude_db = 20.0 * np.log10(magnitude + EPS)
    return freqs, times, magnitude_db
