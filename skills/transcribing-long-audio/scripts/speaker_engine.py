#!/usr/bin/env python3
"""Speaker identification engine for the transcribing-long-audio skill.

Provides voice embedding extraction, voiceprint enrollment/management,
and post-transcription speaker matching using cosine similarity.

Dependencies (optional — the skill degrades gracefully without them):
  - speechbrain >= 1.0.0  (for ECAPA-TDNN embeddings)
  - torchaudio >= 2.0     (audio loading for SpeechBrain)
  - scipy                 (Hungarian algorithm for optimal matching)

All three are pulled in automatically by `pip install speechbrain`.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Lazy / optional imports — we only fail when the user actually tries to use
# speaker identification, not when the module is merely imported.
# ---------------------------------------------------------------------------

_engine_cache: dict[str, Any] = {}


def _require_speechbrain():
    """Import SpeechBrain lazily and cache the classifier."""
    if "classifier" in _engine_cache:
        return _engine_cache["classifier"]
    try:
        from speechbrain.inference.speaker import EncoderClassifier  # type: ignore
    except ImportError:
        try:
            from speechbrain.pretrained import EncoderClassifier  # type: ignore  # older API
        except ImportError:
            raise RuntimeError(
                "Speaker identification requires SpeechBrain.\n"
                "Install it with:  pip install speechbrain torchaudio\n"
                "Then re-run the command."
            )
    classifier = EncoderClassifier.from_hparams(
        source="speechbrain/spkrec-ecapa-voxceleb",
        savedir=str(_model_cache_dir()),
        run_opts={"device": "cpu"},
    )
    _engine_cache["classifier"] = classifier
    return classifier


def _require_numpy():
    try:
        import numpy as np
        return np
    except ImportError:
        raise RuntimeError("numpy is required for speaker identification (installed with speechbrain).")


def _model_cache_dir() -> Path:
    """Local cache directory for the ECAPA-TDNN model weights (~30 MB)."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
    d = base / "transcribing-long-audio" / "speaker-models"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# Voiceprint Store
# ---------------------------------------------------------------------------

DEFAULT_EMBEDDING_DIM = 192
VOICEPRINT_FILENAME = "voiceprints.json"


def voiceprints_path() -> Path:
    """Project-local voiceprints file (next to shared_profiles.json)."""
    return Path(__file__).resolve().parent.parent / "config" / VOICEPRINT_FILENAME


def load_voiceprint_store(path: Path | None = None) -> dict[str, Any]:
    """Load voiceprints from disk.  Returns empty store if not found."""
    p = path or voiceprints_path()
    if not p.exists():
        return _empty_store()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "speakers" in data:
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return _empty_store()


def save_voiceprint_store(store: dict[str, Any], path: Path | None = None) -> None:
    p = path or voiceprints_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(store, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _empty_store() -> dict[str, Any]:
    return {
        "version": "1.0",
        "model": "speechbrain/spkrec-ecapa-voxceleb",
        "embedding_dim": DEFAULT_EMBEDDING_DIM,
        "speakers": {},
    }


# ---------------------------------------------------------------------------
# Embedding Extraction
# ---------------------------------------------------------------------------

def extract_embedding(audio_path: Path, ffmpeg: str | None = None) -> list[float]:
    """Extract a 192-dim speaker embedding from an audio file.

    If the file is not .wav, we convert to 16 kHz mono WAV via ffmpeg first
    (SpeechBrain/torchaudio is picky about formats).
    """
    np = _require_numpy()
    classifier = _require_speechbrain()

    work_path = audio_path
    tmp_file = None
    try:
        if audio_path.suffix.lower() not in (".wav", ".flac"):
            # Convert to wav via ffmpeg
            ffmpeg_bin = ffmpeg or _find_ffmpeg()
            if not ffmpeg_bin:
                raise RuntimeError("ffmpeg is required to convert audio for speaker embedding extraction.")
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False, prefix="spk-emb-")
            tmp.close()
            tmp_file = Path(tmp.name)
            _convert_to_wav(audio_path, tmp_file, ffmpeg_bin)
            work_path = tmp_file

        embedding = classifier.encode_batch(
            classifier.load_audio(str(work_path)).unsqueeze(0)
        )
        vec = embedding.squeeze().cpu().numpy()
        # L2-normalize
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        return vec.tolist()
    finally:
        if tmp_file and tmp_file.exists():
            try:
                tmp_file.unlink()
            except OSError:
                pass


