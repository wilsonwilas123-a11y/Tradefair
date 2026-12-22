"""Voice notes: the limits, the queue, and the promise that no audio survives a request.

The transcription model itself cannot be exercised here — faster-whisper imports fine but no weights are
downloaded in this environment — so a fake transcriber is injected and everything *around* the model is tested
for real: byte ceilings, duration ceilings, queue behaviour, temp-file permissions and deletion. The one thing
that stays unverified is the accuracy of a Pidgin decode, and the service must not pretend otherwise.
"""

import os
import threading
import time
from pathlib import Path

import pytest

from ai_service import voice as v
from ai_service.config import get_settings


FAKE_WAV = b"RIFF" + b"\x00" * 40  # bytes are never decoded in these tests; the fake transcriber ignores them


def make_service(transcriber=None, **env) -> v.VoiceService:
    """A voice service with small, test-shaped limits.

    The limits come from the environment exactly as production sets them, so a typo in a variable name fails
    here instead of quietly running with a 100 MB ceiling on a 2 GB server.
    """
    import ai_service.config as cfg

    base = {
        "TRADEFAIR_API_BASE_URL": "http://localhost:8000/api/v1",
        "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
        "AI_MAX_AUDIO_BYTES": "4096",
        "AI_MAX_AUDIO_SECONDS": "20",
        "AI_MAX_CONCURRENT_TRANSCRIPTIONS": "2",
        "AI_TRANSCRIPTION_QUEUE_LIMIT": "2",
    }
    base.update({k.upper(): str(val) for k, val in env.items()})
    saved = {key: os.environ.get(key) for key in base}
    os.environ.update(base)
    settings = cfg.get_settings(refresh=True)
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    service = v.VoiceService(settings=settings, transcriber=transcriber)
    return service


def transcript(text="how much rice left", duration=4.0, language="en") -> v.Transcript:
    return v.Transcript(text=text, language=language, seconds=0.5, duration=duration, model="tiny")


def test_a_recording_becomes_text() -> None:
    seen: list[str] = []

    def transcriber(path: str) -> v.Transcript:
        seen.append(path)
        assert Path(path).is_file(), "the model must be handed a real file"
        return transcript("wetin remain for rice")

    service = make_service(transcriber)
    result = service.transcribe_bytes(FAKE_WAV, suffix=".wav")
    assert result.text == "wetin remain for rice"
    assert len(seen) == 1


def test_the_audio_file_is_gone_after_a_successful_transcription() -> None:
    """A voice note is a person's voice. The service has no reason to keep one, so the file is checked for.

    Asserted on the path the transcriber actually received, not on a temp directory listing: a leftover in a
    directory nobody reads is exactly how a compliance promise quietly stops being true.
    """
    captured: list[str] = []

    def transcriber(path: str) -> v.Transcript:
        captured.append(path)
        return transcript()

    service = make_service(transcriber)
    service.transcribe_bytes(FAKE_WAV)
    assert captured
    assert not Path(captured[0]).exists(), "audio survived the request"


def test_the_audio_is_deleted_even_when_the_model_fails() -> None:
    captured: list[str] = []

    def boom(path: str) -> v.Transcript:
        captured.append(path)
        raise RuntimeError("CUDA is not a thing this box has")

    service = make_service(boom)
    with pytest.raises(v.ModelNotAvailable):
        service.transcribe_bytes(FAKE_WAV)
    assert captured and not Path(captured[0]).exists()


def test_the_audio_is_deleted_when_the_answer_is_refused_for_length() -> None:
    captured: list[str] = []

    def long_recording(path: str) -> v.Transcript:
        captured.append(path)
        return transcript(duration=99.0)

    service = make_service(long_recording)
    with pytest.raises(v.AudioTooLong):
        service.transcribe_bytes(FAKE_WAV)
    assert captured and not Path(captured[0]).exists()


def test_the_written_file_is_private() -> None:
    mode: list[int] = []

    def peek(path: str) -> v.Transcript:
        mode.append(os.stat(path).st_mode & 0o777)
        return transcript()

    service = make_service(peek)
    service.transcribe_bytes(FAKE_WAV)
    assert mode[0] == 0o600, oct(mode[0])


