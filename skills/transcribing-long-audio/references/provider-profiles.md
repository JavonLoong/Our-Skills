# Provider Profiles

## Supported Contract

The bundled script targets OpenAI-compatible multipart transcription endpoints.

It also supports Google Gemini through the Files API and `generateContent` when `provider_kind=gemini`.

For this repo, the Gemini path was smoke-tested with `models/gemini-2.5-flash` and `api_key_env=GEMINI_API_KEY`.

Expected request shape:

- HTTP `POST`
- audio file in form field `file`
- model identifier in form field `model`
- optional fields such as `language`, `prompt`, and `response_format`
- bearer auth by default, or custom headers via the saved profile

Best response shape:

- `verbose_json`
- `words` timestamps for chunk boundary cleanup
- provider-native speaker labels in `utterances`, `results.utterances`, or `segments[].speaker`

If the endpoint does not return speaker labels, use `speaker_backend=pyannote` so the script can align word timestamps to a local diarization pass.

## Saved State

Profiles are stored in:

Windows:

`%LOCALAPPDATA%\transcribing-long-audio\profiles.json`

Other platforms:

`~/.config/transcribing-long-audio/profiles.json`

Each profile can save:

- `endpoint`
- `model`
- `api_key` or `api_key_env`
- `api_key_pool` and `api_key_env_pool` for round-robin concurrency
- `auth_header` and `auth_prefix`
- `headers` and extra form `fields`
- `chunk_seconds` and `overlap_seconds`
- `request_timeout` and `max_retries`
- `language` and `prompt`
- `speaker_backend`
- `diarization_model`
- `hf_token` or `hf_token_env`

Prefer `api_key_env` over storing plaintext keys when possible.

## Recommended Backends

### `provider_kind=gemini`

Use this when the provider is Google Gemini.

Behavior:

- uploads the source media with the Files API
- asks Gemini to return structured JSON utterances with speaker labels
- auto-chunks long recordings with overlap when `ffmpeg` is available
- writes TXT and JSON from the model response

Current tradeoff:

- this path can still fall back to whole-file upload when the recording fits in one chunk
- the script will try a bundled `imageio-ffmpeg` binary if system `ffmpeg` is missing
- for one large recording, `--chunk-jobs 2` is the practical starting point when two API keys are available
- for multiple recordings, use `transcribe-many --jobs 2` as the initial parallel setting and increase only after measuring real latency and error rate

### `speaker_backend=provider`

Use this when the provider already returns speaker-labeled utterances.

Pros:

- no local ML diarization dependency
- simpler environment
- faster setup

Risks:

- some providers reset speaker IDs after every chunk, so overlap-based speaker remapping should be validated on unfamiliar domains
- some providers do not return stable timestamps

### `speaker_backend=pyannote`

Use this when the provider returns timestamps but not speakers.

Pros:

- stable speakers across long recordings
- usually the best overall quality for interviews and meetings

Requirements:

- `ffmpeg`
- `ffprobe`
- `pyannote.audio`
- Hugging Face token with access to the selected diarization model
- preferably Python 3.10 or 3.11

### `speaker_backend=none`

Use this only when the audio is single-speaker or diarization is explicitly optional.

## Example Commands

Create a profile:

下面示例使用单行写法，便于直接复制到 PowerShell；在 Windows 上可优先用 `py -3`。

```powershell
py -3 scripts/transcribe_audio.py profile add work-openai --endpoint https://example.com/v1/audio/transcriptions --model gpt-4o-transcribe --api-key-env OPENAI_API_KEY --chunk-seconds 900 --overlap-seconds 3 --speaker-backend pyannote --hf-token-env PYANNOTE_AUTH_TOKEN --default
```

Inspect profiles:

```powershell
py -3 scripts/transcribe_audio.py profile list
py -3 scripts/transcribe_audio.py profile show work-openai
py -3 scripts/transcribe_audio.py profile add-key work-openai --api-key-env OPENAI_API_KEY_2
```

Transcribe:

```powershell
py -3 scripts/transcribe_audio.py transcribe .\meeting.mp3 --profile work-openai --output .\meeting.speaker.txt

py -3 scripts/transcribe_audio.py transcribe .\meeting.m4a --profile gemini-audio --chunk-jobs 2 --output .\meeting.gemini.speaker.txt
```

Use a custom ffmpeg path:

```powershell
py -3 scripts/transcribe_audio.py transcribe .\meeting.mp3 --profile work-openai --ffmpeg "C:\\tools\\ffmpeg\\bin\\ffmpeg.exe" --ffprobe "C:\\tools\\ffmpeg\\bin\\ffprobe.exe"
```

## Output Contract

The script writes:

- `*.speaker.txt`: timestamped speaker-labeled transcript
- `*.speaker.json`: machine-readable transcript metadata plus utterances
- `scripts/json_to_txt.py`: fallback renderer that regenerates the same TXT line format from `*.speaker.json`

TXT lines are formatted as:

```text
[00:00:12.340 - 00:00:15.980] Speaker 1: transcript text
```

## Operational Notes

- Keep chunk sizes conservative. Fifteen minutes with three seconds of overlap is a good default.
- The script requests segment and word timestamps by default. Do not remove them unless the provider rejects those fields.
- For very large recordings, let the script run end-to-end. Manual chunking usually makes speaker reconciliation worse.
- The script now keeps codec, extension, and MIME aligned for chunk uploads. `.flac` temp chunks are encoded as FLAC; `.ogg` / `.opus` temp chunks are encoded as OGG/Opus. If you change one of these formats, change the temp suffix and ffmpeg codec together.
- If `pyannote.audio` cannot be installed in the default interpreter, run the script from a dedicated Python 3.10 or 3.11 environment.
