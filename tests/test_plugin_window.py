"""A plugin effect's own window and the Mix console's settings panel: settings read as the plugin shows them, what
is turned in the window is read back and kept in the project, and keeping it does not reload the plugin."""
import os
from pathlib import Path

import numpy as np
import pytest

from tunetrack import api, engine, live, livehost
from tunetrack.model import Device, Project

XLIMIT = Path(r"C:\Program Files\Common Files\VST3\SSL X-Limit.vst3")
NEEDS_XLIMIT = pytest.mark.skipif(not (XLIMIT.exists() and live.engine_runs()),
                                  reason="SSL X-Limit and a live engine that runs")


@pytest.fixture
def proj(tmp_path):
    api.project_new("Win", folder=str(tmp_path / "win"))
    api.track_add("Lead", "synth:pluck")
    return api.load()


def test_a_device_keeps_its_own_state_file_and_it_wins_over_the_patchs(proj):
    d = Device("vst3", "SSL X-Limit", state="states/abc.state", params={"Ceiling": 0.5})
    assert Device.from_json(d.to_json()) == d
    assert "state" not in Device("vst3", "X").to_json()
    with pytest.raises(FileNotFoundError, match="saved settings are missing"):
        engine._resolve_device(d, proj, False)


def test_device_state_keeps_the_window_and_drops_the_settings_it_holds(proj, monkeypatch):
    monkeypatch.setattr(api, "_sidechain_switches", lambda *a, **k: ({}, []))
    proj.track("Lead").fx.append(Device("vst3", "SSL X-Limit", params={"Ceiling": 0.5}))
    proj.track("Lead").fx.append(Device("builtin", "gain"))
    proj.save()
    api.device_state("Lead", 0, "states/one.state", project=str(proj.path))
    dev = Project.load(proj.path).track("Lead").fx[0]
    assert dev.state == "states/one.state" and dev.params == {}
    with pytest.raises(ValueError, match="not a plugin"):
        api.device_state("Lead", 1, "states/two.state", project=str(proj.path))
    api.undo(project=str(proj.path))  # kept like any edit: it can be undone
    assert Project.load(proj.path).track("Lead").fx[0].params == {"Ceiling": 0.5}


