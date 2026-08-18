# VoiceRecord

Aplicación de escritorio (Flet) para capturar muestras de voz de **alta
calidad** destinadas a un sistema de **reconocimiento biométrico**.
Graba exclusivamente en WAV PCM sin compresión y calcula en tiempo real
indicadores objetivos (RMS, pico, dBFS, SNR, ruido de fondo, clipping) que
permiten validar cada toma antes de guardarla.

Ver [`ARCHITECTURE.md`](ARCHITECTURE.md) para el detalle de la arquitectura,
el flujo de datos entre hilos y las decisiones de diseño.

## Características

- Selección de dispositivo de entrada, con info de canales y frecuencias
  soportadas.
- Grabación WAV PCM (sin pérdida) a 8000–48000 Hz, 16/24/32 bits, mono o
  estéreo.
- Visualización en tiempo real (≈250 ms): forma de onda, espectrograma,
  VU meter, RMS, pico y dBFS.
- Cálculo continuo de SNR, ruido de fondo, energía promedio, clipping y
  silencios prolongados, con indicador de calidad 🟢🟡🟠🔴.
- Flujo Grabar → Detener → Reproducir/Eliminar/Guardar, sin bloquear la
  interfaz en ningún momento (captura y análisis corren en hilos
  independientes comunicados por `queue.Queue`).
- Umbrales y parámetros configurables desde la propia interfaz
  (persistidos en `~/.voicerecord/config.json`).

## Instalación

Requiere Python 3.12+ y las librerías de sistema de PortAudio (necesarias
para `sounddevice`; en Linux: `libportaudio2`).

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Para desarrollo (incluye `pytest`):

```bash
pip install -r requirements-dev.txt
```

## Ejecución

```bash
python main.py
```

## Pruebas

Las pruebas cubren únicamente las funciones puras de `audio/` y
`utils/config.py` (no requieren micrófono ni hardware de audio):

```bash
pytest
```

## Configuración y almacenamiento

- Configuración de usuario: `~/.voicerecord/config.json`
- Logs: `~/.voicerecord/logs/voicerecord.log` (rotativo)
- Grabaciones: carpeta configurable desde la interfaz (por defecto
  `~/VoiceRecordings`)

Cada toma se graba primero como `<nombre>.tmp.wav`; solo al pulsar
**Guardar** se renombra al archivo final `<nombre>.wav`. **Eliminar**
descarta el archivo temporal sin dejar rastro.

## Nota sobre dependencias

Se usan `sounddevice`, `numpy`, `scipy`, `soundfile` y `matplotlib`.
`librosa` se omitió deliberadamente: todo el DSP necesario (espectrograma,
RMS, dBFS) está cubierto por `numpy`/`scipy` sin necesidad de arrastrar su
cadena de dependencias pesada (`numba`/`llvmlite`), en línea con el
requisito de evitar dependencias innecesarias.
