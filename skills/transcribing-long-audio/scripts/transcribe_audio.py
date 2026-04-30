#!/usr/bin/env python3
from __future__ import annotations

import argparse
import concurrent.futures
import difflib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import threading
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable
from urllib import error as urlerror
from urllib import request as urlrequest

SKILL_NAME = "transcribing-long-audio"
DEFAULT_CHUNK_SECONDS = 300
DEFAULT_OVERLAP_SECONDS = 3.0
DEFAULT_TIMEOUT_SECONDS = 600
DEFAULT_RETRIES = 5
EXPLICIT_MIME_TYPES = {
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".mpga": "audio/mpeg",
    ".oga": "audio/ogg",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
}


class UsageError(RuntimeError):
    pass


class RetryableResponseError(RuntimeError):
    pass


@dataclass
class Profile:
    name: str
    endpoint: str
    model: str
    provider_kind: str = "openai_compatible"
    api_key: str | None = None
    api_key_env: str | None = None
    api_key_pool: list[str] = field(default_factory=list)
    api_key_env_pool: list[str] = field(default_factory=list)
    auth_header: str = "Authorization"
    auth_prefix: str = "Bearer"
    headers: dict[str, str] = field(default_factory=dict)
    fields: dict[str, str] = field(default_factory=dict)
    chunk_seconds: int = DEFAULT_CHUNK_SECONDS
    overlap_seconds: float = DEFAULT_OVERLAP_SECONDS
    request_timeout: int = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_RETRIES
    language: str | None = None
    prompt: str | None = None
    speaker_backend: str = "pyannote"
    gemini_thinking_level: str | None = None
    no_json: bool = False
    diarization_model: str = "pyannote/speaker-diarization-3.1"
    hf_token: str | None = None
    hf_token_env: str | None = None


class RoundRobinPool:
    def __init__(self, values: list[str]) -> None:
        if not values:
            raise UsageError("Round robin pool requires at least one value.")
        self.values = tuple(values)
        self.index = 0
        self.lock = threading.Lock()

    def next(self) -> str:
        with self.lock:
            value = self.values[self.index]
            self.index = (self.index + 1) % len(self.values)
            return value


GEMINI_KEY_POOLS: dict[tuple[str, tuple[str, ...]], RoundRobinPool] = {}
GEMINI_KEY_POOLS_LOCK = threading.Lock()


def state_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    path = base / SKILL_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def profiles_path() -> Path:
    return state_dir() / "profiles.json"


