"""Tools that only look say so (readOnlyHint): clients then skip the question to the user, and may run them side by side."""
import asyncio
import hashlib
import json
import time
from pathlib import Path

import pytest

from tunetrack import api, config, knowledge, mcp_server, studio, takes

LOOKS = {
    "status", "project_list", "project_info", "picture_frames", "notes_read", "theory", "knowledge", "plugins_list",
    "plugin_params", "patches_list", "synths_list", "sfz_list", "sfz_info", "audition", "phrasing_report", "score",
    "analyze", "listen", "studio_status", "report_list", "report_read", "take_diff", "compare", "scope",
}
# What TuneTrack makes again by itself: caches, pictures of the notes, test phrases. Everything else is the user's.
WORKING = {"renders", "cache", "audition", "auditions", "sheets"}


@pytest.fixture(autouse=True)
def _as_user():
    studio.seat_join(None)
    api.set_default_project(None)
    yield
    studio.seat_join(None)
    api.set_default_project(None)


@pytest.fixture
def song(tmp_path):
    api.project_new("Look", folder=str(tmp_path / "song"), tempo=120, key="D minor")
    api.track_add("Lead", "synth:pad")
    api.write("Lead", "D4:q F4 A4 D5")
    return tmp_path / "song"


def _hints() -> dict:
    return {t.name: t.annotations for t in asyncio.run(mcp_server.mcp.list_tools())}


def _answer(out) -> dict:
    content = out.content if hasattr(out, "content") else out[0] if isinstance(out, tuple) else out
    return json.loads(content[0].text)


def _call(name: str, args: dict) -> dict:
    return _answer(asyncio.run(mcp_server.mcp.call_tool(name, args)))


def _files(*roots: Path) -> dict:
    return {str(f): hashlib.sha256(f.read_bytes()).hexdigest() for r in roots for f in Path(r).rglob("*")
            if f.is_file() and not WORKING & set(f.relative_to(r).parts)}


def test_the_tools_that_only_look_say_so_and_no_other_does():
    hints = _hints()
    assert set(hints) == set(mcp_server.TOOLS)
    assert {n for n, a in hints.items() if a and a.read_only_hint} == LOOKS
    # reads or changes depending on its arguments, marks messages as read, costs money, makes a sound, opens a window
    assert not LOOKS & {"harmony", "markers", "hits", "tempo_fit", "picture", "lessons", "needs_you", "cue_catalog",
                        "cleanup", "inbox", "hear", "play", "ui_open", "project_open", "take_use", "render"}


def test_looking_changes_nothing_of_the_users(song, tmp_path):
    report = studio.report_write("Notes", "All fine")["report"]
    studio.message_send("you", "hello")
    take = takes.take_new("try")["take"]
    api.write("Lead", "A4:w", at="2:1")  # the take differs from the session
    takes.take_use(None)
    sfz = tmp_path / "one.sfz"
    sfz.write_text("<region> sample=*sine lokey=40 hikey=60", encoding="utf-8")
    note = config.HOME / knowledge.KNOWLEDGE / "cadences.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("# Cadences\nSummary: how phrases end\n\n## Half\nStops on V.\n", encoding="utf-8")
    calls = {
        "status": {}, "project_list": {}, "project_info": {}, "notes_read": {}, "theory": {"progression": "i V"},
        "knowledge": {"topic": "cadences"}, "plugins_list": {}, "patches_list": {}, "synths_list": {}, "sfz_list": {},
        "sfz_info": {"path": str(sfz)}, "audition": {"instrument": "synth:pad", "phrase": "C4:q"},
        "phrasing_report": {}, "score": {}, "analyze": {}, "listen": {}, "studio_status": {}, "report_list": {},
        "report_read": {"report": report}, "take_diff": {"take": take}, "compare": {"before": take},
        "scope": {},
    }
    # these two need a plugin or a video: test_picture.py calls picture_frames, plugin_params reads a loaded plugin
    assert LOOKS - set(calls) == {"plugin_params", "picture_frames"}
    before = _files(song, config.HOME)
    assert any(f.endswith("project.json") for f in before) and any(f.endswith("state.json") for f in before)
    for name, args in calls.items():
        assert _call(name, args), name
        assert _files(song, config.HOME) == before, f"{name} changed something"


def test_two_looks_at_once_do_not_get_each_others_answer(monkeypatch):
    """A client may run looking tools side by side, and some of them pass a working file on under one fixed name."""
    def plugin(cmd, arg, timeout=0):  # stands in for the plugin's process, which reads its question from that file
        time.sleep(0.05)
        return {"asked": json.loads(Path(arg).read_text(encoding="utf-8"))["query"]}

    monkeypatch.setattr(api.plugins, "run_worker", plugin)
    monkeypatch.setattr(api, "parse_device", lambda *a, **k: None)
    monkeypatch.setattr(api.engine, "resolve_device", lambda *a, **k: {})

    async def together():
        return await asyncio.gather(*(mcp_server.mcp.call_tool("plugin_params", {"device": "vst3:Any", "query": q})
                                      for q in "abcd"))

    assert [_answer(r)["asked"] for r in asyncio.run(together())] == list("abcd")
