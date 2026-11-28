"""The tools Kageon's model can call, and how each call maps onto the existing intents.

The model never runs anything itself: it only asks for a tool by name. `to_intent()` turns that request
into the same intent dict the old JSON classifier produced, so every tool call goes through the
existing, safety-checked code (confirmations, allowed folders, app matching) in assistant.py.
"""
from __future__ import annotations

import json


def text(description: str) -> dict:
    return {"type": "string", "description": description}


def choice(values: list[str], description: str = "") -> dict:
    return {"type": "string", "enum": values, "description": description}


def tool(name: str, description: str, params: dict | None = None, required: list[str] | None = None) -> dict:
    """One tool in the format Ollama expects."""
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": params or {}, "required": required or []}}}


TOOLS = [
    # ---- apps, websites, media
    tool("open", "Open apps, games, websites or the user's folders/files on the PC. Several at once is fine.",
         {"targets": {"type": "array", "items": {"type": "string"},
                      "description": "names exactly as the user said them, e.g. ['steam', 'youtube']"},
          "browser": text("only if the user names a browser, e.g. 'chrome'")}, ["targets"]),
    tool("close_app", "Close a running program. The user is always asked to confirm first.",
         {"name": text("the program's name")}, ["name"]),
    tool("web_search", "Search the web or a site for something.",
         {"query": text("what to search for, without words like 'search for'"),
          "site": choice(["google", "youtube", "youtube music", "spotify", "amazon", "github", "reddit", "maps",
                          "images"], "where to search; youtube for videos, songs, trailers, tutorials"),
          "browser": text("only if the user names a browser")}, ["query"]),
    tool("play_media", "Play a song, music or a video. To open an app ('put spotify on', 'open spotify') use open.",
         {"query": text("the song, artist or video to play, e.g. 'bad romance lady gaga' -- never just an app name"),
          "site": choice(["youtube", "youtube music", "spotify"], "only if the user says where")}, ["query"]),
    tool("media_control", "Control what is playing and the PC volume.",
         {"action": choice(["play_pause", "next", "previous", "stop", "mute", "volume_up", "volume_down"])},
         ["action"]),
    # ---- PC
    tool("system_stats", "Read the PC's current CPU, GPU, RAM and temperatures."),
    tool("power", "Lock, sleep, shut down or restart the PC, or cancel a planned shutdown. "
                  "Everything except lock asks the user to confirm first.",
         {"action": choice(["lock", "sleep", "shutdown", "restart", "cancel_shutdown"])}, ["action"]),
    tool("set_mode", "Switch Kageon's AI mode: gaming = small model, normal = full model, auto = pick by free GPU memory.",
         {"mode": choice(["gaming", "normal", "auto"])}, ["mode"]),
    tool("look_at_screen", "Take a screenshot and answer a question about what is on the user's screen.",
         {"question": text("the user's question about the screen")}, ["question"]),
    tool("type_text", "Type text on the keyboard, optionally into an app.",
         {"text": text("the EXACT text to type, keeping the user's capitals and punctuation"),
          "app": text("the app to type in, only if the user names one, e.g. 'notepad'")}, ["text"]),
    # ---- files and folders (only inside the user's allowed folders)
    tool("list_folder", "List what is inside a folder.",
         {"folder": text("e.g. 'downloads', 'desktop', or a folder's name")}, ["folder"]),
    tool("find_file", "Search the user's folders for a file or folder by name, and offer to open it.",
         {"name": text("the file or folder name, without 'my'")}, ["name"]),
    tool("create_folder", "Create a new folder.",
         {"name": text("the new folder's name"),
          "where": text("the folder to create it in, e.g. 'desktop' (default) or 'documents'")}, ["name"]),
    tool("move_or_copy", "Move or copy files or folders into another folder.",
         {"op": choice(["move", "copy"]),
          "what": text("a file or folder name, or a kind: screenshots, images, pdfs, videos, music, documents, "
                       "zip files, installers"),
          "source": text("the folder to take them from, only if the user says one"),
          "dest": text("the destination folder")}, ["op", "what", "dest"]),
    tool("rename", "Rename a file or folder.",
         {"name": text("its current name"), "new_name": text("the new name")}, ["name", "new_name"]),
    tool("organize_folder", "Tidy a folder by sorting its files into sub-folders by type. Asks to confirm first.",
         {"folder": text("the folder, 'desktop' if the user doesn't say")}, ["folder"]),
    tool("undo_file_change", "Undo the last file change (move, copy, rename, organize)."),
    # ---- memory and routines
    tool("memory", "Save a fact the user tells you (only this tool saves it; saying 'got it' saves nothing), "
                   "recall what you remember, or forget something.",
         {"action": choice(["remember", "recall", "forget"]),
          "text": text("remember: the fact, written clearly ('My games are on the D drive'); "
                       "recall: the topic or ''; forget: what to forget, or 'everything'")}, ["action"]),
    tool("routine", "Create, list or delete the user's routines ('when I say X, do A, B, C').",
         {"action": choice(["create", "list", "delete"]),
          "trigger": text("the routine's trigger phrase X (create, delete)"),
          "steps": {"type": "array", "items": {"type": "string"},
                    "description": "create: each action as a short command, e.g. ['open steam', 'gaming mode']"}},
         ["action"]),
]