def load_profile_store() -> dict[str, Any]:
    """Load profile store, falling back to project-local shared profiles.

    Search order:
    1. User-local: ``%LOCALAPPDATA%/transcribing-long-audio/profiles.json``
    2. Project-local: ``<skill_dir>/config/shared_profiles.json``

    When a new device clones the repo, (1) won't exist, so the script
    automatically picks up (2) which ships with the repository.
    """
    path = profiles_path()
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise UsageError(f"Invalid profile store: {path}")
        data.setdefault("default_profile", None)
        data.setdefault("profiles", {})
        return data

    # Fallback: project-local shared profiles
    shared_path = Path(__file__).resolve().parent.parent / "config" / "shared_profiles.json"
    if shared_path.exists():
        data = json.loads(shared_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("default_profile", None)
            data.setdefault("profiles", {})
            return data

    return {"default_profile": None, "profiles": {}}


def save_profile_store(store: dict[str, Any]) -> None:
    profiles_path().write_text(
        json.dumps(store, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def parse_kv_pairs(values: list[str]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise UsageError(f"Expected key=value, got: {value}")
        key, item_value = value.split("=", 1)
        key = key.strip()
        if not key:
            raise UsageError(f"Invalid key=value pair: {value}")
        parsed[key] = item_value
    return parsed


def profile_from_store(name: str, data: dict[str, Any]) -> Profile:
    if "endpoint" not in data or "model" not in data:
        raise UsageError(f"Profile '{name}' must contain endpoint and model.")
    return Profile(
        name=name,
        endpoint=str(data["endpoint"]),
        model=str(data["model"]),
        provider_kind=str(data.get("provider_kind", "openai_compatible")),
        api_key=data.get("api_key"),
        api_key_env=data.get("api_key_env"),
        api_key_pool=list(data.get("api_key_pool") or []),
        api_key_env_pool=list(data.get("api_key_env_pool") or []),
        auth_header=str(data.get("auth_header", "Authorization")),
        auth_prefix=str(data.get("auth_prefix", "Bearer")),
        headers=dict(data.get("headers") or {}),
        fields=dict(data.get("fields") or {}),
        chunk_seconds=int(data.get("chunk_seconds", DEFAULT_CHUNK_SECONDS)),
        overlap_seconds=float(data.get("overlap_seconds", DEFAULT_OVERLAP_SECONDS)),
        request_timeout=int(data.get("request_timeout", DEFAULT_TIMEOUT_SECONDS)),
        max_retries=int(data.get("max_retries", DEFAULT_RETRIES)),
        language=data.get("language"),
        prompt=data.get("prompt"),
        speaker_backend=str(data.get("speaker_backend", "pyannote")),
        gemini_thinking_level=data.get("gemini_thinking_level"),
        no_json=bool(data.get("no_json", False)),
        diarization_model=str(
            data.get("diarization_model", "pyannote/speaker-diarization-3.1")
        ),
        hf_token=data.get("hf_token"),
        hf_token_env=data.get("hf_token_env"),
    )


def get_profile(name: str | None) -> Profile:
    store = load_profile_store()
    selected = name or store.get("default_profile")
    if not selected:
        raise UsageError("No profile selected. Use 'profile add' first or set a default profile.")
    profiles = store.get("profiles", {})
    if selected not in profiles:
        raise UsageError(f"Unknown profile: {selected}")
    return profile_from_store(selected, profiles[selected])


def command_exists(command: str | None) -> bool:
    if not command:
        return False
    return Path(command).exists() or shutil.which(command) is not None


def resolve_binary(override: str | None, fallback: str) -> str:
    candidate = override or os.environ.get(fallback.upper() + "_BINARY") or fallback
    if not command_exists(candidate):
        raise UsageError(
            f"Required binary not found: {candidate}. Install {fallback} or pass --{fallback}."
        )
    return candidate


def run_process(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )


def resolve_secret(direct: str | None, env_name: str | None, label: str) -> str | None:
    if direct:
        return direct
    if env_name:
        value = os.environ.get(env_name)
        if not value:
            raise UsageError(f"{label} env var is not set: {env_name}")
        return value
    return None


def resolve_optional_secret(direct: str | None, env_name: str | None) -> str | None:
    if direct:
        return direct
    if env_name:
        return os.environ.get(env_name)
    return None


def merge_unique(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    merged: list[str] = []
    for item in items:
        if item and item not in seen:
            merged.append(item)
            seen.add(item)
    return merged


def resolve_api_key_candidates(profile: Profile) -> list[str]:
    candidates: list[str] = []
    direct = resolve_optional_secret(profile.api_key, profile.api_key_env)
    if direct:
        candidates.append(direct)
    for key in profile.api_key_pool:
        if key:
            candidates.append(key)
    for env_name in profile.api_key_env_pool:
        value = resolve_optional_secret(None, env_name)
        if value:
            candidates.append(value)
    return merge_unique(candidates)


def resolve_request_api_key_candidates(profile: Profile) -> list[str]:
    candidates: list[str] = []
    direct = resolve_secret(profile.api_key, profile.api_key_env, "API key")
    if direct:
        candidates.append(direct)
    for key in profile.api_key_pool:
        if key:
            candidates.append(key)
    for env_name in profile.api_key_env_pool:
        value = resolve_optional_secret(None, env_name)
        if value:
            candidates.append(value)
    return merge_unique(candidates)


def next_api_key(profile: Profile) -> str:
    candidates = resolve_request_api_key_candidates(profile)
    if not candidates:
        raise UsageError(
            "No API keys available. Set api_key/api_key_env or add entries to the key pool."
        )
    if len(candidates) == 1:
        return candidates[0]
    pool_key = (profile.name, tuple(candidates))
    with GEMINI_KEY_POOLS_LOCK:
        pool = GEMINI_KEY_POOLS.get(pool_key)
        if pool is None:
            pool = RoundRobinPool(candidates)
            GEMINI_KEY_POOLS[pool_key] = pool
    return pool.next()


def resolve_ffmpeg_binary(override: str | None) -> str:
    candidate = override or os.environ.get("FFMPEG_BINARY") or "ffmpeg"
    if command_exists(candidate):
        return candidate
    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise UsageError(
            "Required binary not found: ffmpeg. Install ffmpeg, pass --ffmpeg, or install "
            "imageio-ffmpeg for the bundled binary fallback."
        ) from exc
    try:
        bundled = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover - depends on local install
        raise UsageError(
            "Could not resolve ffmpeg. Install ffmpeg, pass --ffmpeg, or verify imageio-ffmpeg."
        ) from exc
    if not command_exists(bundled):
        raise UsageError(
            "imageio-ffmpeg did not provide a usable ffmpeg binary. Pass --ffmpeg explicitly."
        )
    return bundled


def resolve_ffprobe_binary(override: str | None, ffmpeg: str | None = None) -> str | None:
    candidate = override or os.environ.get("FFPROBE_BINARY") or "ffprobe"
    if command_exists(candidate):
        return candidate
    if ffmpeg:
        ffmpeg_path = Path(ffmpeg)
        sibling_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
        sibling = ffmpeg_path.with_name(sibling_name)
        if sibling.exists():
            return str(sibling)
    return None


def parse_ffmpeg_duration(stderr: str) -> float | None:
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if not match:
        return None
    hours = int(match.group(1))
    minutes = int(match.group(2))
    seconds = float(match.group(3))
    return hours * 3600 + minutes * 60 + seconds


def probe_duration(input_path: Path, ffprobe: str | None, ffmpeg: str | None = None) -> float:
    if ffprobe:
        result = run_process(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(input_path),
            ]
        )
        if result.returncode == 0:
            try:
                return float(result.stdout.strip())
            except ValueError:
                pass
    if ffmpeg:
        result = run_process(
            [
                ffmpeg,
                "-hide_banner",
                "-i",
                str(input_path),
            ]
        )
        duration = parse_ffmpeg_duration(result.stderr)
        if duration is not None:
            return duration
    raise UsageError(
        "Could not read media duration. Install ffprobe, pass --ffprobe, or provide a usable ffmpeg."
    )


def normalize_for_diarization(input_path: Path, output_path: Path, ffmpeg: str) -> None:
    result = run_process(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(input_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "flac",
            str(output_path),
        ]
    )
    if result.returncode != 0:
        raise UsageError(f"ffmpeg normalization failed:\n{result.stderr.strip()}")


def extract_chunk(
    input_path: Path,
    output_path: Path,
    start_seconds: float,
    duration_seconds: float,
    ffmpeg: str,
) -> None:
    codec_args = codec_arguments_for_output(output_path)
    result = run_process(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{start_seconds:.3f}",
            "-t",
            f"{duration_seconds:.3f}",
            "-i",
            str(input_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            *codec_args,
            str(output_path),
        ]
    )
    if result.returncode != 0:
        raise UsageError(f"ffmpeg chunk extraction failed:\n{result.stderr.strip()}")


def build_chunks(duration: float, chunk_seconds: int, overlap_seconds: float) -> list[tuple[float, float]]:
    if chunk_seconds <= 0:
        raise UsageError("chunk_seconds must be greater than zero.")
    if overlap_seconds < 0 or overlap_seconds >= chunk_seconds:
        raise UsageError("overlap_seconds must be non-negative and smaller than chunk_seconds.")
    windows: list[tuple[float, float]] = []
    start = 0.0
    while start < duration:
        end = min(duration, start + chunk_seconds)
        windows.append((start, end))
        if end >= duration:
            break
        start = max(0.0, end - overlap_seconds)
    return windows


def guess_mime_type(file_path: Path) -> str:
    return (
        EXPLICIT_MIME_TYPES.get(file_path.suffix.lower())
        or mimetypes.guess_type(file_path.name)[0]
        or "application/octet-stream"
    )


def codec_arguments_for_output(output_path: Path) -> list[str]:
    suffix = output_path.suffix.lower()
    if suffix == ".flac":
        return ["-c:a", "flac"]
    if suffix in {".ogg", ".opus"}:
        return ["-c:a", "libopus", "-b:a", "32k"]
    raise UsageError(
        f"Unsupported chunk format '{output_path.suffix}'. Use .flac, .ogg, or .opus."
    )


def encode_multipart(
    fields: list[tuple[str, str]],
    file_field: str,
    file_path: Path,
) -> tuple[bytes, str]:
    boundary = f"----codex-{uuid.uuid4().hex}"
    file_type = guess_mime_type(file_path)
    body = bytearray()

    def write_line(text: str) -> None:
        body.extend(text.encode("utf-8"))
        body.extend(b"\r\n")

    for key, value in fields:
        write_line(f"--{boundary}")
        write_line(f'Content-Disposition: form-data; name="{key}"')
        write_line("")
        write_line(value)

    write_line(f"--{boundary}")
    write_line(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{file_path.name}"'
    )
    write_line(f"Content-Type: {file_type}")
    write_line("")
    body.extend(file_path.read_bytes())
    body.extend(b"\r\n")
    write_line(f"--{boundary}--")
    return bytes(body), boundary


def post_transcription_request(
    profile: Profile,
    chunk_path: Path,
    language: str | None,
    prompt: str | None,
) -> dict[str, Any]:
    headers = {"User-Agent": "codex-transcribing-long-audio/1.0"}
    headers.update(profile.headers)
    api_key = None
    if profile.api_key or profile.api_key_env or profile.api_key_pool or profile.api_key_env_pool:
        api_key = next_api_key(profile)
    if api_key:
        prefix = f"{profile.auth_prefix} " if profile.auth_prefix else ""
        headers.setdefault(profile.auth_header, f"{prefix}{api_key}")

    fields = list(profile.fields.items())
    fields.append(("model", profile.model))
    if language or profile.language:
        fields.append(("language", language or profile.language or ""))
    if prompt or profile.prompt:
        fields.append(("prompt", prompt or profile.prompt or ""))
    if "response_format" not in profile.fields:
        fields.append(("response_format", "verbose_json"))
    if "timestamp_granularities[]" not in profile.fields:
        fields.append(("timestamp_granularities[]", "segment"))
        fields.append(("timestamp_granularities[]", "word"))

    body, boundary = encode_multipart(fields, "file", chunk_path)
    headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    request = urlrequest.Request(profile.endpoint, data=body, method="POST", headers=headers)

    last_error: Exception | None = None
    for attempt in range(1, profile.max_retries + 1):
        try:
            with urlrequest.urlopen(request, timeout=profile.request_timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
                return json.loads(raw)
        except urlerror.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            last_error = UsageError(f"HTTP {exc.code} from provider:\n{detail}")
            if exc.code not in (408, 409, 429, 500, 502, 503, 504):
                break
        except (urlerror.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
        if attempt < profile.max_retries:
            time.sleep(min(2 * attempt, 10))
    raise UsageError(f"Transcription request failed: {last_error}")


def post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int) -> dict[str, Any]:
    request = urlrequest.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urlrequest.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def delete_url(url: str, timeout: int) -> None:
    request = urlrequest.Request(url, method="DELETE")
    with urlrequest.urlopen(request, timeout=timeout):
        return


def should_retry_http(code: int) -> bool:
    return code in (408, 409, 425, 429, 500, 502, 503, 504)


def run_with_retries(label: str, attempts: int, fn) -> Any:
    """Retry with exponential backoff and jitter.

    Backoff schedule: 3s, 6s, 12s, 20s, 20s, ... (capped at 20s)
    This is much more resilient to API rate-limiting and transient
    connection resets than the old linear 2s/4s/6s schedule.
    """
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except urlerror.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            last_error = UsageError(f"{label} failed with HTTP {exc.code}:\n{detail}")
            if not should_retry_http(exc.code):
                break
        except (
            urlerror.URLError,
            TimeoutError,
            ConnectionAbortedError,
            ConnectionResetError,
            RetryableResponseError,
        ) as exc:
            last_error = exc
        if attempt < attempts:
            import random
            base_delay = min(3 * (2 ** (attempt - 1)), 20)  # 3, 6, 12, 20, 20
            jitter = random.uniform(0, base_delay * 0.3)  # up to 30% jitter
            time.sleep(base_delay + jitter)
    raise UsageError(f"{label} failed after {attempts} attempt(s): {last_error}")


class ChunkSkippedError(Exception):
    """Raised when a chunk should be skipped (e.g. RECITATION) rather than crashing."""


def extract_response_text(response_json: dict[str, Any]) -> str:
    candidates = response_json.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise UsageError(f"Gemini returned no candidates: {json.dumps(response_json, ensure_ascii=False)}")
    # Check for RECITATION or other non-content finishReasons before accessing content
    finish_reason = candidates[0].get("finishReason", "")
    if finish_reason == "RECITATION":
        raise ChunkSkippedError(
            f"Gemini refused to transcribe (RECITATION filter). "
            f"This chunk will be skipped."
        )
    content = candidates[0].get("content")
    if not isinstance(content, dict):
        if finish_reason:
            raise ChunkSkippedError(
                f"Gemini returned no content (finishReason={finish_reason}). Skipping chunk."
            )
        raise UsageError(f"Gemini returned no content: {json.dumps(response_json, ensure_ascii=False)}")
    parts = content.get("parts")
    if not isinstance(parts, list):
        raise UsageError(f"Gemini returned no parts: {json.dumps(response_json, ensure_ascii=False)}")
    text_parts = [str(part.get("text")) for part in parts if isinstance(part, dict) and part.get("text")]
    if not text_parts:
        raise UsageError(f"Gemini returned no text payload: {json.dumps(response_json, ensure_ascii=False)}")
    return "".join(text_parts)


def parse_json_payload(text: str) -> dict[str, Any]:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*|\s*```$", "", candidate, flags=re.DOTALL).strip()
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start >= 0 and end > start:
            return json.loads(candidate[start : end + 1])
        raise


def upload_file_to_gemini(profile: Profile, input_path: Path, api_key: str) -> dict[str, Any]:
    base_url = profile.endpoint.rstrip("/")
    mime_type = guess_mime_type(input_path)
    file_bytes = input_path.read_bytes()
    def start_upload() -> str:
        start_request = urlrequest.Request(
            f"{base_url}/upload/v1beta/files?key={api_key}",
            data=json.dumps({"file": {"display_name": input_path.name}}).encode("utf-8"),
            headers={
                "X-Goog-Upload-Protocol": "resumable",
                "X-Goog-Upload-Command": "start",
                "X-Goog-Upload-Header-Content-Length": str(len(file_bytes)),
                "X-Goog-Upload-Header-Content-Type": mime_type,
                "Content-Type": "application/json",
                "User-Agent": "codex-transcribing-long-audio/1.0",
            },
            method="POST",
        )
        with urlrequest.urlopen(start_request, timeout=profile.request_timeout) as response:
            upload_url = response.headers.get("X-Goog-Upload-URL")
        if not upload_url:
            raise UsageError("Gemini upload start response did not include X-Goog-Upload-URL.")
        return upload_url

    upload_url = run_with_retries("Gemini upload start", profile.max_retries, start_upload)
    if not upload_url:
        raise UsageError("Gemini upload start response did not include X-Goog-Upload-URL.")

    def finalize_upload() -> dict[str, Any]:
        upload_request = urlrequest.Request(
            upload_url,
            data=file_bytes,
            headers={
                "Content-Length": str(len(file_bytes)),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            method="POST",
        )
        with urlrequest.urlopen(upload_request, timeout=profile.request_timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="replace"))

    payload = run_with_retries("Gemini upload finalize", profile.max_retries, finalize_upload)
    file_info = payload.get("file")
    if not isinstance(file_info, dict) or not file_info.get("uri") or not file_info.get("name"):
        raise UsageError(f"Gemini file upload returned unexpected payload: {payload}")
    return {"file": file_info, "mime_type": mime_type}


def build_gemini_prompt(
    language: str | None,
    custom_prompt: str | None,
    speaker_hints: list[dict[str, str]] | None = None,
) -> str:
    if custom_prompt:
        return custom_prompt
    language_hint = (
        f"The spoken language is expected to be {language}. " if language else ""
    )
    hint_block = ""
    if speaker_hints:
        lines = []
        for h in speaker_hints:
            name = h.get("name", "")
            notes = h.get("notes", "")
            entry = f"- {name}"
            if notes:
                entry += f" ({notes})"
            lines.append(entry)
        hint_block = (
            "The following speakers may appear in this recording:\n"
            + "\n".join(lines) + "\n"
            "Use these exact names as speaker labels when you can identify them. "
            "For any speaker not matching the above, use Speaker N labels.\n\n"
        )
    return (
        f"{hint_block}"
        f"{language_hint}"
        "Transcribe this recording into utterance-level JSON. "
        "Identify distinct speakers as Speaker 1, Speaker 2, and so on. "
        "Preserve the original spoken language in the text. "
        "Use approximate start_seconds and end_seconds for each utterance. "
        "Timestamps must be relative to the uploaded media, starting at 0.0. "
        "Return only valid JSON matching the schema."
    )


def transcribe_with_gemini(
    profile: Profile,
    input_path: Path,
    language: str | None,
    prompt: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    api_key = next_api_key(profile)

    base_url = profile.endpoint.rstrip("/")
    uploaded = upload_file_to_gemini(profile, input_path, api_key)
    file_info = uploaded["file"]
    mime_type = uploaded["mime_type"]

    schema = {
        "type": "object",
        "properties": {
            "language": {"type": "string"},
            "utterances": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "speaker": {"type": "string"},
                        "start_seconds": {"type": "number"},
                        "end_seconds": {"type": "number"},
                        "text": {"type": "string"},
                    },
                    "required": ["speaker", "start_seconds", "end_seconds", "text"],
                },
            },
        },
        "required": ["utterances"],
    }
    request_payload = {
        "contents": [
            {
                "parts": [
                    {"text": build_gemini_prompt(
                        language or profile.language,
                        prompt or profile.prompt,
                        speaker_hints=_load_speaker_hints(),
                    )},
                    {
                        "file_data": {
                            "mime_type": mime_type,
                            "file_uri": file_info["uri"],
                        }
                    },
                ]
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": schema,
            "temperature": 0.1,
        },
    }
    generation_config = request_payload["generationConfig"]
    thinking_level = profile.gemini_thinking_level
    if thinking_level:
        generation_config["thinkingConfig"] = {"thinkingLevel": thinking_level}

    def generate_and_parse() -> tuple[dict[str, Any], dict[str, Any]]:
        response = post_json(
            f"{base_url}/v1beta/{profile.model}:generateContent?key={api_key}",
            request_payload,
            {"User-Agent": "codex-transcribing-long-audio/1.0"},
            profile.request_timeout,
        )
        raw_text = extract_response_text(response)
        try:
            parsed_response = parse_json_payload(raw_text)
        except json.JSONDecodeError as exc:
            raise RetryableResponseError(f"Gemini returned invalid JSON: {exc}") from exc
        return response, parsed_response

    try:
        gemini_response, parsed = run_with_retries(
            "Gemini generateContent",
            profile.max_retries,
            generate_and_parse,
        )
    finally:
        try:
            delete_url(f"{base_url}/v1beta/{file_info['name']}?key={api_key}", profile.request_timeout)
        except Exception:
            pass

    raw_utterances = parsed.get("utterances")
    if not isinstance(raw_utterances, list):
        raise UsageError(f"Gemini response did not contain utterances: {parsed}")

    utterances: list[dict[str, Any]] = []
    for item in raw_utterances:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        speaker = str(item.get("speaker") or "Speaker ?").strip() or "Speaker ?"
        start = item.get("start_seconds")
        end = item.get("end_seconds")
        if not text or start is None or end is None:
            continue
        utterances.append(
            {
                "start": max(0.0, float(start)),
                "end": max(float(start), float(end)),
                "speaker": speaker,
                "text": text,
            }
        )
    if not utterances:
        raise UsageError(f"Gemini returned no usable utterances: {parsed}")
    utterances.sort(key=lambda item: (float(item["start"]), float(item["end"])))
    return utterances, {
        "uploaded_file": file_info,
        "raw_result": parsed,
        "api_key_pool_size": len(resolve_api_key_candidates(profile)),
    }


def normalize_match_text(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold(), flags=re.UNICODE)


def utterance_match_score(left: dict[str, Any], right: dict[str, Any]) -> float:
    left_text = normalize_match_text(str(left.get("text") or ""))
    right_text = normalize_match_text(str(right.get("text") or ""))
    if not left_text or not right_text:
        return 0.0
    if left_text == right_text:
        text_score = 1.0
    elif left_text in right_text or right_text in left_text:
        text_score = min(len(left_text), len(right_text)) / max(len(left_text), len(right_text))
    else:
        text_score = difflib.SequenceMatcher(None, left_text, right_text).ratio()

    left_start = float(left["start"])
    left_end = float(left["end"])
    right_start = float(right["start"])
    right_end = float(right["end"])
    overlap = max(0.0, min(left_end, right_end) - max(left_start, right_start))
    if overlap > 0:
        shorter = max(0.1, min(left_end - left_start, right_end - right_start))
        time_score = min(1.0, overlap / shorter)
    else:
        midpoint_gap = abs(((left_start + left_end) / 2) - ((right_start + right_end) / 2))
        time_score = max(0.0, 1.0 - (midpoint_gap / 1.5))
    return text_score + 0.35 * time_score


def absolutize_gemini_utterances(
    utterances: list[dict[str, Any]],
    chunk_start: float,
) -> list[dict[str, Any]]:
    absolute: list[dict[str, Any]] = []
    for item in utterances:
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        start = max(0.0, float(item["start"])) + chunk_start
        end = max(float(item["end"]), float(item["start"])) + chunk_start
        absolute.append(
            {
                "start": start,
                "end": end,
                "speaker": str(item.get("speaker") or "Speaker ?").strip() or "Speaker ?",
                "text": text,
            }
        )
    absolute.sort(key=lambda item: (float(item["start"]), float(item["end"])))
    return absolute


def enforce_monotonic_starts(
    utterances: list[dict[str, Any]],
    minimum_start: float,
) -> list[dict[str, Any]]:
    """Ensure timestamps are non-decreasing WITHIN a chunk.

    Unlike the old version which force-pushed all timestamps forward from
    ``minimum_start`` (causing cumulative drift across chunks), this version
    only fixes inversions *within* the given list.  Cross-chunk alignment is
    handled separately by ``align_chunk_timestamps``.
    """
    if not utterances:
        return utterances
    stabilized: list[dict[str, Any]] = []
    last_start = float(utterances[0]["start"])
    for item in utterances:
        start = max(float(item["start"]), last_start)
        end = max(start, float(item["end"]))
        stabilized.append({**item, "start": start, "end": end})
        last_start = start
    return stabilized


def align_chunk_timestamps(
    new_utterances: list[dict[str, Any]],
    prior_records: list[dict[str, Any]],
    committed_end: float,
    overlap_seconds: float,
) -> list[dict[str, Any]]:
    """Anchor-based time alignment across chunks.

    Instead of force-pushing every timestamp forward (which drifts cumulatively),
    find the best matching utterance pair in the overlap region and compute a
    single offset to shift the entire new chunk.
    """
    if not prior_records or not new_utterances:
        return new_utterances

    overlap_window = max(5.0, overlap_seconds + 2.0)
    prior_window = [
        item for item in prior_records
        if float(item["end"]) >= committed_end - overlap_window
    ]
    current_window = [
        item for item in new_utterances
        if float(item["start"]) <= committed_end + max(1.5, overlap_seconds + 0.5)
    ]

    if not prior_window or not current_window:
        return new_utterances

    # Find the best matching pair in the overlap region
    best_score = 0.0
    best_offset = 0.0
    for curr in current_window:
        for prev in prior_window:
            score = utterance_match_score(curr, prev)
            if score > best_score:
                best_score = score
                # Offset = where the prior says it is - where the new chunk says it is
                best_offset = float(prev["start"]) - float(curr["start"])

    # Only apply offset if we have a confident match
    if best_score < 0.8 or abs(best_offset) < 0.01:
        return new_utterances

    # Apply uniform offset to all utterances in this chunk
    aligned: list[dict[str, Any]] = []
    for item in new_utterances:
        aligned.append({
            **item,
            "start": float(item["start"]) + best_offset,
            "end": float(item["end"]) + best_offset,
        })
    return aligned


def dedup_overlap_utterances(
    new_utterances: list[dict[str, Any]],
    prior_records: list[dict[str, Any]],
    committed_end: float,
) -> list[dict[str, Any]]:
    """Remove duplicate utterances from the overlap region.

    Uses both timestamp AND text similarity to detect duplicates,
    unlike the old approach which only checked ``end > committed_end``.
    """
    if not prior_records or not new_utterances:
        return new_utterances

    # Get the tail of prior records for comparison
    prior_tail = [
        item for item in prior_records
        if float(item["end"]) >= committed_end - 10.0
    ]
    if not prior_tail:
        # Fall back to simple time-based dedup
        return [
            item for item in new_utterances
            if float(item["end"]) > committed_end + 0.05 and str(item["text"]).strip()
        ]

    result: list[dict[str, Any]] = []
    for item in new_utterances:
        text = str(item.get("text", "")).strip()
        if not text:
            continue

        # Check if this utterance is a duplicate of something already committed
        is_dup = False
        for prev in prior_tail:
            # Time overlap check
            time_overlap = (
                min(float(item["end"]), float(prev["end"]))
                - max(float(item["start"]), float(prev["start"]))
            )
            if time_overlap <= 0:
                continue

            # Text similarity check
            norm_new = normalize_match_text(text)
            norm_prev = normalize_match_text(str(prev.get("text", "")))
            if not norm_new or not norm_prev:
                continue

            if norm_new == norm_prev:
                is_dup = True
                break
            if norm_new in norm_prev or norm_prev in norm_new:
                shorter = min(len(norm_new), len(norm_prev))
                longer = max(len(norm_new), len(norm_prev))
                if shorter / longer > 0.6:
                    is_dup = True
                    break

        if not is_dup:
            result.append(item)

    return result


def remap_gemini_provider_speakers(
    utterances: list[dict[str, Any]],
    prior_records: list[dict[str, Any]],
    committed_end: float,
    overlap_seconds: float,
) -> list[dict[str, Any]]:
    """Map local speaker labels to global ones using overlap matching.

    FIX: Removed the random-assignment fallback that caused speaker identity
    swaps.  Unmatched local speakers now keep their original labels; a
    post-processing pass (``consolidate_speakers``) handles merging later.
    """
    if not prior_records:
        return utterances

    known_speakers = merge_unique(str(item["speaker"]) for item in prior_records if item.get("speaker"))
    local_speakers = merge_unique(str(item["speaker"]) for item in utterances if item.get("speaker"))
    if not known_speakers or not local_speakers:
        return utterances

    overlap_window = max(5.0, overlap_seconds + 2.0)
    prior_window = [
        item
        for item in prior_records
        if float(item["end"]) >= committed_end - overlap_window
    ]
    current_window = [
        item
        for item in utterances
        if float(item["start"]) <= committed_end + max(1.5, overlap_seconds + 0.5)
    ]
    pair_scores: dict[tuple[str, str], float] = {}
    for current in current_window:
        for previous in prior_window:
            score = utterance_match_score(current, previous)
            if score < 0.7:
                continue
            pair_key = (str(current["speaker"]), str(previous["speaker"]))
            pair_scores[pair_key] = pair_scores.get(pair_key, 0.0) + score

    speaker_map: dict[str, str] = {}
    used_global: set[str] = set()
    for (local_speaker, global_speaker), score in sorted(
        pair_scores.items(),
        key=lambda item: item[1],
        reverse=True,
    ):
        if score < 0.85:
            continue
        if local_speaker in speaker_map or global_speaker in used_global:
            continue
        speaker_map[local_speaker] = global_speaker
        used_global.add(global_speaker)

    # FIX: Instead of randomly assigning unmatched speakers to unused known
    # speakers (which caused identity swaps), keep original labels.
    # The consolidate_speakers() post-processing pass will merge them later.
    for local_speaker in local_speakers:
        if local_speaker not in speaker_map:
            speaker_map[local_speaker] = local_speaker

    return [
        {
            **item,
            "speaker": speaker_map.get(str(item["speaker"]), str(item["speaker"])),
        }
        for item in utterances
    ]


def determine_gemini_chunk_jobs(
    profile: Profile,
    requested_jobs: int | None,
    chunk_count: int,
) -> int:
    if chunk_count <= 1:
        return 1
    if requested_jobs is not None:
        return max(1, min(requested_jobs, chunk_count))
    available_keys = len(resolve_api_key_candidates(profile))
    return max(1, min(available_keys, chunk_count))


def normalize_provider_speaker(raw_speaker: str, speaker_map: dict[str, str]) -> str:
    if raw_speaker not in speaker_map:
        speaker_map[raw_speaker] = f"Speaker {len(speaker_map) + 1}"
    return speaker_map[raw_speaker]


def extract_provider_utterances(
    response_json: dict[str, Any],
    chunk_start: float,
    committed_end: float,
    speaker_map: dict[str, str],
) -> list[dict[str, Any]]:
    sources: list[Any] = []
    if isinstance(response_json.get("utterances"), list):
        sources = response_json["utterances"]
    elif isinstance(response_json.get("results"), dict) and isinstance(
        response_json["results"].get("utterances"), list
    ):
        sources = response_json["results"]["utterances"]
    elif isinstance(response_json.get("segments"), list) and any(
        isinstance(item, dict) and "speaker" in item for item in response_json["segments"]
    ):
        sources = response_json["segments"]

    utterances: list[dict[str, Any]] = []
    for item in sources:
        if not isinstance(item, dict) or "speaker" not in item:
            continue
        text = str(item.get("text") or item.get("utterance") or "").strip()
        if not text:
            continue
        start = item.get("start")
        end = item.get("end")
        if start is None or end is None:
            continue
        start = float(start) + chunk_start
        end = float(end) + chunk_start
        if end <= committed_end + 0.05:
            continue
        speaker = normalize_provider_speaker(str(item["speaker"]), speaker_map)
        utterances.append({"start": start, "end": end, "speaker": speaker, "text": text})
    return utterances


def run_pyannote_diarization(
    normalized_audio: Path,
    model_id: str,
    hf_token: str,
) -> list[dict[str, Any]]:
    try:
        from pyannote.audio import Pipeline
    except ImportError as exc:
        raise UsageError(
            "pyannote.audio is not installed. Use speaker_backend=provider, or run this "
            "script inside a Python 3.10/3.11 environment with pyannote.audio installed."
        ) from exc

    pipeline = Pipeline.from_pretrained(model_id, use_auth_token=hf_token)
    diarization = pipeline(str(normalized_audio))

    labels: dict[str, str] = {}
    segments: list[dict[str, Any]] = []
    for turn, _, raw_speaker in diarization.itertracks(yield_label=True):
        if raw_speaker not in labels:
            labels[raw_speaker] = f"Speaker {len(labels) + 1}"
        segments.append(
            {
                "start": float(turn.start),
                "end": float(turn.end),
                "speaker": labels[raw_speaker],
            }
        )
    return segments


def overlapping_speaker(
    start: float,
    end: float,
    diarization_segments: list[dict[str, Any]],
    cursor: int,
) -> tuple[str | None, int]:
    while cursor < len(diarization_segments) and diarization_segments[cursor]["end"] <= start:
        cursor += 1
    best_speaker = None
    best_overlap = 0.0
    index = cursor
    while index < len(diarization_segments) and diarization_segments[index]["start"] < end:
        segment = diarization_segments[index]
        overlap = min(end, segment["end"]) - max(start, segment["start"])
        if overlap > best_overlap:
            best_overlap = overlap
            best_speaker = str(segment["speaker"])
        index += 1
    return best_speaker, cursor


def extract_timed_words(
    response_json: dict[str, Any],
    chunk_start: float,
    committed_end: float,
) -> list[dict[str, Any]]:
    words = response_json.get("words")
    if not isinstance(words, list):
        return []
    extracted: list[dict[str, Any]] = []
    for item in words:
        if not isinstance(item, dict):
            continue
        if item.get("start") is None or item.get("end") is None:
            continue
        token = str(item.get("word") or "").strip()
        if not token:
            continue
        start = float(item["start"]) + chunk_start
        end = float(item["end"]) + chunk_start
        if end <= committed_end + 0.05:
            continue
        extracted.append({"start": start, "end": end, "text": token})
    return extracted


def extract_segment_items(
    response_json: dict[str, Any],
    chunk_start: float,
    committed_end: float,
) -> list[dict[str, Any]]:
    segments = response_json.get("segments")
    if not isinstance(segments, list):
        text = str(response_json.get("text") or "").strip()
        return [{"start": chunk_start, "end": chunk_start, "text": text}] if text else []

    extracted: list[dict[str, Any]] = []
    for item in segments:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        start = item.get("start")
        end = item.get("end")
        if not text or start is None or end is None:
            continue
        start = float(start) + chunk_start
        end = float(end) + chunk_start
        if end <= committed_end + 0.05:
            continue
        extracted.append({"start": start, "end": end, "text": text})
    return extracted


def contains_cjk(text: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def join_tokens(tokens: Iterable[str]) -> str:
    text = ""
    no_space_before = set(",.!?;:%)]}\uFF0C\u3002\uFF01\uFF1F\uFF1B\uFF1A\u3001")
    no_space_after = set("([{")
    for raw_token in tokens:
        token = raw_token.strip()
        if not token:
            continue
        if not text:
            text = token
        elif token[0] in no_space_before:
            text += token
        elif text[-1] in no_space_after:
            text += token
        elif contains_cjk(text[-1]) or contains_cjk(token[0]):
            text += token
        else:
            text += " " + token
    return text.strip()


def group_word_items(
    words: list[dict[str, Any]],
    diarization_segments: list[dict[str, Any]] | None,
    gap_threshold: float = 0.8,
) -> list[dict[str, Any]]:
    if not words:
        return []
    utterances: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    cursor = 0
    for word in words:
        speaker = None
        if diarization_segments is not None:
            speaker, cursor = overlapping_speaker(
                float(word["start"]),
                float(word["end"]),
                diarization_segments,
                cursor,
            )
        label = speaker or "Speaker ?"
        if (
            current
            and current["speaker"] == label
            and float(word["start"]) - float(current["end"]) <= gap_threshold
        ):
            current["tokens"].append(str(word["text"]))
            current["end"] = float(word["end"])
            continue
        if current:
            utterances.append(
                {
                    "start": current["start"],
                    "end": current["end"],
                    "speaker": current["speaker"],
                    "text": join_tokens(current["tokens"]),
                }
            )
        current = {
            "start": float(word["start"]),
            "end": float(word["end"]),
            "speaker": label,
            "tokens": [str(word["text"])],
        }
    if current:
        utterances.append(
            {
                "start": current["start"],
                "end": current["end"],
                "speaker": current["speaker"],
                "text": join_tokens(current["tokens"]),
            }
        )
    return [item for item in utterances if item["text"]]


def label_segments_with_speakers(
    items: list[dict[str, Any]],
    diarization_segments: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    labeled: list[dict[str, Any]] = []
    cursor = 0
    for item in items:
        speaker = None
        if diarization_segments is not None:
            speaker, cursor = overlapping_speaker(
                float(item["start"]),
                float(item["end"]),
                diarization_segments,
                cursor,
            )
        labeled.append(
            {
                "start": float(item["start"]),
                "end": float(item["end"]),
                "speaker": speaker or "Speaker ?",
                "text": str(item["text"]).strip(),
            }
        )
    return [item for item in labeled if item["text"]]


def can_merge(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return left["speaker"] == right["speaker"] and float(right["start"]) - float(left["end"]) <= 0.75


def format_timestamp(seconds: float) -> str:
    milliseconds = int(round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, remainder = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d}.{remainder:03d}"


class TranscriptWriter:
    def __init__(self, output_path: Path, stream_stdout: bool) -> None:
        self.output_path = output_path
        self.stream_stdout = stream_stdout
        self.records: list[dict[str, Any]] = []
        self.pending: dict[str, Any] | None = None
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.output_path.write_text("", encoding="utf-8")

    def push_many(self, utterances: list[dict[str, Any]]) -> None:
        for utterance in utterances:
            self.push(utterance)

    def push(self, utterance: dict[str, Any]) -> None:
        if self.pending and can_merge(self.pending, utterance):
            self.pending["end"] = utterance["end"]
            self.pending["text"] = join_tokens([self.pending["text"], utterance["text"]])
            return
        self._flush_pending()
        self.pending = utterance

    def close(self) -> None:
        self._flush_pending()

    def _flush_pending(self) -> None:
        if not self.pending:
            return
        line = (
            f"[{format_timestamp(float(self.pending['start']))} - "
            f"{format_timestamp(float(self.pending['end']))}] "
            f"{self.pending['speaker']}: {self.pending['text']}"
        )
        with self.output_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        if self.stream_stdout:
            print(line)
        self.records.append(dict(self.pending))
        self.pending = None


def ensure_output_path(path: Path, overwrite: bool) -> None:
    if path.exists() and not overwrite:
        raise UsageError(f"Output already exists: {path}. Pass --overwrite to replace it.")
    path.parent.mkdir(parents=True, exist_ok=True)


def redact_profile(profile: Profile) -> dict[str, Any]:
    data = asdict(profile)
    if data.get("api_key"):
        data["api_key"] = "***"
    if data.get("api_key_pool"):
        data["api_key_pool"] = [f"***{index + 1}" for index, _ in enumerate(data["api_key_pool"])]
    if data.get("hf_token"):
        data["hf_token"] = "***"
    return data


def handle_profile_add(args: argparse.Namespace) -> int:
    store = load_profile_store()
    profiles = store["profiles"]
    if args.name in profiles and not args.replace:
        raise UsageError(f"Profile already exists: {args.name}. Pass --replace to overwrite it.")
    profile = Profile(
        name=args.name,
        endpoint=args.endpoint,
        model=args.model,
        provider_kind=args.provider_kind,
        api_key=args.api_key,
        api_key_env=args.api_key_env,
        api_key_pool=args.api_key_pool,
        api_key_env_pool=args.api_key_env_pool,
        auth_header=args.auth_header,
        auth_prefix=args.auth_prefix,
        headers=parse_kv_pairs(args.header),
        fields=parse_kv_pairs(args.field),
        chunk_seconds=args.chunk_seconds,
        overlap_seconds=args.overlap_seconds,
        request_timeout=args.request_timeout,
        max_retries=args.max_retries,
        language=args.language,
        prompt=args.prompt,
        speaker_backend=args.speaker_backend,
        gemini_thinking_level=args.gemini_thinking_level,
        no_json=args.no_json,
        diarization_model=args.diarization_model,
        hf_token=args.hf_token,
        hf_token_env=args.hf_token_env,
    )
    profiles[args.name] = asdict(profile)
    if args.default or not store.get("default_profile"):
        store["default_profile"] = args.name
    save_profile_store(store)
    print(f"Saved profile: {args.name}")
    return 0


def handle_profile_add_key(args: argparse.Namespace) -> int:
    store = load_profile_store()
    profiles = store.get("profiles", {})
    if args.name not in profiles:
        raise UsageError(f"Unknown profile: {args.name}")
    profile_data = dict(profiles[args.name])
    api_key_pool = list(profile_data.get("api_key_pool") or [])
    api_key_env_pool = list(profile_data.get("api_key_env_pool") or [])

    if bool(args.api_key) == bool(args.api_key_env):
        raise UsageError("Provide exactly one of --api-key or --api-key-env.")

    if args.api_key:
        api_key_pool = merge_unique([*api_key_pool, args.api_key])
        profile_data["api_key_pool"] = api_key_pool
    if args.api_key_env:
        api_key_env_pool = merge_unique([*api_key_env_pool, args.api_key_env])
        profile_data["api_key_env_pool"] = api_key_env_pool

    profiles[args.name] = profile_data
    save_profile_store(store)
    print(
        f"Updated key pool for {args.name}: {len(api_key_pool)} direct key(s), "
        f"{len(api_key_env_pool)} env key(s)"
    )
    return 0


def handle_profile_list(_: argparse.Namespace) -> int:
    store = load_profile_store()
    default_profile = store.get("default_profile")
    profiles = store.get("profiles", {})
    if not profiles:
        print("No profiles saved.")
        return 0
    for name in sorted(profiles):
        marker = "*" if name == default_profile else " "
        profile = profile_from_store(name, profiles[name])
        print(f"{marker} {name} | {profile.model} | {profile.speaker_backend} | {profile.endpoint}")
    return 0


def handle_profile_show(args: argparse.Namespace) -> int:
    profile = get_profile(args.name)
    print(json.dumps(redact_profile(profile), indent=2, ensure_ascii=False))
    return 0


def handle_profile_remove(args: argparse.Namespace) -> int:
    store = load_profile_store()
    profiles = store.get("profiles", {})
    if args.name not in profiles:
        raise UsageError(f"Unknown profile: {args.name}")
    del profiles[args.name]
    if store.get("default_profile") == args.name:
        store["default_profile"] = next(iter(sorted(profiles)), None)
    save_profile_store(store)
    print(f"Removed profile: {args.name}")
    return 0


def handle_profile_set_default(args: argparse.Namespace) -> int:
    store = load_profile_store()
    profiles = store.get("profiles", {})
    if args.name not in profiles:
        raise UsageError(f"Unknown profile: {args.name}")
    store["default_profile"] = args.name
    save_profile_store(store)
    print(f"Default profile: {args.name}")
    return 0


def derive_outputs(input_path: Path, output: str | None, json_output: str | None) -> tuple[Path, Path]:
    output_path = (
        Path(output).expanduser().resolve()
        if output
        else input_path.with_suffix("").with_name(input_path.stem + ".speaker.txt")
    )
    resolved_json = (
        Path(json_output).expanduser().resolve()
        if json_output
        else output_path.with_suffix(".json")
    )
    return output_path, resolved_json


def transcribe_gemini_path(
    *,
    input_path: Path,
    profile: Profile,
    output_path: Path,
    json_output: Path,
    language: str | None,
    prompt: str | None,
    speaker_backend: str,
    chunk_seconds: int | None,
    overlap_seconds: float | None,
    diarization_model: str | None,
    ffmpeg_override: str | None,
    ffprobe_override: str | None,
    chunk_jobs: int | None,
    no_json: bool,
    quiet: bool,
    speaker_threshold: float | None = None,
    voiceprints_override: str | None = None,
) -> dict[str, Any]:
    selected_chunk_seconds = chunk_seconds or profile.chunk_seconds
    selected_overlap_seconds = (
        overlap_seconds if overlap_seconds is not None else profile.overlap_seconds
    )

    ffmpeg: str | None = None
    ffprobe: str | None = None
    duration: float | None = None
    chunks: list[tuple[float, float]] | None = None
    try:
        ffmpeg = resolve_ffmpeg_binary(ffmpeg_override)
    except UsageError:
        if speaker_backend == "pyannote":
            raise
        ffmpeg = None

    if ffmpeg:
        ffprobe = resolve_ffprobe_binary(ffprobe_override, ffmpeg)
        duration = probe_duration(input_path, ffprobe, ffmpeg)
        chunks = build_chunks(duration, selected_chunk_seconds, selected_overlap_seconds)

    with tempfile.TemporaryDirectory(prefix=f"{SKILL_NAME}-") as temp_dir_name:
        temp_dir = Path(temp_dir_name)
        diarization_segments: list[dict[str, Any]] | None = None
        if speaker_backend == "pyannote":
            hf_token = resolve_secret(profile.hf_token, profile.hf_token_env, "HF token")
            if not hf_token:
                raise UsageError(
                    "speaker_backend=pyannote requires hf_token or hf_token_env in the profile."
                )
            normalized_audio = temp_dir / "normalized.flac"
            if not quiet:
                print("Running global diarization pass...")
            normalize_for_diarization(input_path, normalized_audio, ffmpeg or "")
            diarization_segments = run_pyannote_diarization(
                normalized_audio,
                diarization_model or profile.diarization_model,
                hf_token,
            )

        writer = TranscriptWriter(output_path, stream_stdout=not quiet)
        provider_meta: dict[str, Any]

        if ffmpeg and chunks and len(chunks) > 1:
            chunk_specs: list[dict[str, Any]] = []
            for index, (start, end) in enumerate(chunks, start=1):
                chunk_path = temp_dir / f"gemini-chunk-{index:04d}.ogg"
                if not quiet:
                    print(
                        f"[extract {index}/{len(chunks)}] "
                        f"{format_timestamp(start)} -> {format_timestamp(end)}"
                    )
                extract_chunk(input_path, chunk_path, start, end - start, ffmpeg)
                chunk_specs.append(
                    {
                        "index": index,
                        "start": start,
                        "end": end,
                        "path": chunk_path,
                    }
                )

            selected_chunk_jobs = determine_gemini_chunk_jobs(
                profile,
                chunk_jobs,
                len(chunk_specs),
            )
            if not quiet:
                print(
                    f"Gemini chunking enabled: {len(chunk_specs)} chunk(s), "
                    f"chunk_jobs={selected_chunk_jobs}"
                )

            def chunk_worker(spec: dict[str, Any]) -> dict[str, Any]:
                try:
                    utterances, meta = transcribe_with_gemini(
                        profile,
                        Path(spec["path"]),
                        language=language,
                        prompt=prompt,
                    )
                except ChunkSkippedError as exc:
                    if not quiet:
                        print(
                            f"[SKIPPED {spec['index']}/{len(chunk_specs)}] {exc}"
                        )
                    return {
                        "index": spec["index"],
                        "start": spec["start"],
                        "end": spec["end"],
                        "utterances": [],
                        "provider_meta": {"skipped": True, "reason": str(exc)},
                    }
                return {
                    "index": spec["index"],
                    "start": spec["start"],
                    "end": spec["end"],
                    "utterances": utterances,
                    "provider_meta": meta,
                }

            chunk_results: dict[int, dict[str, Any]] = {}
            skipped_chunks: list[int] = []
            if selected_chunk_jobs == 1:
                for spec in chunk_specs:
                    if not quiet:
                        print(f"[transcribe {spec['index']}/{len(chunk_specs)}] {spec['path'].name}")
                    result = chunk_worker(spec)
                    chunk_results[int(result["index"])] = result
                    if result["provider_meta"].get("skipped"):
                        skipped_chunks.append(int(result["index"]))
            else:
                with concurrent.futures.ThreadPoolExecutor(max_workers=selected_chunk_jobs) as executor:
                    futures = {
                        executor.submit(chunk_worker, spec): spec
                        for spec in chunk_specs
                    }
                    for future in concurrent.futures.as_completed(futures):
                        spec = futures[future]
                        try:
                            result = future.result()
                        except Exception as exc:
                            if not quiet:
                                print(
                                    f"[FAILED {spec['index']}/{len(chunk_specs)}] {exc}"
                                )
                            result = {
                                "index": spec["index"],
                                "start": spec["start"],
                                "end": spec["end"],
                                "utterances": [],
                                "provider_meta": {"skipped": True, "reason": str(exc)},
                            }
                        chunk_results[int(result["index"])] = result
                        if result["provider_meta"].get("skipped"):
                            skipped_chunks.append(int(result["index"]))
                        elif not quiet:
                            print(
                                f"[chunk done {spec['index']}/{len(chunk_specs)}] "
                                f"{format_timestamp(float(spec['start']))} -> "
                                f"{format_timestamp(float(spec['end']))}"
                            )

            # Retry failed chunks one more time (with backoff)
            if skipped_chunks:
                if not quiet:
                    print(f"WARNING: {len(skipped_chunks)} chunk(s) failed, retrying: {skipped_chunks}")
                import random
                for retry_index in list(skipped_chunks):
                    retry_spec = chunk_specs[retry_index - 1]
                    time.sleep(5 + random.uniform(0, 5))  # wait 5-10s before retry
                    if not quiet:
                        print(
                            f"[retry {retry_index}/{len(chunk_specs)}] "
                            f"{format_timestamp(float(retry_spec['start']))} -> "
                            f"{format_timestamp(float(retry_spec['end']))}"
                        )
                    try:
                        result = chunk_worker(retry_spec)
                        if not result["provider_meta"].get("skipped"):
                            chunk_results[retry_index] = result
                            skipped_chunks.remove(retry_index)
                            if not quiet:
                                print(f"[retry OK {retry_index}/{len(chunk_specs)}] recovered!")
                        else:
                            if not quiet:
                                print(f"[retry FAILED {retry_index}/{len(chunk_specs)}] still skipped")
                    except Exception as exc:
                        if not quiet:
                            print(f"[retry FAILED {retry_index}/{len(chunk_specs)}] {exc}")

            if skipped_chunks and not quiet:
                print(f"FINAL WARNING: {len(skipped_chunks)} chunk(s) could not be recovered: {skipped_chunks}")

            committed_end = -1.0
            chunk_meta: list[dict[str, Any]] = []
            for index in sorted(chunk_results):
                result = chunk_results[index]
                absolute = absolutize_gemini_utterances(
                    result["utterances"],
                    float(result["start"]),
                )
                if speaker_backend == "pyannote":
                    prepared = label_segments_with_speakers(absolute, diarization_segments)
                elif speaker_backend == "none":
                    prepared = [{**item, "speaker": "Speaker ?"} for item in absolute]
                else:
                    prepared = remap_gemini_provider_speakers(
                        absolute,
                        writer.records,
                        committed_end,
                        selected_overlap_seconds,
                    )

                # FIX: Use anchor-based alignment instead of force-push
                prepared = align_chunk_timestamps(
                    prepared,
                    writer.records,
                    committed_end,
                    selected_overlap_seconds,
                )

                # FIX: Use text-aware dedup instead of time-only dedup
                prepared = dedup_overlap_utterances(
                    prepared,
                    writer.records,
                    committed_end,
                )

                # Only fix intra-chunk inversions (no cross-chunk shift)
                minimum_start = float(writer.records[-1]["start"]) if writer.records else -1.0
                prepared = enforce_monotonic_starts(prepared, minimum_start)
                if prepared:
                    writer.push_many(prepared)
                    committed_end = max(committed_end, max(float(item["end"]) for item in prepared))

                chunk_meta.append(
                    {
                        "index": index,
                        "start": float(result["start"]),
                        "end": float(result["end"]),
                        "utterance_count": len(result["utterances"]),
                        "provider_meta": result["provider_meta"],
                    }
                )

            writer.close()
            provider_meta = {
                "mode": "chunked",
                "duration_seconds": duration,
                "chunk_count": len(chunk_specs),
                "chunk_jobs": selected_chunk_jobs,
                "api_key_pool_size": len(resolve_api_key_candidates(profile)),
                "chunks": chunk_meta,
            }
        else:
            utterances, gemini_meta = transcribe_with_gemini(
                profile,
                input_path,
                language=language,
                prompt=prompt,
            )
            absolute = absolutize_gemini_utterances(utterances, 0.0)
            if speaker_backend == "pyannote":
                prepared = label_segments_with_speakers(absolute, diarization_segments)
            elif speaker_backend == "none":
                prepared = [{**item, "speaker": "Speaker ?"} for item in absolute]
            else:
                prepared = absolute
            prepared = enforce_monotonic_starts(prepared, -1.0)
            writer.push_many(prepared)
            writer.close()
            provider_meta = {
                "mode": "whole_file",
                "duration_seconds": duration,
                "chunk_count": 1,
                "chunk_jobs": 1,
                **gemini_meta,
            }

        # --- Speaker identification post-processing ---
        final_records = _run_speaker_identification(
            writer.records, input_path, ffmpeg,
            speaker_threshold=speaker_threshold,
            voiceprints_override=voiceprints_override,
            quiet=quiet,
        )
        if final_records is not writer.records:
            try:
                from speaker_engine import rewrite_txt_with_names
                rewrite_txt_with_names(output_path, final_records)
            except Exception as exc:
                if not quiet:
                    print(f"[speaker-id] TXT rewrite failed: {exc}")

        payload = {
            "skill": SKILL_NAME,
            "provider_kind": profile.provider_kind,
            "input": str(input_path),
            "output": str(output_path),
            "duration_seconds": duration,
            "profile": profile.name,
            "speaker_backend": speaker_backend,
            "chunk_seconds": selected_chunk_seconds if provider_meta["mode"] == "chunked" else None,
            "overlap_seconds": (
                selected_overlap_seconds if provider_meta["mode"] == "chunked" else None
            ),
            "utterances": final_records,
            "provider_meta": provider_meta,
        }
        if not no_json:
            json_output.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        return payload


def transcribe_path(
    *,
    input_path: Path,
    profile: Profile,
    output_path: Path,
    json_output: Path,
    language: str | None,
    prompt: str | None,
    speaker_backend: str | None,
    chunk_seconds: int | None,
    overlap_seconds: float | None,
    diarization_model: str | None,
    ffmpeg_override: str | None,
    ffprobe_override: str | None,
    chunk_jobs: int | None,
    no_json: bool,
    overwrite: bool,
    quiet: bool,
    speaker_threshold: float | None = None,
    voiceprints_override: str | None = None,
) -> dict[str, Any]:
    if not input_path.exists():
        raise UsageError(f"Input file not found: {input_path}")

    ensure_output_path(output_path, overwrite)
    if not no_json:
        ensure_output_path(json_output, overwrite)
    selected_backend = speaker_backend or profile.speaker_backend

    if profile.provider_kind == "gemini":
        return transcribe_gemini_path(
            input_path=input_path,
            profile=profile,
            output_path=output_path,
            json_output=json_output,
            language=language,
            prompt=prompt,
            speaker_backend=selected_backend,
            chunk_seconds=chunk_seconds,
            overlap_seconds=overlap_seconds,
            diarization_model=diarization_model,
            ffmpeg_override=ffmpeg_override,
            ffprobe_override=ffprobe_override,
            chunk_jobs=chunk_jobs,
            no_json=no_json,
            quiet=quiet,
            speaker_threshold=speaker_threshold,
            voiceprints_override=voiceprints_override,
        )

    ffmpeg = resolve_ffmpeg_binary(ffmpeg_override)
    ffprobe = resolve_ffprobe_binary(ffprobe_override, ffmpeg)
    duration = probe_duration(input_path, ffprobe, ffmpeg)
    selected_chunk_seconds = chunk_seconds or profile.chunk_seconds
    selected_overlap_seconds = (
        overlap_seconds if overlap_seconds is not None else profile.overlap_seconds
    )
    diarization_segments: list[dict[str, Any]] | None = None
    chunks = build_chunks(duration, selected_chunk_seconds, selected_overlap_seconds)
    speaker_map: dict[str, str] = {}

    with tempfile.TemporaryDirectory(prefix=f"{SKILL_NAME}-") as temp_dir_name:
        temp_dir = Path(temp_dir_name)
        if selected_backend == "pyannote":
            hf_token = resolve_secret(profile.hf_token, profile.hf_token_env, "HF token")
            if not hf_token:
                raise UsageError(
                    "speaker_backend=pyannote requires hf_token or hf_token_env in the profile."
                )
            normalized_audio = temp_dir / "normalized.flac"
            if not quiet:
                print("Running global diarization pass...")
            normalize_for_diarization(input_path, normalized_audio, ffmpeg)
            diarization_segments = run_pyannote_diarization(
                normalized_audio,
                diarization_model or profile.diarization_model,
                hf_token,
            )

        writer = TranscriptWriter(output_path, stream_stdout=not quiet)
        committed_end = -1.0
        for index, (start, end) in enumerate(chunks, start=1):
            chunk_path = temp_dir / f"chunk-{index:04d}.flac"
            if not quiet:
                print(f"[{index}/{len(chunks)}] {format_timestamp(start)} -> {format_timestamp(end)}")
            extract_chunk(input_path, chunk_path, start, end - start, ffmpeg)
            response_json = post_transcription_request(
                profile,
                chunk_path,
                language=language,
                prompt=prompt,
            )

            if selected_backend == "provider":
                utterances = extract_provider_utterances(
                    response_json,
                    start,
                    committed_end,
                    speaker_map,
                )
                if not utterances:
                    raise UsageError(
                        "Provider did not return speaker-labeled utterances. Switch to "
                        "speaker_backend=pyannote or use a diarizing endpoint."
                    )
            else:
                timed_words = extract_timed_words(response_json, start, committed_end)
                if timed_words:
                    utterances = group_word_items(
                        timed_words,
                        diarization_segments if selected_backend == "pyannote" else None,
                    )
                else:
                    segment_items = extract_segment_items(response_json, start, committed_end)
                    utterances = label_segments_with_speakers(
                        segment_items,
                        diarization_segments if selected_backend == "pyannote" else None,
                    )

            if utterances:
                writer.push_many(utterances)
                committed_end = max(committed_end, max(float(item["end"]) for item in utterances))

        writer.close()

        # --- Speaker identification post-processing ---
        final_records = _run_speaker_identification(
            writer.records, input_path, ffmpeg,
            speaker_threshold=speaker_threshold,
            voiceprints_override=voiceprints_override,
            quiet=quiet,
        )
        if final_records is not writer.records:
            try:
                from speaker_engine import rewrite_txt_with_names
                rewrite_txt_with_names(output_path, final_records)
            except Exception as exc:
                if not quiet:
                    print(f"[speaker-id] TXT rewrite failed: {exc}")

        payload = {
            "skill": SKILL_NAME,
            "provider_kind": profile.provider_kind,
            "input": str(input_path),
            "output": str(output_path),
            "duration_seconds": duration,
            "profile": profile.name,
            "speaker_backend": selected_backend,
            "chunk_seconds": selected_chunk_seconds,
            "overlap_seconds": selected_overlap_seconds,
            "utterances": final_records,
        }
        if not no_json:
            json_output.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        return payload


def handle_transcribe(args: argparse.Namespace) -> int:
    input_path = Path(args.input_path).expanduser().resolve()
    profile = get_profile(args.profile)
    if args.gemini_thinking_level:
        profile.gemini_thinking_level = args.gemini_thinking_level
    no_json = args.no_json or profile.no_json
    output_path, json_output = derive_outputs(input_path, args.output, args.json_output)
    transcribe_path(
        input_path=input_path,
        profile=profile,
        output_path=output_path,
        json_output=json_output,
        language=args.language,
        prompt=args.prompt,
        speaker_backend=args.speaker_backend,
        chunk_seconds=args.chunk_seconds,
        overlap_seconds=args.overlap_seconds,
        diarization_model=args.diarization_model,
        ffmpeg_override=args.ffmpeg,
        ffprobe_override=args.ffprobe,
        chunk_jobs=args.chunk_jobs,
        no_json=no_json,
        overwrite=args.overwrite,
        quiet=args.quiet,
        speaker_threshold=args.speaker_threshold,
        voiceprints_override=args.voiceprints,
    )
    print(f"TXT transcript: {output_path}")
    if not no_json:
        print(f"JSON transcript: {json_output}")
    return 0


def handle_transcribe_many(args: argparse.Namespace) -> int:
    profile = get_profile(args.profile)
    if args.gemini_thinking_level:
        profile.gemini_thinking_level = args.gemini_thinking_level
    no_json = args.no_json or profile.no_json
    inputs = [Path(item).expanduser().resolve() for item in args.input_paths]
    output_dir = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir
        else inputs[0].parent
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    jobs = max(1, min(args.jobs, len(inputs)))
    start_time = time.perf_counter()
    results: list[dict[str, Any]] = []

    def worker(input_path: Path) -> dict[str, Any]:
        stem = input_path.stem
        output_path = output_dir / f"{stem}.speaker.txt"
        json_output = output_dir / f"{stem}.speaker.json"
        file_start = time.perf_counter()
        payload = transcribe_path(
            input_path=input_path,
            profile=profile,
            output_path=output_path,
            json_output=json_output,
            language=args.language,
            prompt=args.prompt,
            speaker_backend=args.speaker_backend,
            chunk_seconds=args.chunk_seconds,
            overlap_seconds=args.overlap_seconds,
            diarization_model=args.diarization_model,
            ffmpeg_override=args.ffmpeg,
            ffprobe_override=args.ffprobe,
            chunk_jobs=args.chunk_jobs if args.chunk_jobs is not None else 1,
            no_json=no_json,
            overwrite=args.overwrite,
            quiet=True,
            speaker_threshold=args.speaker_threshold,
            voiceprints_override=args.voiceprints,
        )
        elapsed = time.perf_counter() - file_start
        result = {
            "input": str(input_path),
            "txt_output": str(output_path),
            "elapsed_seconds": round(elapsed, 2),
            "utterance_count": len(payload.get("utterances", [])),
        }
        if not no_json:
            result["json_output"] = str(json_output)
        return result

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as executor:
        futures = {executor.submit(worker, input_path): input_path for input_path in inputs}
        for future in concurrent.futures.as_completed(futures):
            input_path = futures[future]
            try:
                result = future.result()
            except Exception as exc:
                print(f"[failed] {input_path.name}: {exc}", file=sys.stderr)
                raise
            results.append(result)
            print(f"[done] {input_path.name} in {result['elapsed_seconds']:.2f}s -> {result['txt_output']}")

    total_elapsed = round(time.perf_counter() - start_time, 2)
    summary = {
        "jobs": jobs,
        "total_elapsed_seconds": total_elapsed,
        "files": sorted(results, key=lambda item: item["input"]),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Chunk long recordings, call a configurable transcription endpoint, and emit speaker-labeled transcripts."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    profile_parser = subparsers.add_parser("profile", help="Manage saved provider profiles.")
    profile_subparsers = profile_parser.add_subparsers(dest="profile_command", required=True)

    add_parser = profile_subparsers.add_parser("add", help="Create or update a profile.")
    add_parser.add_argument("name")
    add_parser.add_argument("--endpoint", required=True)
    add_parser.add_argument("--model", required=True)
    add_parser.add_argument(
        "--provider-kind",
        choices=["openai_compatible", "gemini"],
        default="openai_compatible",
    )
    add_parser.add_argument("--api-key")
    add_parser.add_argument("--api-key-env")
    add_parser.add_argument("--api-key-pool", action="append", default=[])
    add_parser.add_argument("--api-key-env-pool", action="append", default=[])
    add_parser.add_argument("--auth-header", default="Authorization")
    add_parser.add_argument("--auth-prefix", default="Bearer")
    add_parser.add_argument("--header", action="append", default=[], help="Repeat key=value.")
    add_parser.add_argument("--field", action="append", default=[], help="Repeat key=value.")
    add_parser.add_argument("--chunk-seconds", type=int, default=DEFAULT_CHUNK_SECONDS)
    add_parser.add_argument("--overlap-seconds", type=float, default=DEFAULT_OVERLAP_SECONDS)
    add_parser.add_argument("--request-timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    add_parser.add_argument("--max-retries", type=int, default=DEFAULT_RETRIES)
    add_parser.add_argument("--language")
    add_parser.add_argument("--prompt")
    add_parser.add_argument(
        "--speaker-backend",
        choices=["provider", "pyannote", "none"],
        default="pyannote",
    )
    add_parser.add_argument(
        "--gemini-thinking-level",
        choices=["minimal", "low", "medium", "high"],
    )
    add_parser.add_argument("--diarization-model", default="pyannote/speaker-diarization-3.1")
    add_parser.add_argument("--hf-token")
    add_parser.add_argument("--hf-token-env")
    add_parser.add_argument("--default", action="store_true")
    add_parser.add_argument("--replace", action="store_true")
    add_parser.add_argument("--no-json", action="store_true", default=False, help="Skip JSON sidecar output by default.")
    add_parser.set_defaults(handler=handle_profile_add)

    list_parser = profile_subparsers.add_parser("list", help="List profiles.")
    list_parser.set_defaults(handler=handle_profile_list)

    show_parser = profile_subparsers.add_parser("show", help="Show one profile.")
    show_parser.add_argument("name", nargs="?")
    show_parser.set_defaults(handler=handle_profile_show)

    add_key_parser = profile_subparsers.add_parser(
        "add-key",
        help="Append one API key or API key env var to an existing profile pool.",
    )
    add_key_parser.add_argument("name")
    add_key_parser.add_argument("--api-key")
    add_key_parser.add_argument("--api-key-env")
    add_key_parser.set_defaults(handler=handle_profile_add_key)

    remove_parser = profile_subparsers.add_parser("remove", help="Delete a profile.")
    remove_parser.add_argument("name")
    remove_parser.set_defaults(handler=handle_profile_remove)

    default_parser = profile_subparsers.add_parser("set-default", help="Set the default profile.")
    default_parser.add_argument("name")
    default_parser.set_defaults(handler=handle_profile_set_default)

    transcribe_parser = subparsers.add_parser("transcribe", help="Transcribe one recording.")
    transcribe_parser.add_argument("input_path")
    transcribe_parser.add_argument("--profile")
    transcribe_parser.add_argument("--output")
    transcribe_parser.add_argument("--json-output")
    transcribe_parser.add_argument("--language")
    transcribe_parser.add_argument("--prompt")
    transcribe_parser.add_argument(
        "--gemini-thinking-level",
        choices=["minimal", "low", "medium", "high"],
    )
    transcribe_parser.add_argument("--chunk-seconds", type=int)
    transcribe_parser.add_argument("--overlap-seconds", type=float)
    transcribe_parser.add_argument("--speaker-backend", choices=["provider", "pyannote", "none"])
    transcribe_parser.add_argument("--diarization-model")
    transcribe_parser.add_argument("--ffmpeg")
    transcribe_parser.add_argument("--ffprobe")
    transcribe_parser.add_argument("--chunk-jobs", type=int)
    transcribe_parser.add_argument("--overwrite", action="store_true")
    transcribe_parser.add_argument("--quiet", action="store_true")
    transcribe_parser.add_argument("--no-json", action="store_true", default=False, help="Skip JSON sidecar output.")
    transcribe_parser.add_argument("--speaker-threshold", type=float, help="Cosine similarity threshold for speaker identification (default: 0.70).")
    transcribe_parser.add_argument("--voiceprints", help="Path to voiceprints.json for speaker identification.")
    transcribe_parser.set_defaults(handler=handle_transcribe)

    many_parser = subparsers.add_parser(
        "transcribe-many",
        help="Transcribe multiple recordings in parallel.",
    )
    many_parser.add_argument("input_paths", nargs="+")
    many_parser.add_argument("--profile")
    many_parser.add_argument("--output-dir")
    many_parser.add_argument("--language")
    many_parser.add_argument("--prompt")
    many_parser.add_argument(
        "--gemini-thinking-level",
        choices=["minimal", "low", "medium", "high"],
    )
    many_parser.add_argument("--chunk-seconds", type=int)
    many_parser.add_argument("--overlap-seconds", type=float)
    many_parser.add_argument("--speaker-backend", choices=["provider", "pyannote", "none"])
    many_parser.add_argument("--diarization-model")
    many_parser.add_argument("--ffmpeg")
    many_parser.add_argument("--ffprobe")
    many_parser.add_argument("--chunk-jobs", type=int)
    many_parser.add_argument("--jobs", type=int, default=2)
    many_parser.add_argument("--overwrite", action="store_true")
    many_parser.add_argument("--no-json", action="store_true", default=False, help="Skip JSON sidecar output.")
    many_parser.add_argument("--speaker-threshold", type=float, help="Cosine similarity threshold for speaker identification (default: 0.70).")
    many_parser.add_argument("--voiceprints", help="Path to voiceprints.json for speaker identification.")
    many_parser.set_defaults(handler=handle_transcribe_many)

    # ---- speaker subcommand ----
    speaker_parser = subparsers.add_parser("speaker", help="Manage speaker voiceprints for identification.")
    speaker_subparsers = speaker_parser.add_subparsers(dest="speaker_command", required=True)

    enroll_parser = speaker_subparsers.add_parser("enroll", help="Enroll a speaker from audio sample(s).")
    enroll_parser.add_argument("name", help="Display name of the speaker (e.g. '张三').")
    enroll_parser.add_argument("audio_paths", nargs="+", help="One or more audio files of this speaker.")
    enroll_parser.add_argument("--notes", help="Description (e.g. '男性，声音低沉，普通话').")
    enroll_parser.add_argument("--ffmpeg", help="Path to ffmpeg binary.")
    enroll_parser.add_argument("--voiceprints", help="Path to voiceprints.json.")
    enroll_parser.set_defaults(handler=handle_speaker_enroll)

    list_spk_parser = speaker_subparsers.add_parser("list", help="List enrolled speakers.")
    list_spk_parser.add_argument("--voiceprints", help="Path to voiceprints.json.")
    list_spk_parser.set_defaults(handler=handle_speaker_list)

    remove_spk_parser = speaker_subparsers.add_parser("remove", help="Remove an enrolled speaker.")
    remove_spk_parser.add_argument("name", help="Name of the speaker to remove.")
    remove_spk_parser.add_argument("--voiceprints", help="Path to voiceprints.json.")
    remove_spk_parser.set_defaults(handler=handle_speaker_remove)

    verify_parser = speaker_subparsers.add_parser("verify", help="Compare two audio files for speaker similarity.")
    verify_parser.add_argument("audio_a", help="First audio file.")
    verify_parser.add_argument("audio_b", help="Second audio file.")
    verify_parser.add_argument("--ffmpeg", help="Path to ffmpeg binary.")
    verify_parser.set_defaults(handler=handle_speaker_verify)

    return parser


# ---------------------------------------------------------------------------
# Speaker identification helpers (shared by Gemini and OpenAI paths)
# ---------------------------------------------------------------------------

def _load_speaker_hints() -> list[dict[str, str]] | None:
    """Load enrolled speaker hints for Gemini prompt injection (Tier 3)."""
    try:
        from speaker_engine import get_enrolled_speaker_hints, has_voiceprints
        if has_voiceprints():
            return get_enrolled_speaker_hints()
    except Exception:
        pass
    return None


def _run_speaker_identification(
    records: list[dict[str, Any]],
    input_path: Path,
    ffmpeg: str | None,
    speaker_threshold: float | None = None,
    voiceprints_override: str | None = None,
    quiet: bool = False,
) -> list[dict[str, Any]]:
    """Attempt speaker identification as a post-processing step.

    Returns the original records unchanged if:
    - speechbrain is not installed
    - no voiceprints are enrolled
    - any error occurs (graceful degradation)
    """
    try:
        from speaker_engine import has_voiceprints, identify_speakers
    except ImportError:
        return records

    store_path = Path(voiceprints_override) if voiceprints_override else None
    if not has_voiceprints(store_path):
        return records

    if not ffmpeg:
        if not quiet:
            print("[speaker-id] ffmpeg not available, skipping speaker identification.")
        return records

    threshold = speaker_threshold if speaker_threshold is not None else 0.70
    try:
        return identify_speakers(
            records=records,
            audio_path=input_path,
            ffmpeg=ffmpeg,
            threshold=threshold,
            voiceprint_store_path=store_path,
            quiet=quiet,
        )
    except Exception as exc:
        if not quiet:
            print(f"[speaker-id] Speaker identification failed (non-fatal): {exc}")
        return records


# ---------------------------------------------------------------------------
# Speaker subcommand handlers
# ---------------------------------------------------------------------------

def handle_speaker_enroll(args: argparse.Namespace) -> int:
    from speaker_engine import enroll_speaker
    audio_files = [Path(p).expanduser().resolve() for p in args.audio_paths]
    for af in audio_files:
        if not af.exists():
            raise UsageError(f"Audio file not found: {af}")
    store_path = Path(args.voiceprints) if args.voiceprints else None
    ffmpeg_bin = args.ffmpeg if hasattr(args, "ffmpeg") and args.ffmpeg else None
    info = enroll_speaker(
        name=args.name,
        audio_paths=audio_files,
        ffmpeg=ffmpeg_bin,
        notes=args.notes,
        store_path=store_path,
    )
    count = info.get("enrollment_count", 1)
    print(f"✅ Enrolled speaker: {args.name} ({count} sample(s) total)")
    if info.get("notes"):
        print(f"   Notes: {info['notes']}")
    return 0


def handle_speaker_list(args: argparse.Namespace) -> int:
    from speaker_engine import list_speakers
    store_path = Path(args.voiceprints) if args.voiceprints else None
    speakers = list_speakers(store_path)
    if not speakers:
        print("No speakers enrolled. Use 'speaker enroll' to register.")
        return 0
    print(f"Enrolled speakers ({len(speakers)}):")
    for spk in speakers:
        notes = f" | {spk['notes']}" if spk.get('notes') else ""
        sources = f" | {len(spk.get('audio_sources', []))} sample(s)" if spk.get('audio_sources') else ""
        print(f"  • {spk['name']}{notes}{sources}")
    return 0


def handle_speaker_remove(args: argparse.Namespace) -> int:
    from speaker_engine import remove_speaker
    store_path = Path(args.voiceprints) if args.voiceprints else None
    if remove_speaker(args.name, store_path):
        print(f"✅ Removed speaker: {args.name}")
    else:
        print(f"⚠️ Speaker not found: {args.name}")
    return 0


def handle_speaker_verify(args: argparse.Namespace) -> int:
    from speaker_engine import verify_audio
    a = Path(args.audio_a).expanduser().resolve()
    b = Path(args.audio_b).expanduser().resolve()
    if not a.exists():
        raise UsageError(f"File not found: {a}")
    if not b.exists():
        raise UsageError(f"File not found: {b}")
    ffmpeg_bin = args.ffmpeg if hasattr(args, "ffmpeg") and args.ffmpeg else None
    similarity = verify_audio(a, b, ffmpeg_bin)
    print(f"Cosine similarity: {similarity:.4f}")
    if similarity >= 0.80:
        print("✅ Very likely the same speaker")
    elif similarity >= 0.70:
        print("🟡 Probably the same speaker")
    elif similarity >= 0.55:
        print("⚠️ Uncertain — could be the same speaker")
    else:
        print("❌ Likely different speakers")
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.handler(args)
    except UsageError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
