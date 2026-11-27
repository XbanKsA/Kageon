import json
import socket

import pytest

from executor import AppEntry, AppIndex, Executor
from llm import LLMError


class FakeLLM:
    """Stands in for Ollama. `rules` maps a substring of the user text -> intent dict.
    Also simulates installed / loaded models and their VRAM use for mode-switching tests."""

    SIZES = {"qwen3.5:9b": 8.5, "qwen3.5:4b": 4.5, "qwen2.5-coder:3b": 2.5}   # GB of VRAM when loaded

    def __init__(self, rules=None, fail: str | None = None,
                 installed=("qwen3.5:9b", "qwen3.5:4b", "qwen2.5-coder:3b"), reachable: bool = True):
        import asyncio
        self.rules = rules or {}
        self.fail = fail
        self.calls = []
        self.thinks = []
        self.model = "qwen3.5:9b"
        self.installed = list(installed)
        self.reachable = reachable
        self.loaded: dict[str, float] = {}
        self.events: list[str] = []
        self.lock = asyncio.Lock()

    async def health(self):
        return {"reachable": self.reachable, "model_installed": self.model in self.installed, "model": self.model,
                "models": list(self.installed), "error": None}

    async def installed_models(self):
        if not self.reachable:
            raise ConnectionError("down")
        return list(self.installed)

    async def is_installed(self, model):
        return self.reachable and model in self.installed

    async def loaded_models(self):
        return [{"name": m, "size_vram": int(gb * 1024 ** 3)} for m, gb in self.loaded.items()]

    async def unload(self, model):
        self.events.append(f"unload {model}")
        self.loaded.pop(model, None)
        return True

    async def warm(self, model):
        if model not in self.installed:
            raise LLMError(f"Model '{model}' is not installed. Run: ollama pull {model}")
        self.events.append(f"load {model}")
        self.loaded[model] = self.SIZES.get(model, 3.0)

    async def capabilities(self, model):
        return ["completion", "vision", "thinking"] if model.startswith("qwen3") else ["completion"]

    async def chat_tools(self, messages, tools, temperature=0.2, think=None):
        """Plays the agent. First round: the matching rule becomes a tool call (an intent dict) or a plain
        answer (a string). After a tool result comes back: answers with that result's text."""
        self.calls.append(messages)
        self.thinks.append(think)
        if self.fail:
            raise LLMError(self.fail)
        if messages[-1]["role"] == "tool":
            result = messages[-1]["content"].split("\n")[0]
            return {"role": "assistant", "content": result.split(": ", 1)[-1]}
        text = messages[-1]["content"].lower()
        for key, value in self.rules.items():
            if key in text:
                if isinstance(value, str):
                    return {"role": "assistant", "content": value}
                call = intent_to_call(value)
                if call is None:                      # "chat" / "unknown": a plain answer
                    return {"role": "assistant", "content": value.get("reply", "")}
                name, args = call
                return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}
        return {"role": "assistant", "content": "Hello!"}

    async def chat(self, messages, schema=None, temperature=0.2, think=None):
        self.calls.append(messages)
        self.thinks.append(think)
        if self.fail:
            raise LLMError(self.fail)
        text = messages[-1]["content"].lower()
        for key, value in self.rules.items():
            if key in text:
                return value if isinstance(value, str) else json.dumps(value)
        return json.dumps({"intent": "chat", "target": "", "reply": "Hello!", "confidence": 0.9})

def intent_to_call(p: dict):
    """An old-style test rule (intent dict) -> the (tool name, arguments) the model would send. None = no tool."""
    from agent_tools import MEMORY, MOVE, POWER, ROUTINE, SIMPLE
    i, g = p["intent"], lambda k: p.get(k, "")
    for name, (intent, fields) in SIMPLE.items():
        if intent == i:
            return name, {arg: g(f) for arg, f in fields.items()}
    if i in ("confirm", "deny"):
        return "answer_question", {"approve": i == "confirm", "choice": g("target")}
    if i in ("open_app", "open_url"):
        return "open", {"targets": [t.strip() for t in g("target").split(",") if t.strip()], "browser": g("browser")}
    back = lambda table: next(k for k, v in table.items() if v == i)
    if i in POWER.values():
        return "power", {"action": back(POWER)}
    if i in MOVE.values():
        return "move_or_copy", {"op": back(MOVE), "what": g("target"), "source": g("site"), "dest": g("dest")}
    if i in MEMORY.values():
        return "memory", {"action": back(MEMORY), "text": g("target")}
    if i in ROUTINE.values():
        return "routine", {"action": back(ROUTINE), "trigger": g("target"), "steps": p.get("steps", [])}
    return None

FAKE_APPS = [
    AppEntry("Google Chrome", "startapp", "Chrome"),
    AppEntry("Spotify", "startapp", "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"),
    AppEntry("Visual Studio Code", "startapp", "Microsoft.VisualStudioCode"),
    AppEntry("Visual Studio 2022", "startapp", "VisualStudio.2022"),
    AppEntry("Uninstall Spotify", "shortcut", r"C:\x\Uninstall Spotify.lnk"),
    AppEntry("Steam", "shortcut", r"C:\x\Steam.lnk"),
    AppEntry("Notepad", "builtin", "notepad.exe"),
    AppEntry("Notepad++", "shortcut", r"C:\x\Notepad++.lnk"),
    AppEntry("Discord", "shortcut", r"C:\x\Discord.lnk"),
]


@pytest.fixture
def fake_index():
    idx = AppIndex()
    idx.entries = list(FAKE_APPS)
    idx.last_refresh = 1e12  # never stale
    idx.refresh = lambda: len(idx.entries)   # never rescan the real Start menu during tests
    return idx

@pytest.fixture
def dry_executor(fake_index):
    return Executor(dry_run=True, app_index=fake_index)


@pytest.fixture
def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port
