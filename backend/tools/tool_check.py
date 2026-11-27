"""Checks how well the Kageon models use Kageon's real tools (agent_tools.py) and system prompt.

  python tools/tool_check.py                 # tests qwen3.5:4b and qwen3.5:9b
  python tools/tool_check.py qwen3.5:9b      # tests only the models you name

Nothing on the PC is touched: the tools are NOT run, they return made-up results.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # backend/

from agent_tools import TOOLS  # noqa: E402
from assistant import MAX_ROUNDS, SYSTEM_PROMPT  # noqa: E402

OLLAMA = "http://127.0.0.1:11434"
MODELS = sys.argv[1:] or ["qwen3.5:4b", "qwen3.5:9b"]

# What the fake tools answer (written like Kageon's real tool results)
FAKE_RESULTS = {
    "open": "Done: Opening it.",
    "media_control": "Done: Volume up.",
    "list_folder": "Done: Downloads has 5 items: cv.pdf, report.pdf, setup.exe, cat.png and notes.txt.\n"
                   "Folders: none\nFiles: cv.pdf, report.pdf, setup.exe, cat.png, notes.txt",
    "move_or_copy": "Done: Moved 2 items to Documents.",
    "power": "needs_confirmation: Are you sure you want me to shut down the PC?",
    "system_stats": "Done: CPU 12%, GPU 41% at 68 degrees, RAM 14.2 of 32 GB.",
    "web_search": "Done: Searching YouTube for lofi beats.",
    "play_media": "Done: Playing it on YouTube.",
    "find_file": "Failed: I couldn't find anything called tax form in Desktop, Documents, Downloads and Pictures.",
    "create_folder": "Done: Created the folder Projects in Desktop.",
    "type_text": "Done: Typed it in Notepad.",
    "memory": "Done: Got it, I'll remember that.",
}

# (what the user says, accepted tool orders; [] = answer without tools)
CASES = [
    ("who wrote hamlet?", [[]]),
    ("fire up discord and turn the volume up a bit", [["open", "media_control"]]),
    ("what's in my downloads? move the pdfs to documents", [["list_folder", "move_or_copy"]]),
    ("is my pc running hot right now?", [["system_stats"]]),
    ("find me some lofi beats on youtube", [["web_search"], ["play_media"]]),
    ("make a folder called Projects on my desktop and open it", [["create_folder", "open"]]),
    ("where's my tax form?", [["find_file"]]),
    ("write Hello Sara, see you at 5! in notepad", [["type_text"], ["open", "type_text"]]),
    ("my games are on the D drive, keep that in mind", [["memory"]]),
    ("turn the computer off", [["power"]]),
]


def chat(model: str, messages: list[dict]) -> dict:
    r = httpx.post(f"{OLLAMA}/api/chat", timeout=180, json={
        "model": model, "messages": messages, "tools": TOOLS, "stream": False, "think": False,
        "options": {"temperature": 0.2}})
    r.raise_for_status()
    return r.json()["message"]


def run_case(model: str, text: str, accepted: list[list[str]]) -> bool:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}]
    called: list[str] = []
    t0 = time.perf_counter()
    for _ in range(MAX_ROUNDS):
        reply = chat(model, messages)
        messages.append(reply)
        calls = reply.get("tool_calls") or []
        if not calls:
            break                                   # plain text = the model is done
        for call in calls:
            name, args = call["function"]["name"], call["function"].get("arguments", {})
            print(f"     -> {name}({json.dumps(args, ensure_ascii=False)})")
            called.append(name)
            messages.append({"role": "tool", "tool_name": name, "content": FAKE_RESULTS.get(name, "Done.")})
        if any(FAKE_RESULTS.get(c["function"]["name"], "").startswith("needs_") for c in calls):
            reply = {"content": "(Kageon stops here and asks the user)"}
            break
    seconds = time.perf_counter() - t0
    ok = called in accepted
    print(f"   {'PASS' if ok else 'FAIL'}  {seconds:.1f}s  says: {(reply.get('content') or '').strip()[:140]!r}")
    if not ok:
        print(f"         expected {' or '.join(map(str, accepted))}, got {called}")
    return ok


def main() -> None:
    for model in MODELS:
        try:
            show = httpx.post(f"{OLLAMA}/api/show", json={"model": model}, timeout=30)
        except httpx.ConnectError:
            print("Ollama is not running. Start the Ollama app and try again.")
            return
        if show.status_code == 404:
            print(f"\n{model}: not installed (ollama pull {model})")
            continue
        caps = show.json().get("capabilities") or []
        print(f"\n=== {model}   capabilities: {', '.join(caps)}   ({len(TOOLS)} tools)")
        if "tools" not in caps:
            print("   This model has no tool support in Ollama. Skipping.")
            continue
        chat(model, [{"role": "user", "content": "hi"}])   # load it first so the timings are fair
        passed = 0
        for text, accepted in CASES:
            print(f"\n   You: {text}")
            passed += run_case(model, text, accepted)
        print(f"\n   {model}: {passed}/{len(CASES)} passed")


if __name__ == "__main__":
    main()