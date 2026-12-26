"""Reference tracks: what a recording measures, and how it reaches the brief, listen() and the page."""
import asyncio
import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from tunetrack import api, chordbeat, listening, mcp_server, model, reference, server, studio, takes

SR = 48000


@pytest.fixture(autouse=True)
def _as_user():
    studio.seat_join(None)
    api.set_default_project(None)
    yield
    studio.seat_join(None)
    api.set_default_project(None)


def _tone(midi, n):
    t = np.arange(n) / SR
    f = 440 * 2 ** ((midi - 69) / 12)
    return sum(np.sin(2 * np.pi * f * k * t) / k ** 1.5 for k in (1, 2, 3, 4))


def _piece(bpm=120.0, bars=32, loud_from=16) -> np.ndarray:
    """Chords and clicks: Am F C E (the G# says A minor), quiet and plain, then loud and busy from one bar on."""
    beat = 60 / bpm
    out = np.zeros((2, int(bars * 4 * beat * SR)), np.float32)
    rng = np.random.default_rng(1)
    chords = [(45, 57, 60, 64), (41, 57, 60, 65), (48, 55, 60, 64), (40, 56, 59, 64)]
    for bar in range(bars):
        big = bar >= loud_from
        a = int(bar * 4 * beat * SR)
        n = int(4 * beat * SR * 0.95)
        out[:, a:a + n] += (sum(_tone(m, n) for m in chords[bar % 4]) * (0.05 if big else 0.03)).astype(np.float32)
        for k in range(8 if big else 4):
            i = int((bar * 4 + k * (0.5 if big else 1)) * beat * SR)
            m = min(2400, out.shape[1] - i)
            hit = rng.normal(size=m) * np.exp(-np.arange(m) / 400) * (0.5 if big else 0.12)
            out[:, i:i + m] += hit.astype(np.float32)
    return out


@pytest.fixture(scope="module")
def recording(tmp_path_factory):
    f = tmp_path_factory.mktemp("ref") / "My Song.wav"
    sf.write(f, _piece().T, SR)
    return f


@pytest.fixture
def song(tmp_path):
    api.project_new("Ref", folder=str(tmp_path / "song"), tempo=100, key="D minor", brief={"genre": "folk"})
    api.track_add("Lead", "synth:lead", role="lead")
    api.write("Lead", "D4:q F4 A4 D5 | A4:w | D4:q F4 A4 D5 | A4:w")
    return tmp_path / "song"


def test_a_recording_is_measured(recording):
    s = reference.measure(recording)
    g = s["groove"]
    assert any(abs(b / 120 - 1) < 0.02 for b in (g["tempo"], *g["also"]))
    assert "A minor" in s["key"]["keys"]
    assert any(abs(d["from"] - 32) < 2.1 for d in s["detail"][1:])  # bar 17 at 120
    secs = s["form"]["sections"]
    assert secs[-1]["level_db"] > secs[0]["level_db"] + 3 and secs[-1]["attacks_per_s"] > secs[0]["attacks_per_s"]
    assert sum(x["seconds"] for x in secs) == pytest.approx(s["seconds"], abs=1)
    json.dumps(s)


def test_silence_around_a_recording_does_not_count(recording, tmp_path):
    a = _piece()
    f = tmp_path / "padded.wav"
    sf.write(f, np.pad(a, ((0, 0), (5 * SR, 20 * SR))).T, SR)
    padded, plain = reference.measure(f), reference.measure(recording)
    assert padded["seconds"] == pytest.approx(plain["seconds"], abs=0.3)
    assert padded["mix"]["crest_db"] == pytest.approx(plain["mix"]["crest_db"], abs=0.2)
    for bad, n in (("short.wav", SR), ("silent.wav", 10 * SR)):
        sf.write(tmp_path / bad, np.zeros((n, 2), np.float32), SR)
        with pytest.raises(ValueError, match="nothing to measure"):
            reference.measure(tmp_path / bad)


def test_a_reference_is_added_changed_and_removed(song, recording):
    got = api.reference(str(recording))["references"]
    assert [(r["file"], r["use"]) for r in got] == [("references/My Song.wav", ["mix"])]
    assert (song / "references" / "My Song.wav").is_file() and got[0]["mix"]["lufs"] < 0
    api.reference("1", use="form, groove", note="the lift")
    api.reference(str(recording))  # the same file again is the same reference
    row = api.reference()["references"]
    assert len(row) == 1 and row[0]["use"] == ["form", "groove"] and row[0]["note"] == "the lift"
    line = api.project_info()["brief"]["reference_tracks"][0]
    assert "never a tune" in api.project_info()["brief"]["reference_tracks_are"]
    assert "bpm" in line["groove"] and "|" in line["form"] and "key" not in line and "mix" not in line
    with pytest.raises(ValueError, match="what to borrow"):
        api.reference("My Song", use=["melody"])
    with pytest.raises(ValueError, match="No reference track"):
        api.reference("9", use="mix")
    with pytest.raises(FileNotFoundError):
        api.reference(str(song / "nope.mp3"))
    with pytest.raises(ValueError, match="reference track is one of"):
        api.reference(str(song / "project.json"))
    with pytest.raises(ValueError, match="reference\\(\\)"):
        api.project_set(brief={"reference_tracks": [{"file": "x"}]})
    api.reference(remove="my song")
    assert api.reference() == {"references": []} and "reference_tracks" not in api.load().brief


