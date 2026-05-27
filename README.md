# 🎤 Asistente de Voz Local

Asistente de voz que funciona completamente en local (excepto la API del LLM). Captura audio del micrófono, detecta actividad de voz, transcribe, genera una respuesta inteligente y la lee en voz alta.

**Para Fedora Silverblue 43**

## 🏗️ Arquitectura

```
┌──────────────────────────────────────────────────────────────────┐
│                    Contenedor Podman                             │
│                                                                  │
│  ┌─────────┐   ┌─────┐   ┌────────┐   ┌─────┐   ┌──────────┐  │
│  │ Micróf. │──▶│ VAD │──▶│  STT   │──▶│ LLM │──▶│   TTS    │  │
│  │ (audio) │   │Silero│   │Whisper │   │ API │   │ Kokoro   │  │
│  └─────────┘   └─────┘   └────────┘   └─────┘   └────┬─────┘  │
│                                                    │           │
│                                             ┌──────▼─────┐    │
│                                             │  Altavoz   │    │
│                                             │ (paplay)   │    │
│                                             └────────────┘    │
│                                                                  │
│  Servicio demonio ←── Unix Socket ←── podman exec               │
│                     /tmp/.../sock                                │
└──────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────┐
│         Host (Fedora Silverblue)     │
│                                      │
│  ┌────────────────────┐              │
│  │ Ctrl+Shift+Z       │──podman exec─▶│ Toggle ON/OFF
│  │ (pynput + systemd) │              │
│  └────────────────────┘              │
└──────────────────────────────────────┘
```

## 📦 Componentes

| Componente | Tecnología | Descripción |
|---|---|---|
| **VAD** | Silero VAD v5 (ONNX) | Detecta cuándo habla el usuario |
| **STT** | Faster-Whisper (CTranslate2) | Transcribe audio a texto (español) |
| **LLM** | OpenAI-compatible API | Genera respuestas inteligentes |
| **TTS** | Kokoro-82M (ONNX) | Convierte texto a voz natural |
| **Audio** | sounddevice + PipeWire | Captura y reproducción de audio |

## 🔧 Requisitos Previos

- **Podman** (incluido en Fedora Silverblue)
- **uv** (gestor de paquetes Python):
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

## 🚀 Instalación

### 1. Construir la imagen del contenedor

```bash
cd /opt/local-voice-assistant
podman build -t local-voice-assistant .
```

### 2. Crear directorios de datos

```bash
mkdir -p ~/local-voice-assistant-data
mkdir -p ~/.local/share/local-voice-assistant/models
```

### 3. Configurar la clave API del LLM

Crear el archivo de entorno:

```bash
mkdir -p ~/.local/share/local-voice-assistant
cat > ~/.local/share/local-voice-assistant/env << 'EOF'
LLM_API_KEY=tu-clave-api-aquí
EOF
chmod 600 ~/.local/share/local-voice-assistant/env
```

### 4. Instalar el listener de atajos (hotkey)

```bash
# Copiar el script del hotkey listener al host
sudo mkdir -p /opt/local-voice-assistant
sudo cp hotkey_listener.py /opt/local-voice-assistant/

# Instalar dependencia del listener en el host
pip3 install --user pynput
```

### 5. Instalar los servicios systemd

```bash
# Copiar archivos de servicio
cp systemd/local-voice-assistant.service ~/.config/systemd/user/
cp systemd/local-voice-assistant-hotkey.service ~/.config/systemd/user/

# Recargar systemd
systemctl --user daemon-reload

# Habilitar e iniciar
systemctl --user enable --now local-voice-assistant
systemctl --user enable --now local-voice-assistant-hotkey
```

## 🎮 Uso

### Atajo de teclado

Presiona **Ctrl+Shift+Z** para activar/desactivar el asistente. Aparecerá una notificación indicando el estado.

### Comandos manuales

```bash
# Activar/desactivar
podman exec local-voice-assistant python -m voice_assistant toggle

# Consultar estado
podman exec local-voice-assistant python -m voice_assistant status
```

### Ver logs

```bash
# Logs del contenedor
podman logs -f local-voice-assistant

# Logs del hotkey listener
journalctl --user -u local-voice-assistant-hotkey -f
```

## 🌐 Proveedores LLM Soportados

### OpenAI