def extract_embedding_from_segment(
    audio_path: Path,
    start_sec: float,
    end_sec: float,
    ffmpeg: str,
) -> list[float]:
    """Extract embedding from a specific time range of an audio file."""
    duration = end_sec - start_sec
    if duration < 0.5:
        raise ValueError(f"Segment too short ({duration:.2f}s), need >= 0.5s")

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False, prefix="spk-seg-")
    tmp.close()
    tmp_path = Path(tmp.name)
    try:
        result = subprocess.run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{start_sec:.3f}",
                "-t", f"{duration:.3f}",
                "-i", str(audio_path),
                "-vn", "-ac", "1", "-ar", "16000",
                "-c:a", "pcm_s16le",
                str(tmp_path),
            ],
            check=False, text=True, encoding="utf-8", errors="replace",
            capture_output=True,
        )
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg segment extraction failed: {result.stderr.strip()}")
        return extract_embedding(tmp_path, ffmpeg)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Enrollment Operations
# ---------------------------------------------------------------------------

def enroll_speaker(
    name: str,
    audio_paths: list[Path],
    ffmpeg: str | None = None,
    notes: str | None = None,
    store_path: Path | None = None,
) -> dict[str, Any]:
    """Enroll a speaker by extracting and averaging embeddings from one or more audio files.

    If the speaker already exists, the new samples are incorporated via weighted
    averaging with the existing embedding.
    """
    np = _require_numpy()

    embeddings = []
    for ap in audio_paths:
        if not ap.exists():
            raise FileNotFoundError(f"Audio file not found: {ap}")
        emb = extract_embedding(ap, ffmpeg)
        embeddings.append(np.array(emb))

    if not embeddings:
        raise ValueError("No valid embeddings extracted.")

    new_mean = np.mean(embeddings, axis=0)

    store = load_voiceprint_store(store_path)
    speakers = store["speakers"]
    now_iso = datetime.now(timezone.utc).isoformat()

    if name in speakers:
        # Weighted average with existing enrollment
        existing = speakers[name]
        old_vec = np.array(existing["embedding"])
        old_count = existing.get("enrollment_count", 1)
        new_count = old_count + len(embeddings)
        combined = (old_vec * old_count + new_mean * len(embeddings)) / new_count
        # Re-normalize
        norm = float(np.linalg.norm(combined))
        if norm > 0:
            combined = combined / norm
        existing["embedding"] = combined.tolist()
        existing["enrollment_count"] = new_count
        existing["enrolled_at"] = now_iso
        existing["audio_sources"].extend(str(p.name) for p in audio_paths)
        if notes:
            existing["notes"] = notes
        speaker_info = existing
    else:
        # Normalize the mean
        norm = float(np.linalg.norm(new_mean))
        if norm > 0:
            new_mean = new_mean / norm
        speaker_info = {
            "display_name": name,
            "embedding": new_mean.tolist(),
            "enrollment_count": len(embeddings),
            "enrolled_at": now_iso,
            "audio_sources": [str(p.name) for p in audio_paths],
            "notes": notes or "",
        }
        speakers[name] = speaker_info

    save_voiceprint_store(store, store_path)
    return speaker_info


def remove_speaker(name: str, store_path: Path | None = None) -> bool:
    """Remove a speaker from the voiceprint store.  Returns True if found."""
    store = load_voiceprint_store(store_path)
    if name in store["speakers"]:
        del store["speakers"][name]
        save_voiceprint_store(store, store_path)
        return True
    return False


def list_speakers(store_path: Path | None = None) -> list[dict[str, Any]]:
    """Return summary info for each enrolled speaker."""
    store = load_voiceprint_store(store_path)
    result = []
    for name, info in store["speakers"].items():
        result.append({
            "name": name,
            "display_name": info.get("display_name", name),
            "enrollment_count": info.get("enrollment_count", 1),
            "enrolled_at": info.get("enrolled_at", ""),
            "notes": info.get("notes", ""),
            "audio_sources": info.get("audio_sources", []),
        })
    return result


