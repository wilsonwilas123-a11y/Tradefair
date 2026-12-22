"""Voice notes to text, on the trader's own language, without sending the audio anywhere.

Nothing here leaves the machine it runs on: the audio is decoded by a locally downloaded faster-whisper model
and the text goes to `language_processor`. That is the whole privacy story, and it is also why the limits in this
file are strict — the model runs on the same ARM box that answers the question, so an unbounded upload is a way
to take the assistant down with three messages.

Decisions worth knowing about:

*   int8 compute on CPU. The float16 path needs a GPU this service will not have, and fp32 doubles the time
    for no accuracy a market transcription needs.
*   A queue with a hard limit and an immediate refusal when it is full. Waiting silently is worse: the trader
    holds the phone up, hears nothing, and gives up.
*   The audio file is deleted in a `finally`, and the tests assert it is gone. A voice note in a temp directory
    is a customer's voice, and this service has no reason to keep one.
*   Pidgin has no whisper language code. `language=None` plus an English/Pidgin `initial_prompt` beats forcing
    "en", which makes the model convert "dey" into "the".
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .config import Settings, get_settings

log = logging.getLogger("tradefair.ai.voice")

# Whisper works on 16 kHz mono; the duration check uses the decoded sample count, not the file size, because an
# mp3 of a 60-second note and a wav of a 4-second note have nothing useful in common by bytes alone.
WHISPER_SAMPLE_RATE = 16_000

# Bias the decoder toward the way this shop talks. faster-whisper uses the prompt as context for the first
# tokens, which measurably reduces "dey" → "the" and "na" → "now" compared with an English-only decode.
INITIAL_PROMPT = (
    "How much rice I get left? Wetin remain for garri? Who dey owe me? "
    "How market today? Abeg check my stock."
)

SUPPORTED_SUFFIXES = (".wav", ".mp3", ".m4a", ".ogg", ".webm", ".aac", ".flac")

# How long a queued recording waits before the caller is told to retry. A whisper decode on an ARM box is a few
# seconds; 45 means several traders can be served in turn without anybody's app hanging on a spinner, which is
# the failure mode that makes a feature get abandoned.
QUEUE_WAIT_SECONDS = 45.0


class VoiceError(Exception):
    """A reason the audio could not become text. Carries a sentence fit to show a trader."""

    code = "voice_error"
    retryable = False

    def __init__(self, message: str, *, code: Optional[str] = None, retryable: bool = False) -> None:
        super().__init__(message)
        self.trader_message = message
        if code:
            self.code = code
        self.retryable = retryable


class AudioTooLarge(VoiceError):
    code = "audio_too_large"

    def __init__(self, limit_bytes: int) -> None:
        super().__init__(
            "That recording is too long for me to transcribe. Try a shorter one, or type the question.",
            retryable=False,
        )
        self.limit_bytes = limit_bytes


class AudioTooLong(VoiceError):
    code = "audio_too_long"

    def __init__(self, limit_seconds: int) -> None:
        super().__init__(
            f"I can only listen for about {limit_seconds} seconds at a time. Ask me the short version.",
        )
        self.limit_seconds = limit_seconds


class AudioUnusable(VoiceError):
    code = "audio_unusable"

    def __init__(self) -> None:
        super().__init__("I could not hear anything in that recording. Try again, closer to the phone.")


class VoiceBusy(VoiceError):
    """The queue is full. Refusing beats queueing: the trader is standing at a counter, not in a waiting room."""

    code = "voice_busy"
    retryable = True

    def __init__(self) -> None:
        super().__init__(
            "Somebody is using my ears just now. Try again in a moment, or type the question."
        )


class ModelNotAvailable(VoiceError):
    code = "model_not_available"

    def __init__(self, detail: str = "") -> None:
        super().__init__(
            "Voice input is not set up on this server yet, so please type your question.",
        )
        self.detail = detail


@dataclass
class Transcript:
    text: str
    language: str
    seconds: float
    duration: float
    model: str
    # True when the model guessed the language rather than being told. Surfaced because a Pidgin question decoded
    # as English is the most likely way a wrong number reaches the brain, and the log needs to see it.
    detected: bool = False


Transcriber = Callable[[str], Transcript]


class VoiceService:
    """One bounded pool, one model, no retained audio.

    The pool exists because whisper on an ARM box takes seconds, not milliseconds: without a limit, four traders
    asking at once would each wait behind the others while the process swallows RAM. With a limit, the fourth
    gets a clear "try again" instead of a spinner.
    """

    def __init__(
        self,
        settings: Optional[Settings] = None,
        transcriber: Optional[Transcriber] = None,
        load_model: Optional[Callable[[Settings], object]] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._transcriber = transcriber
        self._load_model = load_model or _load_whisper_model
        self._model = None
        self._model_lock = threading.Lock()
        self._pool: Optional[ThreadPoolExecutor] = None
        self._pool_lock = threading.Lock()
        self._in_flight = 0
        # A bounded pool, not an unbounded one: `queue_limit` recordings may wait, and the one after that is
        # refused with a clear sentence rather than joining a line that never drains.
        self._pending = 0
        self._state_lock = threading.Lock()
        self._temp_root = Path(tempfile.gettempdir()) / "tradefair-voice"
        self._temp_root.mkdir(mode=0o700, parents=True, exist_ok=True)

    # ---------------------------------------------------------------- public API

    def transcribe_bytes(self, data: bytes, *, suffix: str = ".wav") -> Transcript:
        """Decode an upload. The bytes are written to a private temp file and destroyed before returning.

        `suffix` only picks the decoder hint; the content type from the app is never trusted to decide anything
        else, and the file name is generated here so a caller cannot influence the path.
        """
        if not data:
            raise AudioUnusable()
        if len(data) > self.settings.max_audio_bytes:
            raise AudioTooLarge(self.settings.max_audio_bytes)

        path = self._write_temp(data, suffix)
        try:
            return self._run(path)
        finally:
            _destroy(path)

    def transcribe_file(self, path: str | Path) -> Transcript:
        """For a path the caller already manages (the test fixture, or a local script)."""
        source = Path(path)
        if not source.is_file():
            raise AudioUnusable()
        size = source.stat().st_size
        if size > self.settings.max_audio_bytes:
            raise AudioTooLarge(self.settings.max_audio_bytes)
        return self._run(str(source))

    def shutdown(self) -> None:
        with self._pool_lock:
            if self._pool is not None:
                self._pool.shutdown(wait=False, cancel_futures=True)
                self._pool = None
        shutil.rmtree(self._temp_root, ignore_errors=True)

    # ---------------------------------------------------------------- internals

    def _write_temp(self, data: bytes, suffix: str) -> Path:
        suffix = suffix if suffix in SUPPORTED_SUFFIXES else ".wav"
        handle, name = tempfile.mkstemp(suffix=suffix, dir=self._temp_root)
        path = Path(name)
        try:
            os.write(handle, data)
        finally:
            os.close(handle)
        # 0600 by default from mkstemp; asserted rather than assumed, since the directory could predate this run.
        os.chmod(path, 0o600)
        return path

    def _run(self, path: str) -> Transcript:
        """Queue one decode, or refuse immediately when the queue is already full.

        The pool is created lazily and shared: a fresh ThreadPoolExecutor per request would spawn a thread each
        time and defeat the limit that is the whole point of this class.
        """
        limit = self.settings.max_concurrent_transcriptions + self.settings.transcription_queue_limit
        with self._state_lock:
            if self._pending >= limit:
                raise VoiceBusy()
            self._pending += 1
            self._in_flight += 1
        future: Future = self._pool_executor().submit(self._decode_guarded, path)
        try:
            return future.result(timeout=QUEUE_WAIT_SECONDS)
        except FutureTimeout:
            # The job may still be running; it is left to finish and delete its own file rather than abandoned.
            future.cancel()
            raise VoiceBusy() from None
        finally:
            with self._state_lock:
                self._pending -= 1
                self._in_flight -= 1

    def _pool_executor(self) -> ThreadPoolExecutor:
        with self._pool_lock:
            if self._pool is None:
                self._pool = ThreadPoolExecutor(
                    max_workers=max(1, self.settings.max_concurrent_transcriptions), thread_name_prefix="voice"
                )
            return self._pool

    def _decode_guarded(self, path: str) -> Transcript:
        try:
            transcript = self._transcribe(path)
        except VoiceError:
            raise
        except Exception as exc:  # a model crash must not surface to the app as a 500 with a stack trace
            log.warning("voice.transcribe.failed error=%s", type(exc).__name__)
            raise ModelNotAvailable(type(exc).__name__) from exc
        if transcript.duration > self.settings.max_audio_seconds:
            raise AudioTooLong(self.settings.max_audio_seconds)
        if not transcript.text.strip():
            raise AudioUnusable()
        return transcript

    def _transcribe(self, path: str) -> Transcript:
        if self._transcriber is not None:
            # Always a plain string: the injected fake and the real model get the same contract.
            return self._transcriber(str(path))
        model = self._get_model()
        started = time.monotonic()
        segments, info = model.transcribe(
            path,
            language=None,
            task="transcribe",
            beam_size=1,
            vad_filter=True,
            initial_prompt=INITIAL_PROMPT,
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
        return Transcript(
            text=text,
            language=getattr(info, "language", "unknown") or "unknown",
            detected=bool(getattr(info, "language_probability", 1.0) < 0.6),
            seconds=round(time.monotonic() - started, 3),
            duration=float(getattr(info, "duration", 0.0) or 0.0),
            model=self.settings.whisper_model,
        )

    def _get_model(self):
        """Loaded once, lazily, under a lock.

        Lazy because the service should answer text questions the moment it starts: downloading and warming a
        whisper model at boot would hold up /health for minutes on a first run, and the brief requires the text
        path to work on its own.
        """
        with self._model_lock:
            if self._model is None:
                self._model = self._load_model(self.settings)
            return self._model

    @property
    def stats(self) -> dict:
        return {
            "in_flight": self._in_flight,
            "concurrency": self.settings.max_concurrent_transcriptions,
            "queue_limit": self.settings.transcription_queue_limit,
            "model": self.settings.whisper_model,
            "model_loaded": self._model is not None,
        }


def _load_whisper_model(settings: Settings):
    """The only import of faster_whisper in the service, kept inside the function.

    A server that only answers text must start without whisper installed at all; importing this at module
    level would make /ask depend on a 500 MB download.
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:  # pragma: no cover - depends on the host image
        raise ModelNotAvailable("faster-whisper not installed") from exc
    return WhisperModel(
        _model_source(settings),
        device="cpu",
        compute_type=settings.whisper_compute_type,
        cpu_threads=max(1, os.cpu_count() or 1),
    )


def _model_source(settings: Settings) -> str:
    """A local directory if setup.sh put the weights there, otherwise the hub name.

    Checked at load time rather than at boot, because /ask must work before any download has finished, and a
    path that no longer exists must fall back to the name rather than crash the process.
    """
    if settings.whisper_model_dir:
        candidate = Path(settings.whisper_model_dir) / f"faster-whisper-{settings.whisper_model}"
        if (candidate / "model.bin").is_file():
            return str(candidate)
    return settings.whisper_model


def _destroy(path: Path) -> None:
    """Remove the recording. Errors are swallowed for one reason: the file is already gone or never readable,
    and a cleanup failure must not turn a successful transcription into a 500.
    """
    try:
        if path.exists():
            path.unlink()
    except OSError:
        log.warning("voice.cleanup.failed name=%s", path.name)
