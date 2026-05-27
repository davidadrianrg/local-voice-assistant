# 🎤 Asistente de Voz Local

Asistente de voz que funciona completamente en local (excepto la API del LLM). Captura audio del micrófono, detecta actividad de voz, transcribe, genera una respuesta inteligente y la lee en voz alta.

**Para Fedora Silverblue 43**

## 🏗️ Arquitectura

```
┌──────────────────────────────────────────────────────────────────┐
│                    Contenedor Podman                              │
│                                                                  │
│  ┌─────────┐   ┌─────┐   ┌────────┐   ┌─────┐   ┌──────────┐  │
│  │ Micróf. │──▶│ VAD │──▶│  STT   │──▶│ LLM │──▶│   TTS    │  │
│  │ (audio) │   │Silero│   │Whisper │   │ API │   │ Kokoro   │  │
│  └─────────┘   └─────┘   └────────┘   └─────┘   └────┬─────┘  │
│                                                        │        │
│                                             ┌──────────▼─────┐  │
│                                             │    Altavoz     │  │
│                                             │   (paplay)     │  │
│                                             └────────────────┘  │
│                                                                  │
│  Servicio demonio ←── Unix Socket ←── podman exec               │
│                     /tmp/.../sock                                │
└──────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────┐
│         Host (Fedora Silverblue)     │
│                                      │
│  ┌────────────────────────────┐      │
│  │ Ctrl+Shift+Z (GNOME)      │──podman exec──▶ Toggle ON/OFF
│  │ hotkey_controller.sh       │      │
│  └────────────────────────────┘      │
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

- **Fedora Silverblue 43** (u otra variante con Podman)
- **Podman** (incluido por defecto)
- **GNOME** (para atajos de teclado y notificaciones)
- **libnotify** (`notify-send`, incluido por defecto)

## 🚀 Instalación

### 1. Clonar el repositorio

```bash
git clone <url-del-repo>
cd local-voice-assistant
```

### 2. Configurar la clave API del LLM

```bash
mkdir -p ~/.local/share/local-voice-assistant
cat > ~/.local/share/local-voice-assistant/env << 'EOF'
LLM_API_KEY=tu-clave-api-aquí
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
WHISPER_MODEL=small
TTS_VOICE=af_heart
EOF
chmod 600 ~/.local/share/local-voice-assistant/env
```

### 3. Construir la imagen e instalar

```bash
./scripts/install.sh --build
```

El instalador:
- Construye la imagen del contenedor con Podman
- Crea la estructura de directorios en `~/local-voice-assistant-data/`
- Instala el servicio systemd (Quadlet) en `~/.config/containers/systemd/`
- Copia `hotkey_controller.sh` a `~/.local/bin/`
- Registra el atajo de teclado `Ctrl+Shift+Z` en GNOME
- Habilita e inicia el servicio automáticamente

O en dos pasos separados:

```bash
# Construir imagen manualmente
podman build -t local-voice-assistant .

# Instalar servicios y atajo
./scripts/install.sh
```

## 🎮 Uso

### Atajo de teclado

| Acción | Atajo |
|--------|-------|
| Activar/desactivar asistente | `Ctrl+Shift+Z` |

Al presionar el atajo:
- **Primera vez**: Activa el asistente. Aparece una notificación "🎤 Asistente activado".
- **Segunda vez**: Desactiva el asistente. Aparece una notificación "🔇 Asistente desactivado".

Mientras está activo, el asistente escucha continuamente el micrófono, detecta cuando hablas, transcribe, genera una respuesta y la reproduce en voz alta.

### Gestión del servicio

```bash
# Ver estado del servicio
systemctl --user status local-voice-assistant.service

# Iniciar manualmente
systemctl --user start local-voice-assistant.service

# Detener
systemctl --user stop local-voice-assistant.service

# Ver logs en tiempo real
journalctl --user -u local-voice-assistant.service -f
```

### Comandos directos al contenedor

```bash
# Activar/desactivar
podman exec local-voice-assistant /app/.venv/bin/python -m voice_assistant toggle

# Consultar estado
podman exec local-voice-assistant /app/.venv/bin/python -m voice_assistant status
```

## 🌐 Proveedores LLM Soportados

### OpenAI

```bash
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
LLM_API_KEY=ollama
LLM_BASE_URL=http://host.containers.internal:11434/v1
LLM_MODEL=llama3.1
```

### Google Gemini (via OpenAI-compatible endpoint)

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
| `STORAGE_PATH` | `/data` | Ruta de almacenamiento dentro del contenedor |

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
podman ps | grep local-voice-assistant

# Ver logs
podman logs -f local-voice-assistant

# Reiniciar servicio
systemctl --user restart local-voice-assistant.service
```

### Los modelos tardan en descargar

Los modelos se descargan automáticamente en el primer uso:
- **Silero VAD**: ~2 MB
- **Whisper small**: ~500 MB (solo la primera vez)
- **Kokoro-82M**: ~350 MB (solo la primera vez)

Los modelos se guardan en `~/local-voice-assistant-data/models/`.

### El atajo de teclado no funciona

```bash
# Verificar que el atajo está registrado en GNOME
gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings

# Verificar que el script existe y es ejecutable
ls -la ~/.local/bin/hotkey_controller.sh

# Probar el script manualmente
~/.local/bin/hotkey_controller.sh

# Si no aparece el atajo, reinstalar
./scripts/install.sh
```

### Error de permisos con PipeWire

```bash
# Verificar que el socket existe
ls -la /run/user/$(id -u)/pulse/native

# El servicio systemd configura las variables necesarias:
# XDG_RUNTIME_DIR=/run/user/host
# PULSE_SERVER=unix:/run/user/host/pulse/native
```

## 📂 Estructura del Proyecto

```
local-voice-assistant/
├── voice_assistant/
│   ├── __init__.py          # Paquete principal
│   ├── __main__.py          # Punto de entrada del módulo
│   ├── config.py            # Configuración (variables de entorno)
│   ├── audio_capture.py     # Captura de audio (sounddevice)
│   ├── vad.py               # Detección de voz (Silero VAD)
│   ├── stt.py               # Reconocimiento de voz (Faster-Whisper)
│   ├── llm.py               # Cliente LLM (OpenAI-compatible)
│   ├── tts.py               # Síntesis de voz (Kokoro-82M)
│   ├── pipeline.py          # Orquestador del flujo completo
│   ├── service.py           # Servicio demonio (Unix socket)
│   └── cli.py               # Interfaz de línea de comandos
├── scripts/
│   ├── hotkey_controller.sh # Toggle via podman exec (se ejecuta en el host)
│   └── install.sh           # Instalador (imagen + servicios + atajo GNOME)
├── systemd/
│   └── local-voice-assistant.service  # Servicio del contenedor
├── Containerfile            # Definición del contenedor Podman
├── pyproject.toml           # Dependencias Python (uv + hatchling)
├── .gitignore
└── README.md
```

## 📝 Licencia

MIT