def verify_audio(audio_a: Path, audio_b: Path, ffmpeg: str | None = None) -> float:
    """Return cosine similarity between two audio files (range -1 to 1)."""
    np = _require_numpy()
    emb_a = np.array(extract_embedding(audio_a, ffmpeg))
    emb_b = np.array(extract_embedding(audio_b, ffmpeg))
    return float(np.dot(emb_a, emb_b))


# ---------------------------------------------------------------------------
# Speaker Matching (core algorithm)
# ---------------------------------------------------------------------------

def _cosine_similarity_matrix(query_vecs: list, enrolled_vecs: list):
    """Compute NxM cosine similarity matrix."""
    np = _require_numpy()
    Q = np.array(query_vecs)   # (N, D)
    E = np.array(enrolled_vecs)  # (M, D)
    # Vectors should already be L2-normalized, but ensure it
    Q_norm = Q / (np.linalg.norm(Q, axis=1, keepdims=True) + 1e-10)
    E_norm = E / (np.linalg.norm(E, axis=1, keepdims=True) + 1e-10)
    return Q_norm @ E_norm.T  # (N, M)


def match_speakers(
    anonymous_embeddings: dict[str, list[float]],
    enrolled_embeddings: dict[str, list[float]],
    threshold: float = 0.70,
    margin: float = 0.08,
) -> dict[str, tuple[str, float]]:
    """Match anonymous speaker labels to enrolled identities.

    Uses cosine similarity + Hungarian algorithm for globally optimal 1:1 matching.

    Returns: {anonymous_label: (matched_name, confidence)} for all anonymous speakers.
    Unmatched speakers get (original_label, 0.0).
    """
    np = _require_numpy()

    anon_names = list(anonymous_embeddings.keys())
    enrolled_names = list(enrolled_embeddings.keys())

    if not anon_names or not enrolled_names:
        return {a: (a, 0.0) for a in anon_names}

    anon_vecs = [anonymous_embeddings[n] for n in anon_names]
    enrolled_vecs = [enrolled_embeddings[n] for n in enrolled_names]

    sim_matrix = _cosine_similarity_matrix(anon_vecs, enrolled_vecs)  # (N, M)

    # Try scipy Hungarian algorithm; fall back to greedy if unavailable
    try:
        from scipy.optimize import linear_sum_assignment
        # Hungarian wants a cost matrix (minimize), so negate similarities
        cost = -sim_matrix
        # Pad to square if needed
        n, m = cost.shape
        if n != m:
            max_dim = max(n, m)
            padded = np.zeros((max_dim, max_dim))
            padded[:n, :m] = cost
            row_ind, col_ind = linear_sum_assignment(padded)
        else:
            row_ind, col_ind = linear_sum_assignment(cost)
        assignments = list(zip(row_ind, col_ind))
    except ImportError:
        # Greedy fallback: repeatedly pick the highest similarity pair
        assignments = _greedy_match(sim_matrix)

    result: dict[str, tuple[str, float]] = {}
    used_enrolled: set[str] = set()

    for row_i, col_j in assignments:
        if row_i >= len(anon_names) or col_j >= len(enrolled_names):
            continue  # padding artifact
        score = float(sim_matrix[row_i, col_j])
        anon_name = anon_names[row_i]
        enrolled_name = enrolled_names[col_j]

        if score < threshold:
            result[anon_name] = (anon_name, 0.0)
            continue

        # Margin check: ensure this match is significantly better than alternatives
        row_scores = sorted(sim_matrix[row_i], reverse=True)
        if len(row_scores) >= 2 and (row_scores[0] - row_scores[1]) < margin:
            # Ambiguous match — not confident enough
            result[anon_name] = (anon_name, score)
            continue

        result[anon_name] = (enrolled_name, score)
        used_enrolled.add(enrolled_name)

    # Any anonymous speakers not in assignments
    for name in anon_names:
        if name not in result:
            result[name] = (name, 0.0)

    return result


