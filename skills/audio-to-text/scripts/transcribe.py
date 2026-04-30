import argparse
import logging
import os
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

def format_time(seconds):
    """Format seconds into HH:MM:SS."""
    s = int(seconds)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def resolve_output_path(raw_output):
    """Resolve the transcript output path and create its parent directory."""
    output_path = Path(raw_output).expanduser()
    if not output_path.is_absolute():
        output_path = Path.cwd() / output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    return output_path


def load_runtime_dependencies():
    """Import heavy runtime dependencies only after CLI validation succeeds."""
    try:
        import torch
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency 'torch'. Run `pip install -r requirements.txt` first."
        ) from exc

    try:
        import whisperx
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency 'whisperx'. Run `pip install -r requirements.txt` first."
        ) from exc

    return torch, whisperx


def ensure_ffmpeg_on_path():
    """Make ffmpeg discoverable for whisperx.load_audio on Windows."""
    if shutil.which("ffmpeg"):
        return True

    ffmpeg_dir = None
    ffmpeg_binary_path = None
    ffmpeg_binary = os.environ.get("FFMPEG_BINARY")
    if ffmpeg_binary:
        candidate = Path(ffmpeg_binary).expanduser()
        if candidate.exists():
            ffmpeg_binary_path = str(candidate.resolve())
            ffmpeg_dir = str(candidate.parent)

    if ffmpeg_dir is None:
        try:
            import imageio_ffmpeg

            resolved = Path(imageio_ffmpeg.get_ffmpeg_exe()).resolve()
            ffmpeg_binary_path = str(resolved)
            ffmpeg_dir = str(resolved.parent)
        except Exception:
            ffmpeg_dir = None

    if ffmpeg_dir:
        os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

    if not shutil.which("ffmpeg") and ffmpeg_binary_path:
        shim_dir = Path(tempfile.gettempdir()) / "codex_ffmpeg_shims"
        shim_dir.mkdir(parents=True, exist_ok=True)
        shim_path = shim_dir / "ffmpeg.exe"
        if not shim_path.exists():
            try:
                os.link(ffmpeg_binary_path, shim_path)
            except OSError:
                shutil.copy2(ffmpeg_binary_path, shim_path)
        os.environ["PATH"] = str(shim_dir) + os.pathsep + os.environ.get("PATH", "")

    return shutil.which("ffmpeg") is not None


def configure_ca_bundle():
    """Point urllib/request-based downloads at certifi when available."""
    try:
        import certifi
    except Exception:
        return

    cert_path = certifi.where()
    os.environ.setdefault("SSL_CERT_FILE", cert_path)
    os.environ.setdefault("REQUESTS_CA_BUNDLE", cert_path)


def configure_console_encoding():
    """Prefer UTF-8 console output on Windows to avoid mojibake in status logs."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def configure_runtime_warnings():
    """Suppress known non-actionable dependency warnings during local transcription."""
    warnings.filterwarnings(
        "ignore",
        message=r"[\s\S]*torchcodec is not installed correctly so built-in audio decoding will fail\.[\s\S]*",
        category=UserWarning,
    )
    warnings.filterwarnings(
        "ignore",
        message=r"Lightning automatically upgraded your loaded checkpoint from v1\.5\.4 to v2\.6\.1\.[\s\S]*",
        category=UserWarning,
    )


def configure_runtime_logging():
    """Reduce noisy third-party logs that do not affect transcript correctness."""
    for logger_name in (
        "lightning.pytorch.utilities.migration.utils",
        "pytorch_lightning.utilities.migration.utils",
    ):
        logger = logging.getLogger(logger_name)
        logger.setLevel(logging.WARNING)
        logger.propagate = False


def main():
    configure_console_encoding()
    configure_runtime_warnings()
    configure_runtime_logging()

    parser = argparse.ArgumentParser(description="WhisperX Audio Diarization Script")
    parser.add_argument("--audio", required=True, help="Path to audio file (MP3/WAV/etc)")
    parser.add_argument(
        "--hf_token",
        help="Optional HuggingFace token for pyannote speaker diarization",
    )
    parser.add_argument(
        "--model",
        default="large-v3",
        help="Whisper model name (default: large-v3)",
    )
    parser.add_argument("--output", required=True, help="Output .txt file path")
    args = parser.parse_args()

    audio_path = Path(args.audio).expanduser().resolve()
    if not audio_path.exists():
        print(f"Error: Audio file not found at {audio_path}", file=sys.stderr)
        return 1
    output_path = resolve_output_path(args.output)

    if not ensure_ffmpeg_on_path():
        print(
            "Error: ffmpeg is not available. Install FFmpeg or set FFMPEG_BINARY.",
            file=sys.stderr,
        )
        return 1

    configure_ca_bundle()

    try:
        torch, whisperx = load_runtime_dependencies()
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    device = "cuda" if torch.cuda.is_available() else "cpu"
    batch_size = 16 if device == "cuda" else 4
    # On CPU, init8 is required for faster-whisper. On GPU, float16 is optimal.
    compute_type = "float16" if device == "cuda" else "int8"
    
    print(f"[*] Running on device: {device} (Batch: {batch_size}, Precision: {compute_type})")

    # 1. Transcribe with native WhisperX (faster-whisper)
    print(f"\n[1/4] Loading whisper model ({args.model}) & Transcribing...")
    model = whisperx.load_model(args.model, device, compute_type=compute_type)
    audio = whisperx.load_audio(str(audio_path))
    result = model.transcribe(audio, batch_size=batch_size)
    lang = result["language"]
    print(f"[*] Detected language: {lang}")

    # 2. Align timestamps for extreme precision
    print(f"\n[2/4] Aligning timestamps for precise cuts...")
    try:
        model_a, metadata = whisperx.load_align_model(language_code=lang, device=device)
        result = whisperx.align(
            result["segments"],
            model_a,
            metadata,
            audio,
            device,
            return_char_alignments=False,
        )
    except Exception as exc:
        print(
            f"[WARN] Alignment unavailable, continuing with raw timestamps: {exc}",
            file=sys.stderr,
        )

    # 3. Diarization (Speaker identification with Pyannote)
    if args.hf_token:
        print("\n[3/4] Performing Speaker Diarization (Connecting to HuggingFace)...")
        diarize_model = whisperx.DiarizationPipeline(use_auth_token=args.hf_token, device=device)
        diarize_segments = diarize_model(audio)

        # 4. Assign Speakers to Words
        print("\n[4/4] Assigning speakers to transcribed segments...")
        result = whisperx.assign_word_speakers(diarize_segments, result)
    else:
        print("\n[3/4] Skipping speaker diarization (no HuggingFace token provided)...")
        print("[4/4] Speaker labels will be omitted in the transcript.")

    # 5. Format and Output identical to user's specified transcript style
    print(f"\n[*] Formatting output...")

    with output_path.open("w", encoding="utf-8") as f:
        # Title
        base_name = audio_path.name
        f.write(f"原始文稿：{base_name}\n\n")
        
        for segment in result["segments"]:
            speaker = segment.get("speaker", "UNKNOWN_SPEAKER")
            start_time = segment.get("start", 0)
            time_str = format_time(start_time)
            text = segment.get("text", "").strip()
            
            if text:
                f.write(f"{speaker}    {time_str}\n")
                f.write(f"{text}\n\n")

    print(f"\n[OK] Done! Perfectly formatted transcript saved to:\n    -> {output_path}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