```bash
# ~/.local/share/local-voice-assistant/env
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

### OpenRouter

```bash
LLM_API_KEY=sk-or-...
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=openai/gpt-4o-mini
```

### Ollama (local)

```bash
# Asegúrate de que Ollama esté accesible desde el contenedor
# Necesitas mapear el puerto o usar la IP del host
LLM_API_KEY=ollama
LLM_BASE_URL=http://host.containers.internal:11434/v1
LLM_MODEL=llama3.1
```

### Google Gemini (via OpenAI-compatible proxy)

```bash
LLM_API_KEY=...
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-2.0-flash
```

## ⚙️ Variables de Entorno

| Variable | Por defecto | Descripción |
|---|---|---|
| `LLM_API_KEY` | *(vacío)* | Clave API del proveedor LLM |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | URL base del endpoint |
| `LLM_MODEL` | `gpt-4o-mini` | Modelo a usar |
| `WHISPER_MODEL` | `small` | Modelo Whisper (tiny/base/small/medium/large) |
| `TTS_VOICE` | `af_heart` | Voz de Kokoro TTS |
| `SAMPLE_RATE` | `16000` | Frecuencia de muestreo (Hz) |
| `VAD_THRESHOLD` | `0.5` | Umbral de detección de voz (0.0-1.0) |
| `STORAGE_PATH` | `/data` | Ruta de almacenamiento |

## 🔍 Solución de Problemas

### El micrófono no funciona

```bash
# Verificar que PipeWire funciona
pactl info

# Verificar dispositivos de entrada
pactl list sources short

# Probar el micrófono
parecord --channels=1 --rate=16000 --format=float32 test.wav
```

### El altavoz no reproduce

```bash
# Verificar dispositivos de salida
pactl list sinks short

# Probar reproducción
paplay /usr/share/sounds/freedesktop/stereo/complete.oga
```

### Error al conectar con el contenedor

```bash
# Verificar que el contenedor está corriendo
podman ps

# Ver logs
podman logs local-voice-assistant

# Reiniciar servicio
systemctl --user restart local-voice-assistant
```

### Los modelos tardan en descargar

Los modelos se descargan automáticamente en el primer uso:
- **Silero VAD**: ~2 MB (se descarga con cada inicio)
- **Whisper small**: ~500 MB (solo la primera vez)
- **Kokoro-82M**: ~350 MB (solo la primera vez)

Los modelos se guardan en `~/local-voice-assistant-data/models/`.

### El hotkey no funciona

```bash
# Verificar que el servicio está corriendo
systemctl --user status local-voice-assistant-hotkey

# Ver logs
journalctl --user -u local-voice-assistant-hotkey -n 50

# Asegúrate de que DISPLAY y XAUTHORITY están configurados
# (se configuran automáticamente en el archivo .service)
```

### Error de permisos con PipeWire

Si el contenedor no puede acceder a audio:

```bash
# Verificar que PULSE_SERVER apunta al socket correcto
ls -la /run/user/$(id -u)/pulse/native

# El servicio systemd ya configura las variables necesarias:
# XDG_RUNTIME_DIR=/run/user/host
# PULSE_SERVER=unix:/run/user/host/pulse/native
```

## 📂 Estructura del Proyecto

```
local-voice-assistant/
├── voice_assistant/
│   ├── __init__.py          # Paquete principal
│   ├── config.py            # Configuración (variables de entorno)
│   ├── audio_capture.py     # Captura de audio (sounddevice)
│   ├── vad.py               # Detección de voz (Silero VAD)
│   ├── stt.py               # Reconocimiento de voz (Faster-Whisper)
│   ├── llm.py               # Cliente LLM (OpenAI-compatible)
│   ├── tts.py               # Síntesis de voz (Kokoro-82M)
│   ├── pipeline.py          # Orquestador del flujo
│   ├── service.py           # Servicio demonio (Unix socket)
│   ├── cli.py               # Interfaz de línea de comandos
│   └── __main__.py          # Punto de entrada del módulo
├── hotkey_listener.py       # Listener de Ctrl+Shift+Z (host)
├── Containerfile            # Definición del contenedor Podman
├── pyproject.toml           # Dependencias Python
├── systemd/
│   ├── local-voice-assistant.service           # Servicio del contenedor
│   └── local-voice-assistant-hotkey.service    # Servicio del hotkey
├── .gitignore
└── README.md
```

## 📝 Licencia

MIT
