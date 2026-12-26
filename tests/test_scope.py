"""scope.measure on synthetic signals whose answers are known."""
import numpy as np

from tunetrack import scope

SR = 48000


def pink(n, seed=0):
    rng = np.random.default_rng(seed)
    w = rng.standard_normal(n)
    f = np.fft.rfftfreq(n, 1 / SR)
    spec = np.fft.rfft(w) / np.sqrt(np.maximum(f, 20))
    x = np.fft.irfft(spec, n)
    return (x / np.abs(x).max() * 0.3).astype(np.float32)


def stereo_pink(sec=12, seed=0):
    n = SR * sec
    return np.stack([pink(n, seed), pink(n, seed + 1)])


def test_pink_tilt_and_uncorrelated_stereo():
    rep, _ = scope.measure(stereo_pink(), SR)
    assert -3.8 < rep["spectrum"]["tilt_db_oct"] < -2.2
    st = rep["stereo"]
    assert abs(st["correlation"]) < 0.1
    assert -3.6 < st["mono_loss_db"] < -2.4
    assert not any(w.startswith("lopsided") for w in rep["warnings"])


def test_mono_signal_is_centred_and_narrow():
    m = pink(SR * 10)
    rep, _ = scope.measure(np.stack([m, m]), SR)
    assert rep["stereo"]["correlation"] > 0.99
    assert rep["stereo"]["width_pct"] < 2
    assert abs(rep["stereo"]["mono_loss_db"]) < 0.1


def test_lopsided_band_and_phase_flip():
    a = stereo_pink()
    t = np.arange(a.shape[1]) / SR
    hat = 0.2 * np.sin(2 * np.pi * 4000 * t) * (np.random.default_rng(3).standard_normal(len(t)) > 0)
    a[0] += hat.astype(np.float32)
    rep, _ = scope.measure(a, SR)
    assert any(w.startswith("lopsided") and "left" in w for w in rep["warnings"])
    b = pink(SR * 10)
    rep, _ = scope.measure(np.stack([b, -b]), SR)
    assert rep["stereo"]["correlation"] < -0.99
    assert any("out-of-phase" in w for w in rep["warnings"])
    assert any("cancels in mono" in w for w in rep["warnings"])


def test_resonance_found_and_held_note_excused():
    a = stereo_pink()
    t = np.arange(a.shape[1]) / SR
    a += (0.05 * np.sin(2 * np.pi * 3150 * t)).astype(np.float32)
    rep, _ = scope.measure(a, SR)
    near = [r for r in rep["resonances"] if abs(r["hz"] - 3150) < 60]
    assert near and near[0]["present_pct"] > 80
    assert any("resonance at" in w for w in rep["warnings"])
    # the same peak while a G7 (3136 Hz) is held throughout: the music, not a resonance
    rep, _ = scope.measure(a, SR, notes=[(0.0, 12.0, 103), (2.0, 3.0, 60)])
    near = [r for r in rep["resonances"] if abs(r["hz"] - 3150) < 60]
    assert near and "music" in near[0]
    assert not any("resonance at" in w for w in rep["warnings"])
    # notes that change under it (C4, then E4, then G4) don't explain it: it stays a resonance
    rep, _ = scope.measure(a, SR, notes=[(0.0, 4.0, 60), (4.0, 8.0, 64), (8.0, 12.0, 67)])
    assert any("resonance at" in w and "stays while the notes change" in w for w in rep["warnings"])


def test_partial_that_follows_its_note_is_music():
    """An inharmonic partial (a bell's) that sounds only while its note does is that note, not a resonance."""
    a = stereo_pink() * 0.3
    t = np.arange(a.shape[1]) / SR
    gate = ((t % 4) < 1).astype(np.float32)  # the note sounds 1 s of every 4
    a += (0.08 * gate * np.sin(2 * np.pi * 1469 * t)).astype(np.float32)
    notes = [(s0, s0 + 1.0, 72) for s0 in (0.0, 4.0, 8.0)] + [(s0 + 2.0, s0 + 3.0, 76) for s0 in (0.0, 4.0, 8.0)]
    rep, _ = scope.measure(a, SR, notes=notes, part=True)
    near = [r for r in rep["resonances"] if abs(r["hz"] - 1469) < 40]
    assert near and "partial" in near[0].get("music", "")


