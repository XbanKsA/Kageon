from agent_tools import TOOL_NAMES, TOOLS, to_intent
from assistant import INTENTS

# one valid example call per tool
EXAMPLES = {
    "open": {"targets": ["steam", "youtube"]},
    "close_app": {"name": "spotify"},
    "web_search": {"query": "weather in abha", "site": "google"},
    "play_media": {"query": "shape of you"},
    "media_control": {"action": "volume_up"},
    "system_stats": {},
    "power": {"action": "shutdown"},
    "set_mode": {"mode": "gaming"},
    "look_at_screen": {"question": "what is this error?"},
    "type_text": {"text": "Hello Sara!", "app": "notepad"},
    "list_folder": {"folder": "downloads"},
    "find_file": {"name": "cv"},
    "create_folder": {"name": "Projects", "where": "desktop"},
    "move_or_copy": {"op": "move", "what": "pdfs", "source": "downloads", "dest": "documents"},
    "rename": {"name": "budget", "new_name": "budget 2026"},
    "organize_folder": {"folder": "desktop"},
    "undo_file_change": {},
    "memory": {"action": "remember", "text": "My games are on the D drive"},
    "routine": {"action": "create", "trigger": "gaming time", "steps": ["open steam", "gaming mode"]},
}


def test_every_tool_maps_to_a_known_intent():
    assert set(EXAMPLES) == TOOL_NAMES                      # an example for every tool, no extras
    for name, args in EXAMPLES.items():
        p = to_intent(name, args)
        assert p is not None, name
        assert p["intent"] in INTENTS, name


def test_tool_schemas_are_well_formed():
    for t in TOOLS:
        f = t["function"]
        props = f["parameters"]["properties"]
        assert f["description"]
        assert all(r in props for r in f["parameters"]["required"]), f["name"]


def test_arguments_land_in_the_right_fields():
    p = to_intent("open", {"targets": ["steam", "youtube"], "browser": "chrome"})
    assert p["intent"] == "open_app" and p["target"] == "steam, youtube" and p["browser"] == "chrome"
    p = to_intent("move_or_copy", EXAMPLES["move_or_copy"])
    assert (p["intent"], p["target"], p["site"], p["dest"]) == ("move_files", "pdfs", "downloads", "documents")
    p = to_intent("type_text", EXAMPLES["type_text"])
    assert p["target"] == "Hello Sara!" and p["dest"] == "notepad"          # capitals kept
    p = to_intent("routine", EXAMPLES["routine"])
    assert p["intent"] == "create_routine" and p["target"] == "gaming time" and p["steps"] == ["open steam", "gaming mode"]
    assert to_intent("power", {"action": "lock"})["intent"] == "lock_pc"
    assert to_intent("memory", {"action": "recall"})["target"] == ""


def test_json_string_arguments_work():
    assert to_intent("list_folder", '{"folder": "downloads"}')["target"] == "downloads"


def test_bad_calls_are_rejected():
    assert to_intent("format_disk", {}) is None                    # not a tool
    assert to_intent("power", {"action": "explode"}) is None        # not one of the choices
    assert to_intent("open", {"targets": []}) is None               # nothing to open
    assert to_intent("memory", {}) is None
    assert to_intent("list_folder", "not json")["target"] == ""      # broken arguments -> empty, never a crash
    

def test_tool_call_round_trip():
    """intent -> tool call (for history) gives back the same tool the intent came from."""
    from agent_tools import to_tool_call
    for name, args in EXAMPLES.items():
        p = to_intent(name, args)
        call = to_tool_call(p["intent"], p["target"])
        assert call is not None and call[0] == name, name
    assert to_tool_call("open_app", "steam, youtube") == ("open", {"targets": ["steam", "youtube"]})
    assert to_tool_call("chat") is None