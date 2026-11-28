"""The agent loop (check 7 in Assistant._handle): the model calls tools, sees the results, and answers."""
import pytest

from assistant import MAX_ROUNDS, Assistant
from conftest import FakeLLM
from executor import Executor
from files import FileManager
from telemetry import TelemetryCollector


class ScriptedLLM(FakeLLM):
    """Plays a model that follows a script: each round is a list of (tool, arguments), or a string = the answer."""

    def __init__(self, rounds):
        super().__init__()
        self.rounds = list(rounds)
        self.tools_offered = []

    async def chat_tools(self, messages, tools, temperature=0.2, think=None):
        self.calls.append(messages)
        self.tools_offered.append({t["function"]["name"] for t in tools})
        step = self.rounds.pop(0) if self.rounds else "Done."
        if isinstance(step, str):
            return {"role": "assistant", "content": step}
        return {"role": "assistant", "content": "",
                "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in step]}


def tool_results(messages):
    """What the model was told about its tool calls."""
    return [m["content"] for m in messages if m["role"] == "tool"]


@pytest.fixture
def make(fake_index):
    def _make(rounds, files=None):
        ex = Executor(dry_run=True, app_index=fake_index, files=files)
        ex.find_processes = lambda q: {"Discord.exe": [5]}
        llm = ScriptedLLM(rounds)
        return Assistant(llm, ex, TelemetryCollector(), confirm_timeout=60), llm
    return _make


async def test_several_tools_one_after_another(make):
    a, llm = make([[("open", {"targets": ["discord"]})],
                   [("media_control", {"action": "volume_up"})],
                   "Discord is open and it's louder."])
    r = await a.handle_text("get discord going and make it louder")
    assert r["status"] == "done" and r["reply"] == "Discord is open and it's louder."
    assert [t["intent"] for t in r["data"]["tools"]] == ["open_app", "media_control"]
    assert len(llm.calls) == 3
    assert tool_results(llm.calls[-1]) == ["Done: Opening Discord.", "Done: Volume up."]


async def test_looks_in_a_folder_then_moves_by_what_it_saw(make, tmp_path):
    roots = {n: tmp_path / n for n in ("downloads", "documents")}
    for folder in roots.values():
        folder.mkdir()
    for f in ("cv.pdf", "report.pdf", "cat.png"):
        (roots["downloads"] / f).write_text(f)
    files = FileManager(roots=roots, journal_path=tmp_path / "journal.json")
    a, llm = make([[("list_folder", {"folder": "downloads"})],
                   [("move_or_copy", {"op": "move", "what": "pdfs", "source": "downloads", "dest": "documents"})],
                   "Moved your two PDFs to Documents."], files=files)
    r = await a.handle_text("what's in my downloads? put the pdfs in documents")
    assert "cv.pdf" in tool_results(llm.calls[1])[0]            # the model saw the real file names
    assert r["status"] == "needs_confirmation"                  # moving 2 files asks first, and the loop stops
    assert len(llm.calls) == 2
    r = await a.handle_text("yes")
    assert r["status"] == "done" and sorted(p.name for p in roots["documents"].iterdir()) == ["cv.pdf", "report.pdf"]


async def test_a_question_stops_the_loop_and_says_what_was_done(make):
    a, llm = make([[("open", {"targets": ["spotify"]}), ("close_app", {"name": "discord"})], "never reached"])
    r = await a.handle_text("put spotify on and get rid of discord")
    assert r["status"] == "needs_confirmation" and r["pending_id"]
    assert r["reply"] == "Opening Spotify. Are you sure you want to close Discord?"
    assert len(llm.calls) == 1


async def test_odd_answer_to_a_question_uses_answer_question(make):
    a, llm = make([[("close_app", {"name": "discord"})],
                   [("answer_question", {"approve": True})], "Closed it."])
    await a.handle_text("shut discord down for me")
    assert "answer_question" not in llm.tools_offered[0]        # only offered while a question is waiting
    r = await a.handle_text("go on then, finish it")
    assert "answer_question" in llm.tools_offered[1]
    assert r["status"] == "done" and r["reply"] == "Closed it."
    assert not a.has_pending()


async def test_invalid_tool_call_is_reported_not_run(make):
    a, llm = make([[("format_disk", {"drive": "C"})], [("power", {"action": "explode"})], "I can't do that."])
    r = await a.handle_text("wipe my drive")
    assert r["status"] == "chat" and r["reply"] == "I can't do that."
    errors = tool_results(llm.calls[-1])
    assert len(errors) == 2 and all(e.startswith("Error:") for e in errors)


async def test_the_same_call_runs_only_once(make):
    a, llm = make([[("open", {"targets": ["spotify"]})], [("open", {"targets": ["spotify"]})], "Opened."])
    r = await a.handle_text("spotify please")
    assert len(r["data"]["tools"]) == 1
    assert tool_results(llm.calls[-1])[1].startswith("Already done")


async def test_round_limit(make):
    a, llm = make([[("system_stats", {})]] * 10)                 # a model that never stops calling tools
    r = await a.handle_text("keep going forever")
    assert len(llm.calls) == MAX_ROUNDS
    assert r["status"] == "done" and r["reply"]                 # still answers with what the tools said


async def test_no_answer_and_no_tools_is_a_failure(make):
    a, _ = make([""])
    r = await a.handle_text("hmm")
    assert r["status"] == "failed" and r["reply"]


async def test_failed_tool_is_failed(make):
    a, llm = make([[("open", {"targets": ["photoshop"]})], "I couldn't find Photoshop."])
    r = await a.handle_text("fire up photoshop")
    assert r["status"] == "failed"
    assert tool_results(llm.calls[-1])[0].startswith("Failed:")


async def test_history_is_plain_text(make):
    a, llm = make(["Shakespeare wrote it.", "Around 1600."])
    await a.handle_text("who wrote hamlet?")
    await a.handle_text("when?")
    sent = llm.calls[-1]
    assert {"role": "assistant", "content": "Shakespeare wrote it."} in sent
    assert not any(m["role"] == "assistant" and m["content"].startswith("{") for m in sent)


async def test_llm_down(make):
    a, llm = make([])

    async def boom(*args, **kwargs):
        from llm import LLMError
        raise LLMError("Ollama is not running")
    llm.chat_tools = boom
    r = await a.handle_text("tell me a joke")
    assert r["status"] == "error" and "Ollama is not running" in r["reply"]
    

async def test_a_bug_ends_in_an_error_reply_not_silence(make):
    a, llm = make([])

    async def bug(*args, **kwargs):
        raise TypeError("something in the code is wrong")
    llm.chat_tools = bug
    r = await a.handle_text("tell me a joke")          # must not raise
    assert r["status"] == "error" and "log" in r["reply"]



async def test_history_keeps_the_real_tool_calls(make):
    a, llm = make([[("open", {"targets": ["discord"]})], "Discord is open.", "You asked me to open Discord."])
    await a.handle_text("get discord going")
    await a.handle_text("what did I just ask you?")
    sent = llm.calls[-1]
    called = [m for m in sent if m["role"] == "assistant" and m.get("tool_calls")]
    assert called and called[0]["tool_calls"][0]["function"]["name"] == "open"
    assert any(m["role"] == "tool" and m["content"] == "Done: Opening Discord." for m in sent)


async def test_instant_rule_actions_go_into_history_as_tool_calls(make):
    a, llm = make(["Volume went up."])
    assert (await a.handle_text("volume up"))["via"] == "rules"           # no model involved
    await a.handle_text("what did you just do?")
    sent = llm.calls[-1]
    assert any(m.get("tool_calls", [{}])[0].get("function", {}).get("name") == "media_control"
               for m in sent if m["role"] == "assistant")


async def test_a_question_goes_into_history_with_its_tool_call(make):
    a, llm = make([[("close_app", {"name": "discord"})]])
    await a.handle_text("shut discord down for me")
    assert [m["role"] for m in a.history] == ["user", "assistant", "tool", "assistant"]
    assert a.history[-1]["content"] == "Are you sure you want to close Discord?"


async def test_claiming_an_action_without_a_tool_gets_one_more_chance(make):
    a, llm = make(["Discord is opening, and I've turned the volume up.",
                   [("open", {"targets": ["discord"]}), ("media_control", {"action": "volume_up"})],
                   "Discord is open and it's louder."])
    r = await a.handle_text("fire up discord and turn the volume up a bit")
    assert r["status"] == "done" and len(r["data"]["tools"]) == 2
    assert any(m["role"] == "system" and "did not happen" in m["content"] for m in llm.calls[1])
    assert not any("Discord is opening" in (m.get("content") or "") for m in a.history)   # the false claim is gone


async def test_only_one_extra_chance(make):
    a, llm = make(["I'm shutting down your PC now.", "I'm shutting down your PC now."])
    r = await a.handle_text("turn the computer off")
    assert len(llm.calls) == 2 and r["status"] == "chat"


async def test_normal_answers_are_not_sent_back(make):
    a, llm = make(["William Shakespeare wrote Hamlet."])
    await a.handle_text("who wrote hamlet?")
    assert len(llm.calls) == 1


async def test_an_answer_belongs_to_the_request_it_answers(make):
    a, llm = make([[("close_app", {"name": "discord"})]])
    await a.handle_text("shut discord down for me")
    await a.handle_text("yes")                                  # answered by the instant yes/no rule
    assert len(a._turns) == 1                                   # one request, not two
    assert [m["content"] for m in a.history if m["role"] == "user"] == ["shut discord down for me", "yes"]

async def test_promising_the_next_step_gets_one_more_chance(make):
    a, llm = make([[("open", {"targets": ["discord"]})],
                   "Discord is opening. I'll turn the volume up a bit next.",
                   [("media_control", {"action": "volume_up"})],
                   "Discord is open and the volume is up."])
    r = await a.handle_text("fire up discord and turn the volume up a bit")
    assert [t["intent"] for t in r["data"]["tools"]] == ["open_app", "media_control"]
    assert r["reply"] == "Discord is open and the volume is up."