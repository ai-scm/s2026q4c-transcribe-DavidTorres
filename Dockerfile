FROM python:3.11-slim

# Instalar uv desde la imagen oficial
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Instalar ffmpeg para decodificación de audio/video en streaming
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

# Configurar entorno virtual global para que el comando 'transcribir' esté en el PATH
ENV VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/root/.cache/huggingface \
    WHISPER_MODEL=small \
    WHISPER_LANGUAGE=es \
    WHISPER_CHUNK_SECONDS=300

RUN uv venv /opt/venv

WORKDIR /app

# Copiar definición de dependencias y código fuente
COPY pyproject.toml README.md ./
COPY src ./src

# Instalar el paquete 'transcribir' y sus dependencias con uv
RUN uv pip install --no-cache .

WORKDIR /media

# Mantener el contenedor activo para ejecutar comandos con `docker exec`
CMD ["sleep", "infinity"]