def test_window_edits_are_saved_once_the_knobs_rest(proj, monkeypatch):
    """The engine counts a plugin's own edits per ref; once the count stops moving, its state is written to a file
    of its own, the project's device points at it, and the engine is told to keep the instance (adopt)."""
    proj.track("Lead").fx[:] = [Device("vst3", "SSL X-Limit", bypass=True), Device("vst3", "SSL X-Limit")]
    proj.save()
    tid = proj.track("Lead").id
    monkeypatch.setattr(live, "_fx_spec", lambda d, p, label="", warnings=None: None if d.bypass else {"type": "vst3"})
    calls = []

    class Eng:
        tick = {"edits": {f"{tid}/fx/0": [3, 0, True]}}

        def call(self, op, **kw):
            calls.append((op, kw))
            if op in ("save_state", "adopt"):
                Path(kw["file"]).parent.mkdir(parents=True, exist_ok=True)
                Path(kw["file"]).write_bytes(b"state")
            return {}

    class P:
        engine = Eng()
        project = Project.load(proj.path)

    clock = [100.0]
    monkeypatch.setattr(livehost.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(livehost, "_view", proj.path)
    monkeypatch.setattr(livehost, "_player", P)
    livehost._seen_edits.clear()
    assert livehost.edits() == {f"{tid}:1": 3}  # the page's name for it: the chain place, bypassed one counted
    livehost._keep_window_edits(P)
    clock[0] += livehost.WINDOW_QUIET_S / 2
    livehost._keep_window_edits(P)
    assert calls == []  # still being turned
    clock[0] += livehost.WINDOW_QUIET_S
    livehost._keep_window_edits(P)
    assert [c[0] for c in calls] == ["save_state", "adopt"]
    dev = Project.load(proj.path).track("Lead").fx[1]
    assert dev.state.startswith("states/") and Path(calls[1][1]["state"]) == proj.path / dev.state
    assert calls[1][1]["state"] == engine.device_state_path(Project.load(proj.path), dev.state)
    assert calls[1][1]["params"] == {}
    P.engine.tick = {"edits": {f"{tid}/fx/0": [3, 3, True]}}  # saved: nothing more to do
    clock[0] += 10
    livehost._keep_window_edits(P)
    assert len(calls) == 2


def _spec(tmp: Path, params: dict, state: str | None = None) -> dict:
    import soundfile as sf
    sr, n = 48000, 24000
    if not (tmp / "quiet.wav").exists():  # the engine holds it open once loaded
        sf.write(str(tmp / "quiet.wav"), np.zeros((n, 2), np.float32), sr)
    strip = {"on": True, "out": "master", "sends": [], "db": 0.0, "pan": 0.0, "vol_auto": [], "pan_auto": []}
    dev = {"type": "vst3", "path": str(XLIMIT), "shell": None, "state": state, "name": "SSL X-Limit", "params": params}
    return {"sr": sr, "block": 512, "ts": [4, 4], "end": n, "tempo": [[0, 0.0, 120.0]], "loop": None,
            "tracks": [{**strip, "id": "t", "name": "T", "kind": "audio", "fx": [dev],
                        "source": {"type": "stem", "file": str(tmp / "quiet.wav")}}], "master": {"db": 0.0, "fx": []}}


@NEEDS_XLIMIT
def test_the_engine_reads_settings_as_the_plugin_shows_them_and_keeps_an_adopted_instance(tmp_path):
    eng = live.Engine(no_device=True)

    def ceiling():
        return next(p for p in eng.call("params", ref="t/fx/0", query="ceiling")["params"] if p["name"] == "Ceiling")

    try:
        eng.load_spec(_spec(tmp_path, {}), tmp_path / "s.json")
        start = ceiling()
        assert start["label"] == "dB" and float(start["text"]) == pytest.approx(-0.1, abs=0.05)
        # asked without moving it: halfway is far below the default, and "-1" is found on the travel
        assert float(eng.call("param_text", ref="t/fx/0", name="Ceiling", value=0.5)["text"]) < -6
        got = eng.call("param_text", ref="t/fx/0", name="Ceiling", text="-1 dB")
        assert float(got["text"]) == pytest.approx(-1.0, abs=0.05) and ceiling()["value"] == start["value"]
        # a setting the spec stops giving goes back to what the plugin had, without a reload
        eng.load_spec(_spec(tmp_path, {"Ceiling": "-3"}), tmp_path / "s.json")
        assert float(ceiling()["text"]) == pytest.approx(-3.0, abs=0.05)
        eng.load_spec(_spec(tmp_path, {}), tmp_path / "s.json")
        assert ceiling()["value"] == pytest.approx(start["value"], abs=1e-4)
        # adopt: the instance becomes the device with its state file; the next load keeps it as it is
        eng.load_spec(_spec(tmp_path, {"Ceiling": "-3"}), tmp_path / "s.json")
        state = tmp_path / "states" / "x.state"
        eng.call("adopt", ref="t/fx/0", file=str(state), state=str(state), params={})
        assert state.stat().st_size > 0
        # proof it is not loaded again: the file now holds the default, under the time the engine knows it by
        default = tmp_path / "default.state"
        eng.call("save_state", ref="t/fx/0", file=str(default))  # still -3 here
        mtime = state.stat().st_mtime_ns
        eng2 = live.Engine(no_device=True)
        try:
            eng2.load_spec(_spec(tmp_path, {}), tmp_path / "s2.json")
            eng2.call("save_state", ref="t/fx/0", file=str(state))
        finally:
            eng2.close()
        os.utime(state, ns=(mtime, mtime))
        eng.load_spec(_spec(tmp_path, {}, state=str(state)), tmp_path / "s.json")
        assert float(ceiling()["text"]) == pytest.approx(-3.0, abs=0.05)  # a reload would have read the default
    finally:
        eng.close()