def test_agents_see_only_what_is_borrowed(song, recording):
    r = mcp_server.reference(file=str(recording), use=["groove"])["references"][0]
    assert "groove" in r and not {"mix", "form", "key", "curve"} & set(r)


def test_the_old_single_reference_becomes_a_listed_one(song, recording):
    api.project_set(brief={"reference_file": str(recording)})
    assert api.reference()["references"][0]["use"] == ["mix"]
    api.reference("1", use=["mix", "key"])
    b = api.load().brief
    assert "reference_file" not in b and b["reference_tracks"] == [{"file": "references/My Song.wav", "use": ["mix", "key"]}]


def test_a_take_hears_the_sessions_references(song, recording):
    api.reference(str(recording))
    (song / "old.wav").write_bytes(recording.read_bytes())
    api.project_set(brief={"reference_file": "old.wav"})
    tk = takes.take_new("Mix", seat="mix", use=False, session=str(song))
    rep = api.listen(project=tk["project"], probe=False)
    assert [r["file"] for r in rep["reference"]] == ["references/My Song.wav", "old.wav"]
    assert "this_mix" in rep["reference"][0] and "this_mix" not in rep["reference"][1]


def test_a_missing_reference_is_said(song, recording):
    api.reference(str(recording))
    (song / "references" / "My Song.wav").unlink()
    rep = api.listen(probe=False)
    assert "reference" not in rep and any("not compared with the reference" in w for w in rep["warnings"])
    assert "no file" in api.reference()["references"][0]["problem"]
    api.reference(remove=1)


def test_only_a_reference_for_the_mix_is_compared(song, recording):
    api.reference(str(recording), use="form")
    assert "reference" not in api.listen(probe=False)
    assert api.listen(probe=False, reference="My Song")["reference"]["file"] == "references/My Song.wav"


def test_the_comparison_says_where_the_tone_differs(recording):
    from scipy.signal import butter, sosfiltfilt
    a = reference.read(recording)
    sheet = reference.measure(recording)
    said = lambda x, **k: listening.against_reference(x.astype(np.float32), SR, -16, "ref", sheet, **k)["differences"]  # noqa: E731
    assert not said(a) and not said(a * 0.3)  # louder or quieter is not a difference in tone
    high = sosfiltfilt(butter(4, 5000, "high", fs=SR, output="sos"), a, axis=1)
    dull = " ".join(said(a - 0.8 * high))
    assert "less at" in dull and "8 kHz -" in dull and "63 Hz" not in dull
    # a quiet stretch is held against the quiet part of the reference, not its loudest
    quiet = listening.against_reference(a, SR, -16, "ref", sheet, span=(0, 16 * SR))
    assert quiet["reference_at"].startswith("0:00")


def test_a_louder_reference_is_no_order_to_be_louder():
    one = {"lufs": -8.0, "tone_db": {}}
    said = listening.compare_reference({"tone_db": {}}, one, -16.0)
    assert len(said) == 1 and "only when the user wants" in said[0]


def test_a_file_dropped_on_the_page(song, recording, monkeypatch):
    from starlette.testclient import TestClient
    api.project_open(str(song))
    c = TestClient(server.app, base_url=f"http://127.0.0.1:{server.PORT}")
    head = {"X-TuneTrack-Token": server.TOKEN}
    ask = lambda body, name="Dropped.wav", h=head: c.post("/api/reference", params={"name": name, "session": str(song)}, content=body, headers=h)  # noqa: E731
    assert ask(b"x", h={}).status_code == 403
    assert ask(b"x", h={**head, "Origin": "http://evil.example"}).status_code == 403
    assert "error" in ask(b"not audio").json() and "error" in ask(b"x", "../../evil.exe").json()
    assert not list((song / "references").iterdir())
    for _ in range(2):
        r = ask(recording.read_bytes(), "..\\..\\Dropped.wav").json()["result"]["references"]
        assert [x["file"] for x in r] == ["references/Dropped.wav"]
    assert [f.name for f in (song / "references").iterdir()] == ["Dropped.wav"]
    monkeypatch.setattr(server, "UPLOAD_MB", 0)
    assert "over" in ask(b"x" * 10).json()["error"]


