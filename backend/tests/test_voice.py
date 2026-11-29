import asyncio
import io
import sys
import types
import wave
from pathlib import Path

import numpy as np

from config import Settings
from voice import STT, TTS, VoiceEngine, cuda_usable


class Chunk:
    """Looks like the torch tensors Pocket TTS yields (.squeeze().numpy())."""
    def __init__(self, n):
        self.a = np.full(n, 0.1, dtype=np.float32)

    def squeeze(self):
        return self

    def numpy(self):
        return self.a


class FakePocket:
    sample_rate = 24_000

    def __init__(self):
        self.calls = []

    def generate_audio_stream(self, state, text):
        self.calls.append(text)
        for _ in range(3):
            yield Chunk(2400)                       # 3 pieces of 0.1 s


def fake_tts(voice="george"):
    t = TTS(voice)
    t._model, t._state = FakePocket(), {}          # skip load(): no download, no PyTorch
    return t

def test_cuda_check_never_raises():
    ok, why = cuda_usable()
    assert isinstance(ok, bool) and isinstance(why, str)


def test_stt_falls_back_to_cpu_when_gpu_inference_fails(monkeypatch):
    stt = STT("tiny", device="cuda")
    loaded = []

    def fake_load(device):
        loaded.append(device)
        stt.device = device
        stt.model = object()

    calls = {"n": 0}

    def fake_run(audio, language=None):
        calls["n"] += 1
        if stt.device == "cuda":
            raise RuntimeError("cudnn_ops64_9.dll missing")
        return "open notepad", "en"

    monkeypatch.setattr(stt, "_load", fake_load)
    monkeypatch.setattr(stt, "_run", fake_run)
    assert stt.transcribe(b"fake-audio") == ("open notepad", "en")
    assert loaded == ["cuda", "cpu"] and calls["n"] == 2


def test_auto_device_uses_cpu_without_cuda(monkeypatch):
    import voice
    monkeypatch.setattr(voice, "cuda_usable", lambda: (False, "no CUDA device"))
    stt = STT("tiny", device="auto")
    seen = []
    monkeypatch.setattr(stt, "_load", lambda d: (seen.append(d), setattr(stt, "model", object())))
    stt.load()
    assert seen == ["cpu"]


def test_voice_disabled_does_not_start():
    s = Settings()
    s.voice_enabled = False
    eng = VoiceEngine(s, asyncio.new_event_loop(), on_command=None)
    eng.start()
    assert "disabled" in eng.status["wake_word"] and eng._thread is None

def test_end_of_speech_detection_with_vad():
    """Feed the recorder: silence, 'speech', silence -> it must stop shortly after speech ends."""
    import numpy as np
    s = Settings()
    s.end_silence_ms = 700
    eng = VoiceEngine(s, asyncio.new_event_loop(), on_command=None)

    pattern = [0] * 3 + [1] * 10 + [0] * 30          # 80 ms chunks
    class FakeStream:
        i = 0
        def read(self, n):
            v = pattern[min(self.i, len(pattern) - 1)]
            self.i += 1
            return (np.full((n, 1), 8000 if v else 0, dtype=np.int16), False)
    eng._vad = None                                    # volume-based fallback path
    st = FakeStream()
    audio = eng._record_command(st, noise_floor=100)
    assert audio is not None
    assert st.i <= 3 + 10 + 9 + 1                      # stopped ~0.7 s after speech ended, not after 12 s
    class Quiet(FakeStream):
        def read(self, n):
            return (np.zeros((n, 1), dtype=np.int16), False)
    assert eng._record_command(Quiet(), noise_floor=100, max_wait=0.05) is None