def test_mix_names_the_carrier_and_uses_its_notes():
    """In a mix, a peak is credited to the stem with the most energy there and judged by that stem's notes."""
    n = SR * 12
    pad = stereo_pink() * 0.5
    t = np.arange(n) / SR
    ring = np.stack([0.05 * np.sin(2 * np.pi * 2210 * t)] * 2).astype(np.float32)
    mix = pad + ring
    other = [(0.0, 4.0, 60), (4.0, 8.0, 64), (8.0, 12.0, 67)]
    stems = {"Pad": (pad, other, False), "Snare": (ring, [], True)}
    rep, _ = scope.measure(mix, SR, notes=other, stems=stems)
    near = [r for r in rep["resonances"] if abs(r["hz"] - 2210) < 40]
    assert near and near[0]["track"] == "Snare"
    assert any("resonance at" in w and "'Snare'" in w and "drum's ring" in w for w in rep["warnings"])


def test_loudness_and_psr():
    a = stereo_pink()
    rep, _ = scope.measure(a, SR)
    lo = rep["loudness"]
    assert lo["integrated_lufs"] is not None and lo["true_peak_dbtp"] <= 0
    assert lo["short_term_max_lufs"] >= lo["integrated_lufs"] - 1
    assert lo["loudness_range_lu"] < 3  # steady noise
    # hard clipping squashes the peaks down to the body: PSR falls
    sq = np.clip(a * 20, -0.3, 0.3)
    lo2 = scope.measure(sq, SR)[0]["loudness"]
    assert lo2["psr_median_lu"] < lo["psr_median_lu"] - 3
    assert any(w.startswith("squashed") for w in scope.measure(sq, SR)[0]["warnings"])


def test_png(tmp_path):
    a = stereo_pink(6)
    rep, curves = scope.measure(a, SR)
    out = scope.scope_png(a, SR, rep, curves, tmp_path / "s.png", "test", [(0.0, "1"), (2.0, "2")])
    assert (tmp_path / "s.png").stat().st_size > 10000


def test_a_split_kit_is_judged_as_drums_and_whole(tmp_path):
    """The pieces of a split kit are drums with no notes of their own; the kit's name means all of them, and the
    group bus is not blamed for what one piece does."""
    from tunetrack import api, engine, listening
    api.project_new("Kit", folder=str(tmp_path / "kit"), tempo=120, key="D minor")
    kit = api.track_add("Kit", "kit:909")
    api.track_add("Pad", "synth:pad")
    api.drums("Kit", {"kick": "x...x...x...x...", "snare": "....x.......x..."}, bars=2)
    api.write("Pad", "D4:w F4")
    p = api.load(None)
    t = next(x for x in p.tracks if x.kind == "midi" and x.name.startswith("Kit"))
    outs = engine.outputs_of(p, t)
    assert outs, kit
    r = engine.Renderer(p)
    r.run()
    stems = listening.scope_stems(p, r.post, 0, r.master.shape[1])
    assert "Pad" in stems and not stems["Pad"][2] and stems["Pad"][1]
    pieces = [n for n in stems if n != "Pad"]
    assert pieces and all(stems[n][2] and not stems[n][1] for n in pieces)
    assert not any(n.endswith("(bus)") for n in stems)
    whole = api.scope(target=t.name, images=False)
    assert whole["loudness"]["integrated_lufs"] is not None
    bus = next(x for x in p.tracks if x.kind == "bus")
    assert listening.scope_part(p, bus) == ([], True)


def test_a_file_without_a_project_leaves_its_folder_alone(tmp_path, monkeypatch):
    import soundfile as sf

    from tunetrack import api, config
    monkeypatch.setattr(config, "HOME", tmp_path / "home")
    monkeypatch.setattr(api, "_state", dict)
    theirs = tmp_path / "theirs"
    theirs.mkdir()
    sf.write(theirs / "ref.wav", stereo_pink(4).T, SR)
    rep = api.scope(target=str(theirs / "ref.wav"))
    assert rep["target"] == "ref.wav" and rep["png"].startswith(str(tmp_path / "home"))
    assert [f.name for f in theirs.iterdir()] == ["ref.wav"]


def test_a_part_gets_no_advice_meant_for_a_mix():
    """Drum hits far above their body, over the ceiling: normal for a part, a fault only in the mix."""
    a = stereo_pink() * 0.02
    a[:, ::SR // 2] = 1.2
    assert any(w.startswith("very peaky") for w in scope.measure(a, SR)[0]["warnings"])
    rep, _ = scope.measure(a, SR, drums=True, part=True)
    assert rep["loudness"]["psr_median_lu"] > 16
    assert not any(w.startswith(("very peaky", "true peak", "squashed")) for w in rep["warnings"])