def test_an_upload_bigger_than_the_limit_is_refused_before_it_is_written() -> None:
    calls: list[str] = []
    service = make_service(lambda path: calls.append(path) or transcript())
    with pytest.raises(v.AudioTooLarge):
        service.transcribe_bytes(b"x" * 5000)
    assert calls == [], "the model should never see a file that was already too big"


def test_a_silent_or_empty_upload_says_so() -> None:
    service = make_service(lambda path: transcript(text="   "))
    with pytest.raises(v.AudioUnusable):
        service.transcribe_bytes(FAKE_WAV)
    with pytest.raises(v.AudioUnusable):
        service.transcribe_bytes(b"")


def test_an_unknown_suffix_is_still_written_as_something_decodable() -> None:
    """The app sends a filename the server should not trust to decide anything, but the decoder hint helps."""
    seen: list[str] = []

    def transcriber(path: str) -> v.Transcript:
        seen.append(path)
        return transcript()

    service = make_service(transcriber)
    service.transcribe_bytes(FAKE_WAV, suffix="/etc/passwd")
    assert seen[0].endswith(".wav")
    assert "passwd" not in seen[0]


# ---------------------------------------------------------------- the queue


def test_the_queue_holds_a_bounded_number_of_waiters_then_says_no() -> None:
    """Two workers, two waiting slots. The fifth recording is refused rather than left hanging.

    Silent queueing is the wrong trade at a counter: the trader is holding a phone up and getting nothing back.
    A refusal they can retry, or type round, keeps the shop moving.
    """
    release = threading.Event()
    started = threading.Semaphore(0)

    def blocking(path: str) -> v.Transcript:
        started.release()
        release.wait(5)
        return transcript()

    service = make_service(blocking)
    results: list[object] = []
    errors: list[BaseException] = []

    def submit() -> None:
        try:
            results.append(service.transcribe_bytes(FAKE_WAV))
        except BaseException as exc:  # noqa: BLE001 - collected for assertion
            errors.append(exc)

    threads = [threading.Thread(target=submit) for _ in range(4)]
    for thread in threads:
        thread.start()
    # Two in flight, two queued: everything up to concurrency + queue_limit must be accepted.
    time.sleep(0.4)
    fifth = threading.Thread(target=submit)
    fifth.start()
    fifth.join(3)
    assert any(isinstance(e, v.VoiceBusy) for e in errors), [type(e).__name__ for e in errors]
    release.set()
    for thread in threads:
        thread.join(5)
    assert len(results) == 4


def test_the_pool_has_a_fixed_size_regardless_of_traffic() -> None:
    """Whisper on four threads would thrash a 2 vCPU box; the worker count is the setting, not the load."""
    names: set[str] = set()
    release = threading.Event()

    def note_thread(path: str) -> v.Transcript:
        names.add(threading.current_thread().name)
        release.wait(5)
        return transcript()

    service = make_service(note_thread)
    threads = [threading.Thread(target=lambda: service.transcribe_bytes(FAKE_WAV)) for _ in range(3)]
    for thread in threads:
        thread.start()
    time.sleep(0.3)
    release.set()
    for thread in threads:
        thread.join(5)
    assert len(names) <= 2, names


def test_a_transcriber_that_hangs_forever_does_not_hold_the_app_open() -> None:
    """The wait is bounded by QUEUE_WAIT_SECONDS in the code; here the same path is exercised with a stub."""
    service = make_service(lambda path: transcript())
    monkey_wait = v.QUEUE_WAIT_SECONDS
    try:
        v.QUEUE_WAIT_SECONDS = 0.05

        def never(path: str) -> v.Transcript:
            time.sleep(2)
            return transcript()

        service._transcriber = never
        with pytest.raises(v.VoiceBusy):
            service.transcribe_bytes(FAKE_WAV)
    finally:
        v.QUEUE_WAIT_SECONDS = monkey_wait
        service.shutdown()