def test_whisper_vram_measurement_sanity(monkeypatch):
    """Startup race: the LLM loads while Whisper loads -> the measured difference is way too big."""
    import sys, types
    GB = 1024 ** 3
    readings = iter([(10 * GB, 12 * GB), (5 * GB, 12 * GB)])      # 5 GB "used by Whisper" = impossible
    stt = STT("small", device="cuda", vram_reader=lambda: next(readings))
    fake = types.ModuleType("faster_whisper")
    fake.WhisperModel = lambda *a, **k: object()
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    stt._load("cuda")
    assert stt.vram_bytes == int(0.8 * GB)                        # typical size used instead
    readings2 = iter([(10 * GB, 12 * GB), (int(9.4 * GB), 12 * GB)])  # 0.6 GB = plausible -> measured
    stt2 = STT("small", device="cuda", vram_reader=lambda: next(readings2))
    stt2._load("cuda")
    assert abs(stt2.vram_bytes - 0.6 * GB) < 0.01 * GB


def test_speech_language_setting():
    s = Settings()
    s.stt_language, s.english_only = "", True
    assert s.speech_language == "en"
    s.english_only = False
    assert s.speech_language == ""            # auto-detect
    s.stt_language = "ar"
    assert s.speech_language == "ar"          # explicit setting wins
    eng = VoiceEngine(Settings(), asyncio.new_event_loop(), on_command=None)
    assert eng.stt.language == "en"            # default: English only


def test_wake_model_falls_back_until_kageon_is_trained(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, "CUSTOM_WAKE_MODEL", tmp_path / "hey_kageon.onnx")
    for setting in ("auto", "", "hey_jarvis"):          # old .env files still say hey_jarvis
        model, phrase, custom = config.resolve_wake_model(setting)
        assert (model, custom) == (config.FALLBACK_WAKE_MODEL, False)
    (tmp_path / "hey_kageon.onnx").write_bytes(b"x")
    model, phrase, custom = config.resolve_wake_model("auto")
    assert model.endswith("hey_kageon.onnx") and phrase == "Hey Kageon" and custom


def test_wake_model_explicit_values(tmp_path):
    import config
    f = tmp_path / "hey_shadow.onnx"
    model, phrase, custom = config.resolve_wake_model(str(f))
    assert model == str(f) and phrase == "Hey Shadow" and custom
    assert config.resolve_wake_model("alexa") == ("alexa", "Alexa", False)



def test_tts_streams_pieces_and_caches_short_replies():
    t = fake_tts()
    assert [len(p) for p in t.stream("Opening Chrome.")] == [2400, 2400, 2400]
    again = list(t.stream("Opening Chrome."))
    assert len(again) == 1 and len(again[0]) == 7200         # from the cache, in one piece
    assert t._model.calls == ["Opening Chrome."]             # made only once


def test_long_replies_are_not_cached():
    t = fake_tts()
    long = "Your PC is running fine. The GPU is at sixty eight degrees, which is normal under load."
    list(t.stream(long))
    list(t.stream(long))
    assert t._model.calls == [long, long]


def test_wav_is_a_real_wav_file():
    with wave.open(io.BytesIO(fake_tts().wav("Hi."))) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 24_000, 7200)


def test_voice_can_be_a_name_or_a_file_to_clone():
    assert TTS._voice_source("george") == "george"
    assert TTS._voice_source("C:/voices/me.wav") == Path("C:/voices/me.wav")


def test_unknown_voice_falls_back_to_george(monkeypatch):
    class Model(FakePocket):
        @classmethod
        def load_model(cls):
            return cls()

        def get_state_for_audio_prompt(self, voice):
            if voice != "george":
                raise ValueError("no such voice")
            return {}
    monkeypatch.setitem(sys.modules, "pocket_tts", types.SimpleNamespace(TTSModel=Model))
    t = TTS("en-GB-RyanNeural")                    # an old edge-tts voice name left in .env
    t.load()
    assert t.voice == "george"


def test_speak_plays_each_piece_as_it_comes(monkeypatch):
    written = []

    class Out:
        def __init__(self, **kw):
            assert kw["samplerate"] == 24_000 and kw["channels"] == 1

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def write(self, data):
            written.append(data.shape)
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=Out))
    eng = VoiceEngine(Settings(), asyncio.new_event_loop(), on_command=None)
    eng.tts = fake_tts()
    first = eng.speak("Opening Chrome.")
    assert written == [(2400, 1)] * 3 and 0 <= first < 1
