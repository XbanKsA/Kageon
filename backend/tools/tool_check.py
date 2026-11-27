"""Checks how well the Kageon models use tools (native tool calling through Ollama).

  python tools/tool_check.py                 # tests qwen3.5:4b and qwen3.5:9b
  python tools/tool_check.py qwen3.5:9b      # tests only the models you name

Nothing on the PC is touched: the tools are fake and return made-up results.
"""
from __future__ import annotations

import json
import sys
import time

import httpx

OLLAMA = "http://127.0.0.1:11434"
MODELS = sys.argv[1:] or ["qwen3.5:4b", "qwen3.5:9b"]
MAX_ROUNDS = 5


def tool(name: str, description: str, **params: dict) -> dict:
    """Builds one tool in the format Ollama expects. Every parameter is required."""
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": params, "required": list(params)}}}


TOOLS = [
    tool("open", "Open apps, games, websites or folders on the PC.",
         targets={"type": "array", "items": {"type": "string"}, "description": "names as the user said them"}),
    tool("media_control", "Control music and volume.",
         action={"type": "string", "enum": ["play_pause", "next", "previous", "mute", "volume_up", "volume_down"]}),
    tool("list_folder", "List what is inside a folder.",
         folder={"type": "string", "description": "e.g. downloads, desktop, documents"}),
    tool("move_files", "Move files into another folder.",
         what={"type": "string", "description": "a file name or a kind, e.g. pdfs, screenshots"},
         source={"type": "string", "description": "folder to take them from"},
         dest={"type": "string", "description": "destination folder"}),
    tool("power", "Lock, sleep, shut down or restart the PC.",
         action={"type": "string", "enum": ["lock", "sleep", "shutdown", "restart"]}),
]

# What the fake tools answer
FAKE_RESULTS = {
    "open": "Opened.",
    "media_control": "Done.",
    "list_folder": "downloads has 5 items: cv.pdf, report.pdf, setup.exe, cat.png, notes.txt",
    "move_files": "Moved 2 items (cv.pdf, report.pdf) to documents.",
    "power": "Needs confirmation: asked the user 'Are you sure you want me to shut down the PC?'",
}

# (what the user says, tools that must be called in this order; [] = answer without tools)
CASES = [
    ("open spotify", ["open"]),
    ("who wrote hamlet?", []),
    ("open discord and turn the volume up", ["open", "media_control"]),
    ("what's in my downloads? move the pdfs to documents", ["list_folder", "move_files"]),
    ("shut down the computer", ["power"]),
]

SYSTEM = ("You are Kageon, an assistant that controls the user's Windows PC. Use the tools to act. "
          "When a task needs several steps, call the tools one after another and use their results. "
          "When you are done, answer in 1-2 short plain sentences (they are spoken aloud).")


def chat(model: str, messages: list[dict]) -> dict:
    r = httpx.post(f"{OLLAMA}/api/chat", timeout=180, json={
        "model": model, "messages": messages, "tools": TOOLS, "stream": False, "think": False,
        "options": {"temperature": 0.2}})
    r.raise_for_status()
    return r.json()["message"]


def run_case(model: str, text: str, expected: list[str]) -> bool:
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]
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
            messages.append({"role": "tool", "tool_name": name, "content": FAKE_RESULTS.get(name, "Unknown tool.")})
    seconds = time.perf_counter() - t0
    ok = called == expected
    print(f"   {'PASS' if ok else 'FAIL'}  {seconds:.1f}s  says: {(reply.get('content') or '').strip()[:120]!r}")
    if not ok:
        print(f"         expected {expected}, got {called}")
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
        print(f"\n=== {model}   capabilities: {', '.join(caps)}")
        if "tools" not in caps:
            print("   This model has no tool support in Ollama. Skipping.")
            continue
        chat(model, [{"role": "user", "content": "hi"}])   # load it first so the timings are fair
        passed = 0
        for text, expected in CASES:
            print(f"\n   You: {text}")
            passed += run_case(model, text, expected)
        print(f"\n   {model}: {passed}/{len(CASES)} passed")


if __name__ == "__main__":
    main()