TOOL_NAMES = {t["function"]["name"] for t in TOOLS}

# Only offered while Kageon is waiting for an answer ("Are you sure...?" / "Which one?"), for answers the
# instant yes/no rules don't understand ("go on then, finish it").
ANSWER_TOOL = tool("answer_question", "Answer the question you just asked the user, using their message.",
                   {"approve": {"type": "boolean", "description": "true = yes / go ahead, false = no / cancel"},
                    "choice": text("for 'which one?' questions: the option the user picked")}, ["approve"])

# tool -> (old intent, {tool argument: intent field})
SIMPLE = {
    "close_app": ("close_app", {"name": "target"}),
    "web_search": ("web_search", {"query": "target", "site": "site", "browser": "browser"}),
    "play_media": ("play_media", {"query": "target", "site": "site"}),
    "media_control": ("media_control", {"action": "target"}),
    "system_stats": ("system_stats", {}),
    "set_mode": ("set_mode", {"mode": "target"}),
    "look_at_screen": ("screen", {"question": "target"}),
    "type_text": ("type_text", {"text": "target", "app": "dest"}),
    "list_folder": ("list_folder", {"folder": "target"}),
    "find_file": ("find_file", {"name": "target"}),
    "create_folder": ("create_folder", {"name": "target", "where": "dest"}),
    "rename": ("rename_file", {"name": "target", "new_name": "dest"}),
    "organize_folder": ("organize_folder", {"folder": "target"}),
    "undo_file_change": ("undo", {}),
}
# tools with an "action" / "op" choice -> one old intent per choice
POWER = {"lock": "lock_pc", "sleep": "sleep_pc", "shutdown": "shutdown_pc", "restart": "restart_pc",
         "cancel_shutdown": "cancel_shutdown"}
MOVE = {"move": "move_files", "copy": "copy_files"}
MEMORY = {"remember": "remember", "recall": "recall", "forget": "forget"}
ROUTINE = {"create": "create_routine", "list": "list_routines", "delete": "delete_routine"}


def _args(raw) -> dict:
    """Ollama gives the arguments as a dict; some models send a JSON string instead."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def _strings(value) -> list[str]:
    items = value if isinstance(value, list) else [value]
    return [str(x).strip() for x in items if str(x or "").strip()]


def to_intent(name: str, raw_args) -> dict | None:
    """A tool call -> the intent dict assistant.py already knows how to run safely. None = not a valid call."""
    a = _args(raw_args)
    s = lambda key: str(a.get(key) or "").strip()
    p = {"intent": "", "target": "", "browser": "", "site": "", "dest": "", "steps": [], "reply": "", "confidence": 1.0}

    if name in SIMPLE:
        intent, fields = SIMPLE[name]
        p["intent"] = intent
        for arg, field_name in fields.items():
            p[field_name] = s(arg)
        return p
    if name == "answer_question":
        approve = a.get("approve") in (True, "true", "True", "yes")
        return {**p, "intent": "confirm" if approve else "deny", "target": s("choice")}
    if name == "open":
        targets = _strings(a.get("targets"))
        return {**p, "intent": "open_app", "target": ", ".join(targets), "browser": s("browser")} if targets else None
    if name == "power" and s("action") in POWER:
        return {**p, "intent": POWER[s("action")]}
    if name == "move_or_copy" and s("op") in MOVE:
        return {**p, "intent": MOVE[s("op")], "target": s("what"), "site": s("source"), "dest": s("dest")}
    if name == "memory" and s("action") in MEMORY:
        return {**p, "intent": MEMORY[s("action")], "target": s("text")}
    if name == "routine" and s("action") in ROUTINE:
        return {**p, "intent": ROUTINE[s("action")], "target": s("trigger"), "steps": _strings(a.get("steps"))}
    return None

def to_tool_call(intent: str, target: str = "") -> tuple[str, dict] | None:
    """The other way round: an intent that ran (e.g. through the instant rules) -> how it looks as a tool call.
    Used for Kageon's history, so every past action appears there as a real tool call. None = not an action."""
    for name, (i, fields) in SIMPLE.items():
        if i == intent:
            main = next((arg for arg, f in fields.items() if f == "target"), None)
            return name, ({main: target} if main else {})
    if intent == "open_app":
        return "open", {"targets": _strings(target.split(","))}
    for name, table, key, arg in (("power", POWER, "action", ""), ("move_or_copy", MOVE, "op", "what"),
                                  ("memory", MEMORY, "action", "text"), ("routine", ROUTINE, "action", "trigger")):
        for choice_, i in table.items():
            if i == intent:
                return name, {key: choice_, **({arg: target} if arg else {})}
    return None