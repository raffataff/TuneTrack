"""hear(): the listening model's request, its answer, and the clips it is sent. No network: _post is replaced, or
a local HTTP server stands in for the provider."""
import base64
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pytest
import soundfile as sf

from tunetrack import api, config, hear


def _ears(monkeypatch, **ears):
    real = config.load_config
    monkeypatch.setattr(config, "load_config", lambda: {**real(), "ears": ears})


@pytest.fixture
def song(tmp_path):
    api.project_new("Hear Song", folder=str(tmp_path / "song"), tempo=120, key="A minor",
                    brief={"genre": "synthwave", "mood": "driving"})
    api.markers(add=[{"at": "1:1", "name": "A"}, {"at": "3:1", "name": "B"}])
    api.track_add("Lead", "synth:lead", role="lead")
    api.write("Lead", "A4:q!mf C5 E5 D5 | C5:h A4:h | E5:q G5 A5 G5 | E5:w", at="1:1")
    return tmp_path


def test_not_set_up_means_no_tool_for_seats_and_a_clear_error():
    assert hear.settings() is None and not hear.ready()
    with pytest.raises(RuntimeError, match="not set up"):
        hear.ask("q", [("A", b"")])


def test_provider_presets_and_overrides(monkeypatch):
    _ears(monkeypatch, provider="dashscope", model="qwen3-omni-flash")
    s = hear.settings()
    assert s["stream"] and s["audio_data"] == "data_url" and s["api_key_env"] == "DASHSCOPE_API_KEY"
    _ears(monkeypatch, base_url="http://localhost:8000/v1", model="Qwen/Qwen3-Omni-30B-A3B-Instruct")
    assert hear.settings()["audio_data"] == "raw"


def test_clip_is_16k_mono_trimmed_and_never_clipped():
    sr = 48000
    t = np.arange(sr * 4) / sr
    st = np.stack([np.sin(2 * np.pi * 440 * t), np.sin(2 * np.pi * 440 * t)]) * 1.5
    wav, secs = hear.clip_wav(st, sr, 1.0, 3.0)
    a, r = sf.read(io.BytesIO(wav))
    assert r == 16000 and a.ndim == 1 and secs == 2.0 and np.max(np.abs(a)) <= 0.991


def test_messages_label_versions_and_ask_for_a_winner():
    m = hear.build_messages("Which lifts more?", [("A", b"x"), ("B", b"y")], {"mood": "tense"}, "Parts: lead.",
                            "data_url")
    assert '"winner"' in m[0]["content"]
    parts = m[1]["content"]
    assert "Brief:" in parts[0]["text"] and "labelled A, B" in parts[0]["text"]
    audio = [p for p in parts if p["type"] == "input_audio"]
    assert len(audio) == 2 and audio[0]["input_audio"]["data"].startswith("data:audio/wav;base64,")
    one = hear.build_messages("q", [("A", b"x")], None, "")
    assert '"winner"' not in one[0]["content"] and one[1]["content"][1]["input_audio"]["data"] == "eA=="


def test_answers_are_parsed_out_of_fences_and_prose():
    assert hear.parse_answer('```json\n{"verdict": "ok"}\n```')["verdict"] == "ok"
    assert hear.parse_answer('Sure! {"verdict": "ok", "fits_brief": 6} hope that helps')["fits_brief"] == 6
    assert hear.parse_answer("no json here")["unparsed"]


def test_votes_take_the_median_and_the_most_named_winner(monkeypatch):
    _ears(monkeypatch, provider="openrouter", model="m")
    replies = iter([{"fits_brief": 4, "winner": "A"}, {"fits_brief": 8, "winner": "b"}, {"fits_brief": 7, "winner": "B"}])
    monkeypatch.setattr(hear, "_post", lambda s, msgs: json.dumps(next(replies)))
    r = hear.ask("q", [("A", b"x"), ("B", b"y")], votes=3)
    assert r["fits_brief"] == 7 and r["winner"] == "B" and r["winner_votes"] == "2/3" and len(r["others"]) == 2


def test_hear_renders_the_section_and_compares_with_the_session(song, monkeypatch):
    _ears(monkeypatch, provider="openrouter", model="m")
    sent = {}

    def fake(s, msgs):
        sent["msgs"] = msgs
        return '{"verdict": "fine", "winner": "A"}'
    monkeypatch.setattr(hear, "_post", fake)
    r = api.hear("Does B lift?", section="B", compare=["session"])
    assert r["verdict"] == "fine" and set(r["clips"]) == {"A", "B"} and "blind_spots" in r
    assert 3.5 < r["clips"]["A"] < 4.5  # bars 3-4 at 120 bpm: 4 seconds
    text = sent["msgs"][1]["content"][0]["text"]
    assert "synthwave" in text and "Parts: Lead" in text and "bars 3:1" in text
    assert (song / "song" / "renders" / "hear.json").exists()


def test_streamed_answers_are_joined_and_the_key_comes_from_the_environment(monkeypatch):
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            seen["auth"] = self.headers.get("Authorization")
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.end_headers()
            for chunk in ('{"verd', 'ict": "ok"}'):
                self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': chunk}}]})}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        _ears(monkeypatch, base_url=f"http://127.0.0.1:{srv.server_port}/v1", model="omni", stream=True,
              api_key_env="TT_TEST_EARS_KEY")
        monkeypatch.setenv("TT_TEST_EARS_KEY", "sekrit")
        r = hear.ask("q", [("A", b"wav")])
    finally:
        srv.shutdown()
    assert r["verdict"] == "ok" and seen["auth"] == "Bearer sekrit" and seen["body"]["stream"]
    assert base64.b64decode(seen["body"]["messages"][1]["content"][1]["input_audio"]["data"]) == b"wav"
