"""Modelos de configuración de la aplicación y su persistencia en JSON.

Define los parámetros de grabación y los umbrales de calidad como
``dataclasses`` fuertemente tipados, junto con funciones para cargar y
guardar la configuración del usuario en
``~/.voicerecord/config.json``.
"""

from __future__ import annotations

import dataclasses
import json
from enum import IntEnum
from pathlib import Path
from typing import Any

from utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_CONFIG_DIR = Path.home() / ".voicerecord"
DEFAULT_CONFIG_PATH = DEFAULT_CONFIG_DIR / "config.json"
DEFAULT_RECORDINGS_DIR = Path.home() / "VoiceRecordings"


class SampleRate(IntEnum):
    """Frecuencias de muestreo admitidas por el grabador, en Hz."""

    SR_8000 = 8_000
    SR_16000 = 16_000
    SR_22050 = 22_050
    SR_32000 = 32_000
    SR_44100 = 44_100
    SR_48000 = 48_000


class BitDepth(IntEnum):
    """Profundidades de bit PCM admitidas por el grabador."""

    BITS_16 = 16
    BITS_24 = 24
    BITS_32 = 32


class ChannelMode(IntEnum):
    """Distribución de canales admitida por el grabador."""

    MONO = 1
    STEREO = 2


@dataclasses.dataclass(slots=True)
class QualityThresholds:
    """Umbrales configurables usados para señalar problemas de calidad.

    Attributes:
        clipping_threshold: Amplitud absoluta (0-1) a partir de la cual una
            muestra se considera saturada (clipping).
        min_rms_dbfs: Nivel RMS mínimo aceptable, en dBFS.
        max_rms_dbfs: Nivel RMS máximo aceptable, en dBFS.
        min_snr_db: Relación señal/ruido mínima aceptable, en dB.
        max_silence_seconds: Duración máxima de silencio continuo tolerada.
        max_background_noise_dbfs: Piso de ruido de fondo máximo aceptable.
    """

    clipping_threshold: float = 0.98
    min_rms_dbfs: float = -40.0
    max_rms_dbfs: float = -6.0
    min_snr_db: float = 20.0
    max_silence_seconds: float = 2.0
    max_background_noise_dbfs: float = -45.0


@dataclasses.dataclass(slots=True)
class RecordingSettings:
    """Parámetros de grabación configurables por el usuario.

    Attributes:
        device_index: Índice del dispositivo de entrada (``None`` = por
            defecto del sistema).
        sample_rate: Frecuencia de muestreo en Hz.
        bit_depth: Profundidad de bit PCM.
        channels: Número de canales (1 = mono, 2 = estéreo).
        max_duration_seconds: Duración máxima permitida por toma.
        output_directory: Carpeta donde se almacenan las grabaciones.
        filename_pattern: Patrón de nombre de archivo; admite el
            placeholder ``{timestamp}``.
    """

    device_index: int | None = None
    sample_rate: int = int(SampleRate.SR_16000)
    bit_depth: int = int(BitDepth.BITS_16)
    channels: int = int(ChannelMode.MONO)
    max_duration_seconds: float = 30.0
    output_directory: str = str(DEFAULT_RECORDINGS_DIR)
    filename_pattern: str = "voice_{timestamp}"


@dataclasses.dataclass(slots=True)
class AppConfig:
    """Configuración raíz de la aplicación."""

    recording: RecordingSettings = dataclasses.field(default_factory=RecordingSettings)
    thresholds: QualityThresholds = dataclasses.field(default_factory=QualityThresholds)

    def to_dict(self) -> dict[str, Any]:
        """Serializa la configuración a un diccionario JSON-compatible."""
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        """Reconstruye una :class:`AppConfig` desde un diccionario.

        Ignora silenciosamente claves desconocidas para tolerar
        configuraciones de versiones anteriores.
        """
        recording_data = data.get("recording", {})
        thresholds_data = data.get("thresholds", {})
        recording_fields = {f.name for f in dataclasses.fields(RecordingSettings)}
        thresholds_fields = {f.name for f in dataclasses.fields(QualityThresholds)}

        recording = RecordingSettings(
            **{k: v for k, v in recording_data.items() if k in recording_fields}
        )
        thresholds = QualityThresholds(
            **{k: v for k, v in thresholds_data.items() if k in thresholds_fields}
        )
        return cls(recording=recording, thresholds=thresholds)


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> AppConfig:
    """Carga la configuración desde ``path``, o devuelve valores por defecto.

    Args:
        path: Ruta del archivo JSON de configuración.

    Returns:
        La configuración cargada, o una :class:`AppConfig` con valores por
        defecto si el archivo no existe o está corrupto.
    """
    if not path.exists():
        logger.info("No existe archivo de configuración en %s; usando valores por defecto", path)
        return AppConfig()

    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        logger.info("Configuración cargada desde %s", path)
        return AppConfig.from_dict(data)
    except (json.JSONDecodeError, OSError, TypeError, ValueError) as exc:
        logger.warning("No se pudo cargar la configuración (%s); usando valores por defecto", exc)
        return AppConfig()


def save_config(config: AppConfig, path: Path = DEFAULT_CONFIG_PATH) -> None:
    """Persiste ``config`` como JSON en ``path``, creando directorios si hace falta.

    Args:
        config: Configuración a guardar.
        path: Ruta destino del archivo JSON.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            json.dump(config.to_dict(), fh, indent=2, ensure_ascii=False)
        logger.info("Configuración guardada en %s", path)
    except OSError as exc:
        logger.error("No se pudo guardar la configuración: %s", exc)