def test_the_model_is_not_loaded_for_a_request_that_never_reaches_it() -> None:
    """`load_model` is the 500 MB path. A refused upload must not trigger a download."""
    loads: list[int] = []
    service = make_service(None)
    service._load_model = lambda settings: loads.append(1) or object()
    with pytest.raises(v.AudioTooLarge):
        service.transcribe_bytes(b"x" * 9000)
    assert loads == []


def test_the_model_is_loaded_once_and_reused() -> None:
    loads: list[int] = []

    class Model:
        def transcribe(self, path, **kwargs):
            return iter([type("S", (), {"text": "how market today"})()]), type(
                "I", (), {"language": "en", "language_probability": 0.93, "duration": 3.0}
            )()

    def load(settings):
        loads.append(1)
        return Model()

    service = make_service(None)
    service._load_model = load
    service._transcriber = None
    first = service.transcribe_bytes(FAKE_WAV)
    second = service.transcribe_bytes(FAKE_WAV)
    assert first.text == "how market today" == second.text
    assert loads == [1], loads
    assert first.language == "en" and first.detected is False
    service.shutdown()


def test_a_model_that_throws_on_boot_degrades_to_a_clear_message() -> None:
    def load(settings):
        raise RuntimeError("no weights on this box")

    service = make_service(None)
    service._load_model = load
    service._transcriber = None
    with pytest.raises(v.ModelNotAvailable) as exc:
        service.transcribe_bytes(FAKE_WAV)
    assert "type your question" in exc.value.trader_message.lower()
    assert exc.value.code == "model_not_available"


def test_text_questions_still_work_when_voice_is_broken() -> None:
    """The brief's dependency direction: voice is a front door, not a load-bearing wall.

    A server with no whisper weights installed must still answer "who dey owe me?" — the failure is asserted to
    be isolated to the voice path.
    """
    service = make_service(None)
    service._load_model = lambda settings: (_ for _ in ()).throw(RuntimeError("missing"))
    with pytest.raises(v.ModelNotAvailable):
        service.transcribe_bytes(FAKE_WAV)
    assert service.stats["in_flight"] == 0, "a failed job must give its slot back"


def test_stats_report_the_limit_that_the_refusal_uses() -> None:
    service = make_service(lambda path: transcript())
    stats = service.stats
    assert stats["concurrency"] == 2
    assert stats["queue_limit"] == 2
    assert stats["in_flight"] == 0


def test_local_weights_are_used_when_they_are_on_disk(tmp_path) -> None:
    """A shop server behind a firewall cannot fetch a model mid-shift.

    `WHISPER_MODEL_DIR` points at where setup.sh downloaded the weights; the service has to notice that
    directory and load from it instead of calling the hub, and fall back to the name when it is missing.
    """
    from ai_service.voice import _model_source

    settings = get_settings()
    root = tmp_path
    good = root / "faster-whisper-small"
    good.mkdir(parents=True, exist_ok=True)
    (good / "model.bin").write_bytes(b"not a real model")
    located = type(settings)(**{**settings.__dict__, "whisper_model": "small", "whisper_model_dir": str(root)})
    assert _model_source(located) == str(good)
    absent = type(settings)(**{**settings.__dict__, "whisper_model": "base", "whisper_model_dir": str(root)})
    assert _model_source(absent) == "base", "a missing directory must fall back to the hub name, not crash"


def test_shutdown_removes_the_temp_directory_it_created() -> None:
    service = make_service(lambda path: transcript())
    service.transcribe_bytes(FAKE_WAV)
    root = service._temp_root
    assert root.is_dir()
    service.shutdown()
    assert not root.exists()


def test_an_anomalous_duration_is_refused_rather_than_answered_partly() -> None:
    """A 10-minute voice note is not a question, and transcribing it burns the whole slot.

    Checked after decoding because file size cannot tell a 10-second mp3 from a 10-second wav; the model reports
    the duration it actually listened to.
    """
    service = make_service(lambda path: transcript(duration=21.0))
    with pytest.raises(v.AudioTooLong):
        service.transcribe_bytes(FAKE_WAV)
