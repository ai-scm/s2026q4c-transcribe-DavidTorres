import argparse
import os
import subprocess
import sys
from pathlib import Path
import numpy as np
from faster_whisper import WhisperModel

ALLOWED_EXTENSIONS = {".mp4", ".mp3"}
SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2  # PCM 16-bit little-endian


def format_timestamp(seconds: float) -> str:
    """Convierte segundos a formato de subtítulo HH:MM:SS,mmm."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def check_overwrite(output_path: Path, force: bool) -> bool:
    """Verifica si el archivo .sub ya existe y solicita confirmación si no se usa --force."""
    if not output_path.exists():
        return True
    if force:
        print(f"[INFO] Sobrescribiendo archivo existente (--force): {output_path}")
        return True

    if not sys.stdin.isatty():
        print(
            f"[AVISO] El archivo '{output_path}' ya existe y no hay terminal interactiva. "
            "Usa --force (-f) para sobrescribir.",
            file=sys.stderr,
        )
        return False

    try:
        answer = input(f"[AVISO] El archivo '{output_path}' ya existe. ¿Deseas sobrescribirlo? [s/N]: ").strip().lower()
        return answer in {"s", "si", "sí", "y", "yes"}
    except (EOFError, KeyboardInterrupt):
        print("\nOperación cancelada por el usuario.")
        return False


def stream_audio_chunks(input_path: Path, chunk_seconds: int):
    """
    Extrae audio mediante ffmpeg en streaming PCM 16kHz mono y entrega bloques
    de tamaño fijo (float32 normalizado) para mantener constante el uso de RAM.
    """
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v", "error",
        "-i", str(input_path),
        "-vn",
        "-acodec", "pcm_s16le",
        "-ar", str(SAMPLE_RATE),
        "-ac", "1",
        "-f", "s16le",
        "pipe:1",
    ]

    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    bytes_per_chunk = chunk_seconds * SAMPLE_RATE * BYTES_PER_SAMPLE
    offset_seconds = 0.0

    try:
        assert process.stdout is not None
        while True:
            raw_bytes = process.stdout.read(bytes_per_chunk)
            if not raw_bytes:
                break

            # Asegurar múltiplo de 2 bytes por muestra s16le
            valid_len = len(raw_bytes) - (len(raw_bytes) % BYTES_PER_SAMPLE)
            if valid_len == 0:
                break

            audio_int16 = np.frombuffer(raw_bytes[:valid_len], dtype=np.int16)
            audio_float32 = audio_int16.astype(np.float32) / 32768.0
            chunk_duration = len(audio_float32) / SAMPLE_RATE

            yield offset_seconds, audio_float32
            offset_seconds += chunk_duration

        stderr_output = process.stderr.read().decode("utf-8", errors="replace") if process.stderr else ""
        return_code = process.wait()
        if return_code != 0:
            raise RuntimeError(f"Error al procesar el archivo con ffmpeg: {stderr_output.strip()}")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="transcribir",
        description="Transcribe archivos .mp4 y .mp3 a subtítulos (.sub) localmente usando Whisper.",
    )
    parser.add_argument(
        "input_file",
        type=str,
        help="Ruta del archivo de entrada (.mp4 o .mp3).",
    )
    parser.add_argument(
        "-l", "--language",
        type=str,
        default=os.getenv("WHISPER_LANGUAGE", "es"),
        help="Código de idioma (por defecto: 'es' o variable WHISPER_LANGUAGE).",
    )
    parser.add_argument(
        "-m", "--model",
        type=str,
        default=os.getenv("WHISPER_MODEL", "small"),
        help="Modelo de Whisper a utilizar: tiny, base, small, medium (por defecto: 'small').",
    )
    parser.add_argument(
        "-f", "--force",
        action="store_true",
        help="Sobrescribe el archivo .sub existente sin solicitar confirmación.",
    )
    parser.add_argument(
        "--chunk-seconds",
        type=int,
        default=int(os.getenv("WHISPER_CHUNK_SECONDS", "300")),
        help="Duración en segundos de cada bloque procesado en memoria (por defecto: 300s).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_path = Path(args.input_file).resolve()

    if not input_path.exists() or not input_path.is_file():
        print(f"[ERROR] El archivo no existe: {input_path}", file=sys.stderr)
        sys.exit(1)

    if input_path.suffix.lower() not in ALLOWED_EXTENSIONS:
        print(
            f"[ERROR] Formato no soportado '{input_path.suffix}'. "
            f"Solo se permiten archivos: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
            file=sys.stderr,
        )
        sys.exit(1)

    output_path = input_path.with_suffix(".sub")

    if not check_overwrite(output_path, args.force):
        print("[INFO] Transcripción cancelada. No se modificó el archivo existente.")
        sys.exit(0)

    print(f"[INFO] Cargando modelo Whisper '{args.model}' en CPU (int8)...")
    model = WhisperModel(args.model, device="cpu", compute_type="int8")

    print(f"[INFO] Transcribiendo '{input_path.name}' (idioma: {args.language})...")
    subtitle_index = 1

    try:
        with open(output_path, "w", encoding="utf-8") as sub_file:
            for offset_sec, audio_chunk in stream_audio_chunks(input_path, args.chunk_seconds):
                segments, _ = model.transcribe(
                    audio_chunk,
                    language=args.language,
                    beam_size=5,
                    vad_filter=True,
                    vad_parameters={"min_silence_duration_ms": 500},
                )

                for segment in segments:
                    text = segment.text.strip()
                    if not text:
                        continue

                    start_ts = format_timestamp(offset_sec + segment.start)
                    end_ts = format_timestamp(offset_sec + segment.end)

                    sub_file.write(f"{subtitle_index}\n{start_ts} --> {end_ts}\n{text}\n\n")
                    sub_file.flush()
                    subtitle_index += 1

        if subtitle_index == 1:
            print("[AVISO] No se detectó voz transcribible en el archivo.", file=sys.stderr)
        else:
            print(f"[OK] Transcripción completada ({subtitle_index - 1} segmentos): {output_path}")

    except Exception as exc:
        print(f"[ERROR] Fallo durante la transcripción: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
