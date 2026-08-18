# Arquitectura — VoiceRecord

Herramienta de escritorio (Flet) para capturar muestras de voz de alta
calidad destinadas a un sistema de reconocimiento biométrico. Prioriza
grabaciones sin pérdida (PCM WAV), métricas objetivas de calidad en tiempo
real y una interfaz que nunca se bloquea durante la captura.

## 1. Estructura de paquetes

```
VoiceRecord/
├── main.py                 # Punto de entrada (python main.py)
├── ui/
│   ├── main.py              # Construcción de la página Flet, tema oscuro
│   ├── recorder.py          # Controlador: orquesta captura + análisis + widgets
│   ├── waveform.py          # Widget: forma de onda (matplotlib -> PNG -> ft.Image)
│   ├── spectrogram.py       # Widget: espectrograma (scipy.signal + matplotlib)
│   ├── meters.py            # Widget: VU meter, RMS/Peak/SNR, indicador de calidad
│   └── settings.py          # Widget: selección de dispositivo y parámetros
├── audio/
│   ├── capture.py           # AudioCapture: sounddevice.InputStream + colas
│   ├── playback.py          # AudioPlayback: reproducción de WAV
│   ├── analysis.py          # AudioAnalyzer: RMS, pico, dBFS, clipping, silencios
│   ├── snr.py                # SNRCalculator: SNR y piso de ruido en tiempo real
│   └── dsp.py                 # Utilidades DSP puras (mono-mix, PCM, espectrograma)
├── utils/
│   ├── config.py             # AppConfig, RecordingSettings, QualityThresholds (JSON)
│   └── logger.py              # Logging centralizado (rotating file + consola)
└── tests/                    # Pruebas unitarias de las funciones puras (sin hardware)
```

## 2. Flujo de datos y concurrencia

```
 PortAudio thread            Writer thread                 UI update thread
 (sd.InputStream callback)   (AudioCapture._writer_loop)    (RecorderController)
        │                            │                              │
        │  copia bloque (~50ms)      │                              │
        ├──────► write_queue ───────►│ sf.SoundFile.write()          │
        │        (bounded, 200)      │ (WAV PCM en disco)            │
        │                            │                              │
        ├──────► ui_queue ───────────┼─────────────────────────────►│
        │        (bounded, 50,       │                              │ analyze_block()
        │         drop-oldest)       │                              │ SNRCalculator.update()
        │                            │                              │ cada ~250ms:
        │                            │                              │   waveform/spectrograma/
        │                            │                              │   VU/RMS/Peak/SNR/estado
        │                            │                              │   -> page.update()
```

- El **callback de PortAudio** (gestionado por `sounddevice`, en su propio
  hilo nativo) solo copia el bloque entrante a dos `queue.Queue` — nunca
  realiza I/O ni cálculos pesados, para no arriesgar *underruns* de audio.
- Un **hilo escritor** (`threading.Thread`) drena `write_queue` y persiste
  cada bloque en un `soundfile.SoundFile` abierto en modo WAV/PCM. Esta cola
  nunca descarta datos: si se llena se registra un error (posible pérdida
  de audio grabado), priorizando nunca bloquear el callback de audio.
- Un **hilo de UI** (`RecorderController._ui_update_loop`) drena `ui_queue`
  (que sí puede descartar el bloque más antiguo si se satura, ya que solo
  alimenta visualización), acumula un buffer corto para forma de
  onda/espectrograma y refresca los widgets Flet aproximadamente cada
  250 ms mediante `page.update()`.
- La interfaz Flet (hilo principal) nunca espera bloqueada por el audio:
  solo reacciona a clics de botones y renderiza lo que el hilo de UI le
  entrega.

## 3. Responsabilidades por módulo

| Módulo | Responsabilidad |
|---|---|
| `audio/capture.py` | Enumerar dispositivos, abrir/cerrar `InputStream`, escribir WAV PCM sin pérdida, exponer colas y contadores (tiempo, bytes). |
| `audio/playback.py` | Reproducir un WAV grabado de forma asíncrona. |
| `audio/dsp.py` | Funciones puras: mono-mix, conversión float→PCM, cálculo de espectrograma (`scipy.signal.spectrogram`), dBFS. |
| `audio/analysis.py` | `AudioAnalyzer`: RMS/pico/dBFS por bloque, detección y conteo de clipping, silencios, acumulación de métricas de sesión. |
| `audio/snr.py` | `SNRCalculator`: estima SNR y piso de ruido de fondo a partir de percentiles de energía por bloque (enfoque ligero, apto para tiempo real). |
| `ui/settings.py` | Combos de dispositivo/frecuencia/bits/canal, info del dispositivo, umbrales y rutas configurables. |
| `ui/waveform.py` / `ui/spectrogram.py` | Renderizan figuras `matplotlib` (backend `Agg`) a PNG en memoria, mostradas como `ft.Image`. |
| `ui/meters.py` | VU meter, textos RMS/Peak/SNR/dBFS, indicador 🟢🟡🟠🔴 y lista de advertencias. |
| `ui/recorder.py` | Controlador: cablea audio + análisis + widgets, máquina de estados (Inactivo/Grabando/Revisión), guarda/descarta el archivo final. |
| `utils/config.py` | Modelos tipados (`dataclass`) de configuración y persistencia en `~/.voicerecord/config.json`. |
| `utils/logger.py` | Logger jerárquico `voicerecord.*` con archivo rotativo en `~/.voicerecord/logs/`. |

## 4. Máquina de estados de la grabación

```
IDLE ──Grabar──► RECORDING ──Detener/Duración máxima──► REVIEW ──Guardar──► IDLE (archivo final)
                                                            └──Eliminar──► IDLE (descarta .tmp.wav)
REVIEW ──Reproducir──► (reproduce el archivo en revisión, no cambia de estado)
```

La grabación se escribe primero en un archivo de *staging*
(`<nombre>.tmp.wav`) dentro de la carpeta configurada. Solo al pulsar
**Guardar** se renombra al nombre final (`<nombre>.wav`); **Eliminar**
borra el *staging* sin dejar rastro. Esto evita mantener el audio completo
en memoria RAM (importante para tomas largas) y permite descartar tomas
defectuosas sin ensuciar la carpeta de salida.

## 5. Decisiones de diseño relevantes

- **WAV PCM sin compresión** en todo momento (`soundfile`, subtypes
  `PCM_16` / `PCM_24` / `PCM_32`) — requisito no negociable para biometría.
- **SNR y ruido de fondo** se estiman con percentiles de energía de bloques
  recientes (percentil bajo ≈ ruido, percentil alto ≈ señal) — método
  liviano, sin dependencias adicionales, adecuado para actualizarse cada
  250 ms.
- **`librosa` se omite deliberadamente**: todas las funciones DSP
  necesarias (espectrograma, RMS, resampleo) están cubiertas por
  `numpy`/`scipy`, y `librosa` añade una cadena de dependencias pesada
  (`numba`, `llvmlite`) sin beneficio funcional aquí — en línea con el
  requisito de "evitar dependencias innecesarias".
- **Sin variables globales**: todo el estado vive en instancias
  (`AudioCapture`, `AudioAnalyzer`, `SNRCalculator`, `RecorderController`).
- **Tipado estático completo** (`from __future__ import annotations` +
  type hints en toda función pública) y *docstrings* estilo Google/PEP257.
