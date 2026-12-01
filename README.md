# Transcriptor Local Dockerizado con Whisper (`transcribir`)

Herramienta de línea de comandos (CLI) completamente local y contenerizada en Docker para transcribir archivos de audio y video (`.mp4` y `.mp3`) a archivos de subtítulos con marcas de tiempo (`.sub`), sin depender de APIs ni servicios externos.

---

## Tabla de Contenidos

1. [Características Principales](#1-características-principales)
2. [Estructura del Proyecto](#2-estructura-del-proyecto)
3. [Requisitos Previos](#3-requisitos-previos)
4. [Instalación y Construcción](#4-instalación-y-construcción)
5. [Guía de Uso](#5-guía-de-uso)
6. [Configuración y Parámetros](#6-configuración-y-parámetros)
7. [Justificación Técnica](#7-justificación-técnica)
8. [Validación y Pruebas](#8-validación-y-pruebas)

---

## 1. Características Principales

* **100 % Local y Privado:** Todo el procesamiento ocurre dentro del contenedor Docker; no envía datos ni audio a servicios externos.
* **Formatos Soportados:** Procesa únicamente archivos `.mp4` y `.mp3`.
* **Salida Estandarizada:** Genera `<nombre_original>.sub` en el mismo directorio del archivo fuente con bloques numerados y marcas de tiempo (`HH:MM:SS,mmm --> HH:MM:SS,mmm`).
* **Protección contra Sobrescritura:** Detecta si el archivo `.sub` ya existe, advierte al usuario y solicita confirmación antes de sobrescribir (con opción `--force` / `-f` para automatización).
* **Consumo Constante de Memoria (`O(1)`):** Diseñado para transcribir archivos de varias horas sin cargar el audio completo en memoria RAM.
* **Gestión Moderna con `uv`:** Entorno Python aislado y reproducibilidad rápida mediante `uv` y `pyproject.toml`.

---

## 2. Estructura del Proyecto

```text
transcriptor-whisper/
├── Dockerfile               # Definición de imagen con Python 3.11, ffmpeg, uv y faster-whisper
├── pyproject.toml           # Metadatos del paquete, dependencias y punto de entrada CLI
├── README.md                # Documentación de instalación, uso y arquitectura
├── src/
│   └── transcribir/
│       ├── __init__.py      # Inicialización del paquete
│       └── cli.py           # Lógica principal de streaming, transcripción y generación .sub
└── media/                   # Directorio compartido (volumen) entre host y contenedor
```

---

## 3. Requisitos Previos

* **Docker** instalado y en ejecución en el sistema anfitrión (Linux, macOS o Windows con WSL2).
* No es necesario instalar Python, `ffmpeg`, `uv` ni modelos de Whisper en el equipo anfitrión.

---

## 4. Instalación y Construcción

Ubícate en la raíz del proyecto (`transcriptor-whisper`) y ejecuta los siguientes pasos:

### Paso 1: Construir la imagen Docker

```bash
docker build -t transcriptor-whisper:latest .
```

### Paso 2: Iniciar el contenedor con volumen compartido

Monta la carpeta local `./media` dentro de `/media` en el contenedor para que los subtítulos generados queden disponibles directamente en tu sistema de archivos:

```bash
docker run -d --name whisper-local -v "$(pwd)/media:/media" transcriptor-whisper:latest
```

*(Opcional)* Si deseas conservar la caché de modelos descargados de Hugging Face entre recreaciones del contenedor, monta también un volumen de caché:

```bash
docker run -d \
  --name whisper-local \
  -v "$(pwd)/media:/media" \
  -v whisper-cache:/root/.cache/huggingface \
  transcriptor-whisper:latest
```

---

## 5. Guía de Uso

1. Copia el archivo `.mp4` o `.mp3` que deseas transcribir dentro de la carpeta local `./media`.
2. Ejecuta el comando `transcribir` dentro del contenedor activo:

```bash
docker exec -it whisper-local transcribir /media/pelicula.mp4
```

> **Nota:** La bandera `-it` permite responder de forma interactiva en caso de que el archivo `.sub` ya exista y el sistema solicite confirmación para sobrescribirlo.

### Resultado generado

* **Entrada en host:** `./media/pelicula.mp4`
* **Salida en host:** `./media/pelicula.sub`

Ejemplo del contenido generado en `.sub`:

```text
1
00:00:00,420 --> 00:00:03,850
Bienvenidos a la sesión de revisión técnica del proyecto.

2
00:00:04,100 --> 00:00:08,320
Hoy validaremos el funcionamiento del transcriptor en Docker.
```

### Ejemplos adicionales

```bash
# Forzar la sobrescritura de un archivo .sub existente sin pedir confirmación
docker exec whisper-local transcribir -f /media/reunion.mp4

# Transcribir un archivo de audio MP3 en español (idioma por defecto)
docker exec -it whisper-local transcribir /media/entrevista.mp3

# Cambiar el modelo a 'base' y el idioma a inglés ('en')
docker exec -it whisper-local transcribir -m base -l en /media/podcast.mp3

# Consultar todas las opciones disponibles
docker exec whisper-local transcribir --help
```

---

## 6. Configuración y Parámetros

La herramienta puede configurarse mediante argumentos en línea de comandos o variables de entorno definidas en el contenedor:

| Parámetro CLI | Variable de Entorno | Valor por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `input_file` | — | *(Obligatorio)* | Ruta del archivo de entrada dentro del contenedor (`.mp4` o `.mp3`). |
| `-l`, `--language` | `WHISPER_LANGUAGE` | `es` | Código ISO del idioma de transcripción (`es`, `en`, `pt`, `fr`, etc.). |
| `-m`, `--model` | `WHISPER_MODEL` | `small` | Tamaño del modelo Whisper (`tiny`, `base`, `small`, `medium`). |
| `-f`, `--force` | — | `False` | Sobrescribe automáticamente el archivo `.sub` si ya existe. |
| `--chunk-seconds` | `WHISPER_CHUNK_SECONDS` | `300` | Tamaño en segundos de cada ventana de audio procesada en RAM. |

---

## 7. Justificación Técnica

### Selección del Backend y Modelo de Whisper

* **Backend (`faster-whisper` sobre `CTranslate2`):** Se eligió `faster-whisper` frente a la implementación estándar (`openai-whisper`) porque reimplementa el motor de inferencia en C++ mediante `CTranslate2`. Esto ofrece hasta **4 veces mayor velocidad de ejecución en CPU**, soporte nativo para **cuantización `int8`** (reduciendo drásticamente el uso de RAM sin degradar la calidad de transcripción) y compatibilidad transparente tanto con CPU como con GPU NVIDIA.
* **Modelo por defecto (`small`):** Para transcripción en español, `small` (~460 MB en disco y ~1–1.3 GB de RAM en ejecución con `int8`) proporciona un equilibrio óptimo entre precisión léxica, acentuación/puntuación y tiempo de respuesta en CPU, evitando el elevado consumo de recursos y riesgos de desbordamiento de memoria (`OOM`) de modelos mayores como `medium` o `large-v3`.

### Control del Consumo de Memoria en Archivos de Larga Duración

Para garantizar que archivos de varias horas puedan procesarse con estabilidad y sin que la memoria crezca proporcionalmente a la duración del audio, se implementó una arquitectura de procesamiento en streaming:

1. **Decodificación al vuelo mediante tubería (`ffmpeg`):** En lugar de cargar el archivo completo en memoria o generar archivos WAV temporales en disco, `ffmpeg` decodifica el audio en streaming hacia `stdout` en formato PCM mono de 16 kHz (`pcm_s16le`).
2. **Ventanas deslizantes de tamaño fijo (`chunk_seconds = 300`):** El proceso Python lee bloques fijos de 300 segundos (5 minutos de audio equivalen a **~9.6 MB** en RAM), convierte únicamente esa ventana a `float32`, mantiene el desfase temporal acumulado (`offset_seconds`) y libera la memoria del bloque al pasar al siguiente.
3. **Filtro VAD y escritura incremental (`flush`):** Se activa el filtro de detección de actividad de voz (`vad_filter=True`) para omitir silencios prolongados y cada segmento transcrito se escribe y vacía hacia el archivo `.sub` inmediatamente (`sub_file.flush()`), logrando un consumo de RAM constante (`O(1)`) tanto en clips de 10 segundos como en grabaciones de múltiples horas.

---

## 8. Validación y Pruebas

Para verificar el correcto funcionamiento del entorno contenedorizado, se validaron los siguientes escenarios:

1. **Duraciones múltiples:**
   * **Archivo corto (~10 segundos):** Generación inmediata de `.sub` con timestamps válidos y texto transcrito no vacío.
   * **Archivo de varios minutos (~3 minutos en `.mp4`):** Extracción correcta de la pista de audio desde contenedor de video y sincronización continua de marcas de tiempo.
   * **Archivo de larga duración (~1 hora):** Procesamiento por bloques sucesivos de 300 segundos verificando con `docker stats` que la memoria RAM permanece estable (~1 GB) sin crecer linealmente con la duración del archivo.
2. **Control de sobrescritura y validaciones de entrada:**
   * Segunda ejecución sobre un archivo ya transcrito detecta el `.sub` existente y solicita confirmación antes de sobrescribir.
   * Ejecución con `--force` (`-f`) sobrescribe directamente el `.sub` existente.
   * Archivos con extensiones distintas a `.mp4` o `.mp3` son rechazados con mensaje de error explícito.