def _greedy_match(sim_matrix) -> list[tuple[int, int]]:
    """Greedy 1:1 matching fallback when scipy is unavailable."""
    np = _require_numpy()
    n, m = sim_matrix.shape
    flat_indices = np.argsort(sim_matrix.ravel())[::-1]
    used_rows: set[int] = set()
    used_cols: set[int] = set()
    assignments: list[tuple[int, int]] = []
    for idx in flat_indices:
        r = int(idx // m)
        c = int(idx % m)
        if r in used_rows or c in used_cols:
            continue
        assignments.append((r, c))
        used_rows.add(r)
        used_cols.add(c)
        if len(assignments) >= min(n, m):
            break
    return assignments


# ---------------------------------------------------------------------------
# Representative Segment Selection
# ---------------------------------------------------------------------------

def select_representative_segments(
    utterances: list[dict[str, Any]],
    target_duration: float = 15.0,
    min_segment_length: float = 1.5,
    max_segments: int = 5,
) -> list[tuple[float, float]]:
    """Select the best audio segments for a speaker to extract their voiceprint.

    Strategy:
    1. Filter out segments shorter than min_segment_length (too noisy for embedding)
    2. Sort by duration (longest first — more stable embeddings)
    3. Prefer segments from the middle of the recording (less ambient noise)
    4. Greedily pick until target_duration is reached
    """
    candidates = []
    for utt in utterances:
        start = float(utt.get("start", 0))
        end = float(utt.get("end", 0))
        dur = end - start
        if dur >= min_segment_length:
            candidates.append((start, end, dur))

    if not candidates:
        # Fall back: take anything >= 0.5s
        for utt in utterances:
            start = float(utt.get("start", 0))
            end = float(utt.get("end", 0))
            dur = end - start
            if dur >= 0.5:
                candidates.append((start, end, dur))

    if not candidates:
        return []

    # Sort by duration descending, with a bonus for middle segments
    total_end = max(c[1] for c in candidates)
    mid = total_end / 2.0

    def score(c):
        dur = c[2]
        # Distance from middle (normalized 0-1, lower is better)
        mid_dist = abs((c[0] + c[1]) / 2.0 - mid) / (mid + 1.0)
        return dur * (1.0 - 0.3 * mid_dist)  # slight preference for middle

    candidates.sort(key=score, reverse=True)

    selected = []
    accumulated = 0.0
    for start, end, dur in candidates:
        if len(selected) >= max_segments:
            break
        if accumulated >= target_duration:
            break
        selected.append((start, end))
        accumulated += dur

    return selected


# ---------------------------------------------------------------------------
# Full Post-Transcription Speaker Identification Pipeline
# ---------------------------------------------------------------------------

def identify_speakers(
    records: list[dict[str, Any]],
    audio_path: Path,
    ffmpeg: str,
    threshold: float = 0.70,
    voiceprint_store_path: Path | None = None,
    quiet: bool = False,
) -> list[dict[str, Any]]:
    """Match anonymous speaker labels in transcription records to enrolled voiceprints.

    This is the main entry point called after transcription is complete.

    Returns: modified records with speaker labels replaced by real names where matched.
    """
    np = _require_numpy()

    store = load_voiceprint_store(voiceprint_store_path)
    enrolled = store.get("speakers", {})
    if not enrolled:
        if not quiet:
            print("[speaker-id] No enrolled speakers found, skipping identification.")
        return records

    if not quiet:
        print(f"[speaker-id] {len(enrolled)} enrolled speaker(s): {', '.join(enrolled.keys())}")

    # Build enrolled embedding dict
    enrolled_embeddings: dict[str, list[float]] = {}
    for name, info in enrolled.items():
        emb = info.get("embedding")
        if emb and len(emb) > 0:
            enrolled_embeddings[name] = emb

    if not enrolled_embeddings:
        if not quiet:
            print("[speaker-id] No valid enrolled embeddings, skipping.")
        return records

    # Group records by anonymous speaker label
    speaker_utterances: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        spk = str(rec.get("speaker", "Speaker ?"))
        speaker_utterances.setdefault(spk, []).append(rec)

    if not quiet:
        print(f"[speaker-id] Found {len(speaker_utterances)} anonymous speaker(s) in transcript")

    # Extract embeddings for each anonymous speaker
    anonymous_embeddings: dict[str, list[float]] = {}
    for spk_label, utts in speaker_utterances.items():
        segments = select_representative_segments(utts)
        if not segments:
            if not quiet:
                print(f"[speaker-id]   {spk_label}: no usable segments, skipping")
            continue

        if not quiet:
            total_dur = sum(e - s for s, e in segments)
            print(f"[speaker-id]   {spk_label}: extracting from {len(segments)} segment(s) ({total_dur:.1f}s)")

        # Extract embedding from each segment and average
        segment_embeddings = []
        for start, end in segments:
            try:
                emb = extract_embedding_from_segment(audio_path, start, end, ffmpeg)
                segment_embeddings.append(np.array(emb))
            except Exception as exc:
                if not quiet:
                    print(f"[speaker-id]     segment {start:.1f}-{end:.1f}s failed: {exc}")

        if not segment_embeddings:
            if not quiet:
                print(f"[speaker-id]   {spk_label}: all segments failed, skipping")
            continue

        mean_emb = np.mean(segment_embeddings, axis=0)
        norm = float(np.linalg.norm(mean_emb))
        if norm > 0:
            mean_emb = mean_emb / norm
        anonymous_embeddings[spk_label] = mean_emb.tolist()

    if not anonymous_embeddings:
        if not quiet:
            print("[speaker-id] Could not extract any speaker embeddings, skipping.")
        return records

    # Match
    matches = match_speakers(anonymous_embeddings, enrolled_embeddings, threshold=threshold)

    if not quiet:
        print("[speaker-id] Matching results:")
        for anon, (matched, conf) in sorted(matches.items()):
            if matched != anon:
                print(f"[speaker-id]   {anon} → {matched} (confidence: {conf:.3f})")
            else:
                label = f"(below threshold, conf={conf:.3f})" if conf > 0 else "(no match)"
                print(f"[speaker-id]   {anon} → kept as-is {label}")

    # Replace labels in records
    relabeled = []
    for rec in records:
        new_rec = dict(rec)
        old_speaker = str(rec.get("speaker", "Speaker ?"))
        if old_speaker in matches:
            matched_name, confidence = matches[old_speaker]
            new_rec["speaker_raw"] = old_speaker
            new_rec["speaker"] = matched_name
            new_rec["speaker_confidence"] = round(confidence, 4)
            new_rec["speaker_matched"] = (matched_name != old_speaker)
        relabeled.append(new_rec)

    return relabeled


def rewrite_txt_with_names(output_path: Path, records: list[dict[str, Any]]) -> None:
    """Rewrite the .txt transcript file using matched speaker names."""
    lines = []
    for rec in records:
        start = float(rec.get("start", 0))
        end = float(rec.get("end", 0))
        speaker = rec.get("speaker", "Speaker ?")
        text = rec.get("text", "")
        confidence = rec.get("speaker_confidence")

        ts_start = _format_timestamp(start)
        ts_end = _format_timestamp(end)

        if confidence is not None and confidence > 0:
            line = f"[{ts_start} - {ts_end}] {speaker} [{confidence:.2f}]: {text}"
        else:
            line = f"[{ts_start} - {ts_end}] {speaker}: {text}"
        lines.append(line)

    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _format_timestamp(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, remainder = divmod(ms, 3_600_000)
    m, remainder = divmod(remainder, 60_000)
    s, remainder = divmod(remainder, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{remainder:03d}"


def _find_ffmpeg() -> str | None:
    """Try to find ffmpeg in PATH or via imageio-ffmpeg."""
    import shutil
    which = shutil.which("ffmpeg")
    if which:
        return which
    try:
        import imageio_ffmpeg
        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and Path(bundled).exists():
            return bundled
    except (ImportError, Exception):
        pass
    return None


def _convert_to_wav(input_path: Path, output_path: Path, ffmpeg: str) -> None:
    """Convert any audio format to 16 kHz mono WAV."""
    result = subprocess.run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(input_path),
            "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le",
            str(output_path),
        ],
        check=False, text=True, encoding="utf-8", errors="replace",
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Audio conversion failed: {result.stderr.strip()}")


def has_voiceprints(store_path: Path | None = None) -> bool:
    """Quick check: are there any enrolled speakers?"""
    store = load_voiceprint_store(store_path)
    return bool(store.get("speakers"))


def get_enrolled_speaker_hints(store_path: Path | None = None) -> list[dict[str, str]]:
    """Return minimal speaker info for Gemini prompt injection (Tier 3)."""
    store = load_voiceprint_store(store_path)
    hints = []
    for name, info in store.get("speakers", {}).items():
        hints.append({
            "name": name,
            "notes": info.get("notes", ""),
        })
    return hints
