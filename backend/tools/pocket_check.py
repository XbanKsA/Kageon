"""Tries Kyutai's Pocket TTS on this PC: how fast it is, and how its voices sound.

  python tools/pocket_check.py                 # speed test + plays every English voice once
  python tools/pocket_check.py --quiet         # speed test only
  python tools/pocket_check.py my_voice.wav    # ...and also clones the voice in that file (5-10 s of clean speech)

The first run downloads the model and the voices into your Hugging Face cache (a few hundred MB).
Cloning your own .wav needs the cloning model: accept its terms at https://huggingface.co/kyutai/pocket-tts
and log in once with `hf auth login`. The built-in voices work without that.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

SENTENCES = ["Discord is open and the volume is up.",
             "William Shakespeare wrote Hamlet.",
             "Sorry, something went wrong on my side. The details are in my log."]
SAMPLE = "Hey, I'm Kageon. Discord is open and the volume is up."
# Pocket TTS's built-in English voices: men first, then women
VOICES = ["jean", "michael", "george", "paul", "charles", "marius", "javert", "stuart_bell", "peter_yearsley",
          "bill_boerst", "alba", "anna", "vera", "mary", "jane", "eve", "caro_davy", "cosette", "fantine",
          "eponine", "azelma"]


def play(model, audio) -> None:
    import sounddevice as sd
    sd.play(audio.squeeze().numpy(), model.sample_rate)
    sd.wait()


def main() -> None:
    import torch
    from pocket_tts import TTSModel

    t0 = time.perf_counter()
    model = TTSModel.load_model()
    print(f"\n=== Pocket TTS   loaded in {time.perf_counter() - t0:.1f}s   "
          f"(torch {torch.__version__}, {torch.get_num_threads()} CPU threads)")
    voice = model.get_state_for_audio_prompt("jean")
    model.generate_audio(voice, "Warming up.")                       # the first call is always slower
    for text in SENTENCES:
        t0 = time.perf_counter()
        audio = model.generate_audio(voice, text)
        took = time.perf_counter() - t0
        t0 = time.perf_counter()
        stream = model.generate_audio_stream(voice, text)
        next(stream)                                                  # the first piece of sound
        first = time.perf_counter() - t0
        for _ in stream:                                              # let it finish
            pass
        print(f"   {took:.2f}s to make {audio.shape[-1] / model.sample_rate:.1f}s of speech | "
              f"streaming: first sound after {first:.2f}s   {text!r}")
    if "--quiet" in sys.argv:
        return

    clone = next((a for a in sys.argv[1:] if not a.startswith("--")), None)
    print("\nVoices (each one says the same sentence):")
    for name in VOICES + ([clone] if clone else []):
        print(f"   {name}")
        try:
            state = model.get_state_for_audio_prompt(Path(name) if name == clone else name)
        except Exception as exc:
            print(f"      could not load this voice: {exc}")
            continue
        play(model, model.generate_audio(state, SAMPLE))
        time.sleep(0.4)


if __name__ == "__main__":
    main()
    