# ---- chords and beats (chordbeat.py) ---------------------------------------------------------------------------------

needs_reader = pytest.mark.skipif(not chordbeat.available(), reason="the optional chord reader is not installed")


def _heard(names: str, bar=2.0, sure=0.9):
    """What chordbeat.read() gives for one chord a bar; "?" makes a chord doubtful."""
    at = {chordbeat.name(k, False): k for k in range(169)}
    bars = [{"from": i * bar, "to": (i + 1) * bar, "chords": [[at[n.strip("?")], 4, 0.3 if "?" in n else sure]]}
            for i, n in enumerate(names.split())]
    beats = np.arange(0, len(bars) * bar, bar / 4)
    return {"beats": beats, "bars": beats[::4], "per": 4, "tempo": 240 / bar, "chords": bars}


def test_chords_are_told_with_repeats_once():
    said = lambda names, flats=True: chordbeat.told(_heard(names)["chords"], flats)  # noqa: E731
    assert said("Dm A# F C Dm A# F C Dm A# F C") == "(Dm Bb F C) x3"
    assert said("Dm Dm Dm Dm G C") == "Dm x4 G C"
    assert said("Dm? A# F C Dm A#? F C G?") == "(Dm Bb F C) x2 G?"  # heard surely once is enough
    assert said("C#m7 F#m7b5", flats=False) == "C#m7 F#m7b5" and said("N.C. Dm") == "N.C. Dm"
    from tunetrack.theory import parse_chord
    for k in range(168):
        parse_chord(chordbeat.name(k, True))
        parse_chord(chordbeat.name(k, False))


def test_chords_follow_the_sections_and_the_key():
    got = reference.chords(_heard("Dm A# Dm A# F C F? C"), [0.0, 8.1, 16.0], ["D minor", "F major"])
    assert [(x["at"], x["bars"], x["chords"]) for x in got["sections"]] == [("0:00", 4, "(Dm Bb) x2"), ("0:08", 4, "(F C) x2")]
    assert got["by"] == "bar" and got["doubtful"] == pytest.approx(1 / 8, abs=0.01) and set(got["main"]) == {"Dm", "Bb", "F", "C"}


def test_the_bar_is_only_named_when_bars_agree():
    b = np.arange(0, 32, 0.5)
    assert chordbeat.metre(b, b[::4]) == 4 and chordbeat.metre(b, b[::3]) == 3
    assert chordbeat.metre(b, b[[0, 3, 5, 9, 12, 14, 19, 21]]) is None and chordbeat.metre(b, b[:2]) is None
    assert chordbeat.tempo(b) == pytest.approx(120) and chordbeat.tempo(b[:3]) is None


def test_without_the_reader_the_rest_still_works(song, recording, monkeypatch):
    monkeypatch.setattr(chordbeat, "missing", lambda: chordbeat.HOW_TO)
    r = mcp_server.reference(file=str(recording), use=["chords", "form"])["references"][0]
    assert "uv sync" in r["chords"]["missing"] and len(r["form"]["sections"]) > 1
    assert "uv sync" in api.project_info()["brief"]["reference_tracks"][0]["chords"]


def test_installing_the_reader_measures_again(song, recording, monkeypatch):
    marks = []
    for why in (None, chordbeat.HOW_TO):
        monkeypatch.setattr(chordbeat, "missing", lambda why=why: why)
        marks.append(reference._kept(api.load(), recording))
    assert marks[0] != marks[1]


@needs_reader
def test_the_reader_hears_chords_and_beats(song, recording):
    r = mcp_server.reference(file=str(recording), use=["groove", "chords"])["references"][0]
    assert r["groove"]["tempo"] == pytest.approx(120, rel=0.01)
    assert set(r["chords"]["main"]) <= {"Am", "F", "C", "E", "Am7", "Fmaj7", "E7", "C6", "Cmaj7", "F6"}
    assert "chords" in api.project_info()["brief"]["reference_tracks"][0]


@needs_reader
def test_odd_recordings_do_not_break_the_reader(tmp_path):
    rng = np.random.default_rng(0)
    n = 6 * SR
    for name, x in (("noise", rng.normal(size=n) * 0.1), ("tone", 0.2 * np.sin(np.arange(n) * 0.05)),
                    ("click", (np.arange(n) % (SR * 5) < 50) * 0.5)):
        f = tmp_path / f"{name}.wav"
        sf.write(f, np.stack([x, x], 1).astype(np.float32), SR)
        json.dumps(reference.measure(f))
