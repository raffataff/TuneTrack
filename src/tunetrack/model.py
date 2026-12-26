"""Project data model. Every position is in beats (quarter notes) from the song start unless noted.

A project lives in a folder:
    project.json   the document below
    audio/         imported audio files
    cache/         per-track render cache
    renders/       exported mixes, stems, loops
    history/       undo snapshots
"""
from __future__ import annotations

import bisect
import json
import os
import re
import shutil
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA = 1
HISTORY_LIMIT = 100


def _r(x: float) -> float:
    """Round for tidy JSON without losing musical precision (triplets survive)."""
    return round(float(x), 6)


@dataclass
class Note:
    pitch: int
    start: float  # beats, relative to the clip start
    dur: float
    vel: int = 90

    @property
    def end(self) -> float:
        return self.start + self.dur

    def to_json(self) -> list:
        return [int(self.pitch), _r(self.start), _r(self.dur), int(self.vel)]

    @classmethod
    def from_json(cls, a) -> "Note":
        if isinstance(a, dict):
            return cls(int(a["pitch"]), float(a["start"]), float(a["dur"]), int(a.get("vel", 90)))
        return cls(int(a[0]), float(a[1]), float(a[2]), int(a[3]) if len(a) > 3 else 90)


@dataclass
class Clip:
    id: str
    kind: str = "midi"  # midi | audio
    name: str = ""
    start: float = 0.0
    length: float = 4.0
    muted: bool = False
    color: str | None = None
    # which recording pass this is on its track (tracking.py): passes share a stretch of time and one is heard
    lane: int = 0
    # which recording and which time round the loop a pass came from, "<stamp>/<round>" (tracks recorded together
    # share the stamp); None on clips that were not recorded, or recorded before passes said so
    rec: str | None = None
    # midi
    notes: list[Note] = field(default_factory=list)
    cc: dict[str, list[list[float]]] = field(default_factory=dict)  # "1": [[beat, 0..127]], "bend": [[beat, -1..1]]
    # audio
    file: str | None = None  # relative to the project folder
    offset: float = 0.0  # seconds into the file
    gain_db: float = 0.0
    fade_in: float = 0.0  # seconds
    fade_out: float = 0.0
    bpm: float | None = None  # the tempo the audio was played at: set = it follows the project's tempo, pitch kept
    pitch: float = 0.0  # transpose in semitones (length kept)
    # hit (warp) markers: [[file second, beat in the clip], ...], the audio stretched between them (warp.py)
    warp: list[list[float]] = field(default_factory=list)

    @property
    def end(self) -> float:
        return self.start + self.length

    def sort(self) -> None:
        self.notes.sort(key=lambda n: (n.start, n.pitch))
        for pts in self.cc.values():
            pts.sort(key=lambda p: p[0])

    def to_json(self) -> dict:
        d: dict = {"id": self.id, "kind": self.kind, "name": self.name, "start": _r(self.start), "length": _r(self.length)}
        if self.muted:
            d["muted"] = True
        if self.color:
            d["color"] = self.color
        if self.lane:
            d["lane"] = int(self.lane)
        if self.rec:
            d["rec"] = self.rec
        if self.kind == "midi":
            self.sort()
            d["notes"] = [n.to_json() for n in self.notes]
            if self.cc:
                d["cc"] = {k: [[_r(b), _r(v)] for b, v in pts] for k, pts in self.cc.items()}
        else:
            d.update(file=self.file, offset=_r(self.offset), gain_db=_r(self.gain_db),
                     fade_in=_r(self.fade_in), fade_out=_r(self.fade_out))
            if self.bpm:
                d["bpm"] = _r(self.bpm)
            if self.pitch:
                d["pitch"] = _r(self.pitch)
            if self.warp:
                d["warp"] = [[_r(s), _r(b)] for s, b in self.warp]
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Clip":
        c = cls(id=d["id"], kind=d.get("kind", "midi"), name=d.get("name", ""), start=float(d.get("start", 0)),
                length=float(d.get("length", 4)), muted=bool(d.get("muted", False)), color=d.get("color"),
                lane=int(d.get("lane") or 0), rec=d.get("rec") or None)
        c.notes = [Note.from_json(n) for n in d.get("notes", [])]
        c.cc = {str(k): [[float(b), float(v)] for b, v in pts] for k, pts in d.get("cc", {}).items()}
        c.file = d.get("file")
        c.offset = float(d.get("offset", 0))
        c.gain_db = float(d.get("gain_db", 0))
        c.fade_in = float(d.get("fade_in", 0))
        c.fade_out = float(d.get("fade_out", 0))
        c.bpm = float(d["bpm"]) if d.get("bpm") else None
        c.pitch = float(d.get("pitch", 0))
        c.warp = [[float(s), float(b)] for s, b in d.get("warp") or []]
        return c


@dataclass
class Device:
    """An instrument or an effect.

    type: "vst3"    name = plugin name from the registry, optional patch = saved state from the library
          "synth"   name = built-in synth preset (see synths.py)
          "sfz"     name = path to an .sfz file (native sampler)
          "kit"     name = a drum kit (drumbook.py), params = the pieces swapped and turned (drumkits.py)
          "drum"    name = one drum sound, played over the keyboard
          "builtin" name = built-in effect (eq, compressor, reverb ... in synths.py; sweep, orbit, throat ... in inserts.py)
    params: name -> value. For vst3, values are normalised 0..1 or a display string ("-12 dB") matched to the plugin.
    sidechain: id of the (non-bus) track whose pre-fader audio feeds this effect's sidechain input (effects only).
    engine: for builtin eq only - what it runs on ("builtin", "ssl", "nova"; see eqmap.py). None = the project's.
    automation: param name -> [[beat, value], ...], straight lines between points. Values as in params (a vst3
        parameter takes 0..1 or the text it shows). An automated parameter ignores its entry in params.
    state: for vst3, the plugin's own saved state for this device (a file under the session folder, relative to
        it): what was set in its window. It loads in place of the patch's state; params still apply on top.
    """
    type: str
    name: str
    patch: str | None = None
    params: dict = field(default_factory=dict)
    bypass: bool = False
    sidechain: str | None = None
    engine: str | None = None
    automation: dict[str, list[list]] = field(default_factory=dict)
    state: str | None = None

    def to_json(self) -> dict:
        d: dict = {"type": self.type, "name": self.name}
        if self.patch:
            d["patch"] = self.patch
        if self.params:
            d["params"] = self.params
        if self.bypass:
            d["bypass"] = True
        if self.sidechain:
            d["sidechain"] = self.sidechain
        if self.engine:
            d["engine"] = self.engine
        if self.state:
            d["state"] = self.state
        if self.automation:
            d["automation"] = {k: [[_r(b), v if isinstance(v, str) else _r(v)] for b, v in sorted(pts, key=lambda q: q[0])]
                               for k, pts in self.automation.items() if pts}
        return d

    @classmethod
    def from_json(cls, d: dict | None) -> "Device | None":
        if not d:
            return None
        return cls(type=d["type"], name=d["name"], patch=d.get("patch"), params=dict(d.get("params", {})),
                   bypass=bool(d.get("bypass", False)), sidechain=d.get("sidechain") or None,
                   engine=d.get("engine") or None, state=d.get("state") or None,
                   automation={str(k): [[float(b), v if isinstance(v, str) else float(v)] for b, v in pts]
                               for k, pts in (d.get("automation") or {}).items()})

    @property
    def is_drum_kit(self) -> bool:
        """A built-in kit (a sampled or MODO one says so in its patch)."""
        return self.type == "kit" or (self.type == "synth" and self.name == "drums")

    def label(self) -> str:
        if self.type == "kit":
            return f"kit:{self.params.get('title') or self.name}"
        if self.type == "sfz":
            return f"sfz:{Path(self.name).stem}"
        if self.engine:
            return f"{self.name}:{self.engine}"
        return f"{self.name} [{self.patch}]" if self.patch else f"{self.type}:{self.name}"


@dataclass
class Track:
    id: str
    name: str
    kind: str = "midi"  # midi | audio | bus | output
    instrument: Device | None = None
    clips: list[Clip] = field(default_factory=list)
    fx: list[Device] = field(default_factory=list)
    volume_db: float = 0.0
    pan: float = 0.0  # -1 (left) .. 1 (right)
    mute: bool = False
    solo: bool = False
    output: str = "master"  # "master" or a bus track id
    sends: list[dict] = field(default_factory=list)  # {"to": bus_id, "db": -12 [, "pre": True]} (pre: before the fader)
    solo_safe: bool = False  # keeps playing while other tracks are soloed
    group: str | None = None  # the console's fader group, "A".."H": level, mute and solo move together there
    automation: dict[str, list[list[float]]] = field(default_factory=dict)  # "volume_db"/"pan": [[beat, value]]
    layer: str | None = None  # adaptive-music layer tag for layered stem exports
    role: str | None = None  # instrument family for range checks, e.g. "violin", "cello", "bass"
    color: str | None = None
    input: list[int] | None = None  # audio: the interface inputs it records, from 1 ([1] mono, [1, 2] a stereo pair)
    # output: the track whose instrument feeds it, which of its outputs (1 = Out 3-4) and what plays there:
    # {"track": id, "bus": 1, "group": "Kick"} (a drum kit split into its pieces: modo.SPLIT_GROUPS, drumkits.GROUPS)
    feed: dict | None = None

    def to_json(self) -> dict:
        d: dict = {"id": self.id, "name": self.name, "kind": self.kind}
        if self.instrument:
            d["instrument"] = self.instrument.to_json()
        d["volume_db"] = _r(self.volume_db)
        d["pan"] = _r(self.pan)
        for k in ("mute", "solo", "solo_safe"):
            if getattr(self, k):
                d[k] = True
        if self.output != "master":
            d["output"] = self.output
        if self.sends:
            d["sends"] = self.sends
        if self.fx:
            d["fx"] = [f.to_json() for f in self.fx]
        if self.automation:
            d["automation"] = {k: [[_r(b), _r(v)] for b, v in sorted(pts)] for k, pts in self.automation.items()}
        for k in ("layer", "role", "color", "input", "feed", "group"):
            if getattr(self, k):
                d[k] = getattr(self, k)
        d["clips"] = [c.to_json() for c in sorted(self.clips, key=lambda c: c.start)]
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Track":
        return cls(id=d["id"], name=d["name"], kind=d.get("kind", "midi"),
                   instrument=Device.from_json(d.get("instrument")),
                   clips=[Clip.from_json(c) for c in d.get("clips", [])],
                   fx=[Device.from_json(f) for f in d.get("fx", [])],
                   volume_db=float(d.get("volume_db", 0)), pan=float(d.get("pan", 0)),
                   mute=bool(d.get("mute", False)), solo=bool(d.get("solo", False)),
                   solo_safe=bool(d.get("solo_safe", False)), group=d.get("group") or None,
                   output=d.get("output", "master"), sends=list(d.get("sends", [])),
                   automation={k: [list(p) for p in v] for k, v in d.get("automation", {}).items()},
                   layer=d.get("layer"), role=d.get("role"), color=d.get("color"),
                   input=[int(c) for c in d["input"]] if d.get("input") else None,
                   feed=dict(d["feed"]) if d.get("feed") else None)

    @property
    def end(self) -> float:
        return max((c.end for c in self.clips), default=0.0)


class TempoMap:
    """Beats <-> seconds with step tempo changes."""

    def __init__(self, tempo: float, changes: list[list[float]] | None = None):
        pts = {0.0: float(tempo)}
        for b, bpm in changes or []:
            pts[float(b)] = float(bpm)
        self.beats = sorted(pts)
        self.bpms = [pts[b] for b in self.beats]
        self.secs = [0.0]
        for i in range(1, len(self.beats)):
            self.secs.append(self.secs[-1] + (self.beats[i] - self.beats[i - 1]) * 60.0 / self.bpms[i - 1])

    def sec(self, beat: float) -> float:
        i = max(0, bisect.bisect_right(self.beats, beat) - 1)
        return self.secs[i] + (beat - self.beats[i]) * 60.0 / self.bpms[i]

    def beat(self, sec: float) -> float:
        i = max(0, bisect.bisect_right(self.secs, sec) - 1)
        return self.beats[i] + (sec - self.secs[i]) * self.bpms[i] / 60.0

    def bpm_at(self, beat: float) -> float:
        return self.bpms[max(0, bisect.bisect_right(self.beats, beat) - 1)]


TAIL = 30.0  # default longest one-shot tail in seconds (engine cuts it 1 s after the sound has died away)


def _tail(v) -> float:
    """A saved tail. 4.0 was the old fixed default that cut long reverbs: saved projects carry it, so it is read as
    the new default; any other value was set on purpose and is kept."""
    return TAIL if v is None or float(v) == 4.0 else float(v)


@dataclass
class Project:
    name: str
    tempo: float = 120.0
    time_sig: list[int] = field(default_factory=lambda: [4, 4])
    key: str = "C major"
    sample_rate: int = 48000
    brief: dict = field(default_factory=dict)
    tracks: list[Track] = field(default_factory=list)
    master: dict = field(default_factory=lambda: {"volume_db": 0.0, "fx": [], "target_lufs": -16.0, "ceiling_db": -1.0})
    markers: list[dict] = field(default_factory=list)  # {"at": beat, "name": "Chorus"}
    # one harmonic timeline: {"at": beat, "len": beats, "chord": "Am7" | "iv" [, "key": "F major"]}; see harmony.py
    chord_track: list[dict] = field(default_factory=list)
    loop: dict | None = None  # {"start": beat, "end": beat}
    length: float | None = None  # explicit song end in beats
    tail: float = TAIL  # the longest a one-shot rings past the end; the render stops once it is silent
    tempo_changes: list[list[float]] = field(default_factory=list)
    eq_engine: str = "builtin"  # what builtin:eq inserts run on: builtin | ssl | nova (see eqmap.py)
    # the video the music is written to (picture.py): {"file", "start": song seconds of its first frame, "duration",
    # "fps", "size", "codec", "audio", "tc", "proxy"}
    picture: dict | None = None
    # hit points: moments of the picture the music should mark. {"t": picture seconds, "name" [, "soft": True]}
    hits: list[dict] = field(default_factory=list)
    punch: dict | None = None  # auto-punch range for recording: {"start": beat, "end": beat}
    # the console's stored mixes (mixdesk.py): {"A".."H": {"name", "tracks": {id: strip}, "master": {...}}}
    scenes: dict[str, dict] = field(default_factory=dict)
    next_id: int = 1
    rev: int = 0  # bumped on every save; lets editors detect that someone else changed the project
    path: Path | None = None  # project folder (not serialised)

    # ---- time helpers -------------------------------------------------
    @property
    def beats_per_bar(self) -> float:
        return self.time_sig[0] * 4.0 / self.time_sig[1]

    def tempo_map(self) -> TempoMap:
        return TempoMap(self.tempo, self.tempo_changes)

    def pos(self, value) -> float:
        """Parse a position: number = beats; "5" / "5:1" / "5:2.5" = bar:beat (1-based); "bar 5" too."""
        if value is None:
            return 0.0
        if isinstance(value, (int, float)):
            return float(value)
        s = str(value).strip().lower().replace("bar", "").strip()
        m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:[:|](\d+(?:\.\d+)?))?", s)
        if not m:
            raise ValueError(f"Can't parse position {value!r}; use beats (e.g. 16) or 'bar:beat' (e.g. '5:1')")
        bar = float(m.group(1))
        beat = float(m.group(2)) if m.group(2) else 1.0
        bpb = self.beats_per_bar
        # "1:5" in 6/8 used to land on 2:2 without a word. A beat on the next bar line is a rounding of it: allowed.
        if m.group(2) and (beat < 1 or beat > bpb + 1 + 1e-3):
            last = f"{bpb + 0.5:g}" if bpb % 1 == 0 else f"{bpb + 1 - 0.25:g}"
            raise ValueError(f"{value!r}: {self.time_sig[0]}/{self.time_sig[1]} has {bpb:g} beats per bar "
                             f"(quarter notes): {int(bar)}:1-{int(bar)}:{last}")
        return (bar - 1) * bpb + (beat - 1)

    def dur(self, value) -> float:
        """Parse a length: number = beats; "2 bars"/"2b" = bars."""
        if isinstance(value, (int, float)):
            return float(value)
        s = str(value).strip().lower()
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(bars?|b)?", s)
        if not m:
            raise ValueError(f"Can't parse length {value!r}; use beats (8) or bars ('2 bars')")
        n = float(m.group(1))
        return n * self.beats_per_bar if m.group(2) else n

    def fmt_pos(self, beat: float) -> str:
        bar = int(beat // self.beats_per_bar) + 1
        b = beat - (bar - 1) * self.beats_per_bar + 1
        return f"{bar}:{b:g}"

    @property
    def end(self) -> float:
        if self.length:
            return self.length
        e = max((t.end for t in self.tracks), default=0.0)
        if self.loop:
            e = max(e, self.loop["end"])
        return e

    # ---- lookup -------------------------------------------------------
    def new_id(self, prefix: str) -> str:
        i = self.next_id
        self.next_id += 1
        return f"{prefix}{i}"

    def track(self, ref: str) -> Track:
        ref_l = str(ref).strip().lower()
        for t in self.tracks:
            if t.id == ref or t.name.lower() == ref_l:
                return t
        # "t1 Pad", "t1:Pad", "t1 (Pad)": the id with the name beside it, as listings and task texts write it
        m = re.match(r"(t\d+)\b[\s:(\-]+(.*?)\)?$", ref_l)
        if m:
            for t in self.tracks:
                if t.id == m.group(1) and (not m.group(2) or m.group(2) in t.name.lower()):
                    return t
        matches = [t for t in self.tracks if ref_l in t.name.lower()]
        if len(matches) == 1:
            return matches[0]
        names = ", ".join(f"{t.id}:{t.name}" for t in self.tracks)
        raise KeyError(f"No track {ref!r}. Tracks: {names or 'none'}")

    def clip(self, ref: str) -> tuple[Track, Clip]:
        for t in self.tracks:
            for c in t.clips:
                if c.id == ref:
                    return t, c
        for t in self.tracks:
            for c in t.clips:
                if c.name and c.name.lower() == str(ref).lower():
                    return t, c
        raise KeyError(f"No clip {ref!r}")

    # ---- io -------------------------------------------------------------
    def to_json(self) -> dict:
        return {
            "tunetrack": SCHEMA, "name": self.name, "brief": self.brief,
            "tempo": _r(self.tempo), "tempo_changes": self.tempo_changes, "time_sig": self.time_sig,
            "key": self.key, "sample_rate": self.sample_rate, "length": self.length, "loop": self.loop,
            "tail": self.tail, "markers": sorted(self.markers, key=lambda m: m["at"]),
            "chord_track": sorted(self.chord_track, key=lambda e: e["at"]),
            "master": {**self.master, "fx": [f.to_json() if isinstance(f, Device) else f for f in self.master.get("fx", [])]},
            **({"eq_engine": self.eq_engine} if self.eq_engine != "builtin" else {}),
            **({"picture": self.picture} if self.picture else {}),
            **({"hits": sorted(self.hits, key=lambda h: h["t"])} if self.hits else {}),
            **({"punch": self.punch} if self.punch else {}),
            **({"scenes": self.scenes} if self.scenes else {}),
            "next_id": self.next_id, "rev": self.rev,
            "tracks": [t.to_json() for t in self.tracks],
        }

    @classmethod
    def from_json(cls, d: dict, path: Path | None = None) -> "Project":
        p = cls(name=d.get("name", "Untitled"), tempo=float(d.get("tempo", 120)),
                time_sig=list(d.get("time_sig", [4, 4])), key=d.get("key", "C major"),
                sample_rate=int(d.get("sample_rate", 48000)), brief=dict(d.get("brief", {})),
                tracks=[Track.from_json(t) for t in d.get("tracks", [])],
                markers=list(d.get("markers", [])), chord_track=[dict(e) for e in d.get("chord_track") or []],
                loop=d.get("loop"), length=d.get("length"),
                tail=_tail(d.get("tail")), tempo_changes=list(d.get("tempo_changes", [])),
                eq_engine=d.get("eq_engine") or "builtin",
                picture=dict(d["picture"]) if d.get("picture") else None, hits=[dict(h) for h in d.get("hits") or []],
                punch=dict(d["punch"]) if d.get("punch") else None, scenes=dict(d.get("scenes") or {}),
                next_id=int(d.get("next_id", 1)), rev=int(d.get("rev", 0)), path=path)
        m = dict(d.get("master", {}))
        p.master = {"volume_db": 0.0, "target_lufs": -16.0, "ceiling_db": -1.0, **m,
                    "fx": [Device.from_json(f) for f in m.get("fx", [])]}
        return p

    @property
    def file(self) -> Path:
        assert self.path is not None, "project has no folder"
        return self.path / "project.json"

    @property
    def root(self) -> Path:
        """Where this project's audio files and render cache live: its own folder, or its session's for a take."""
        assert self.path is not None, "project has no folder"
        return session_root(self.path)

    @classmethod
    def load(cls, path: str | Path) -> "Project":
        path = Path(path)
        if path.is_file():
            path = path.parent
        f = path / "project.json"
        if not f.exists():
            raise FileNotFoundError(f"No TuneTrack project at {path}")
        return cls.from_json(json.loads(f.read_text(encoding="utf-8")), path=path)

    def save(self, snapshot: bool = True) -> None:
        assert self.path is not None
        self.path.mkdir(parents=True, exist_ok=True)
        take = session_root(self.path) != self.path
        for sub in ("renders", "history") if take else ("audio", "cache", "renders", "history"):
            (self.path / sub).mkdir(exist_ok=True)
        with project_lock(self.path):
            if snapshot and self.file.exists():
                _push_history(self.path)
            self.rev = max(self.rev, read_rev(self.path)) + 1
            _atomic_write(self.file, json.dumps(self.to_json(), indent=1))


def session_root(path: Path) -> Path:
    """The session folder a project folder belongs to. A take (<session>/takes/<id>/, see takes.py) is a working
    copy of a session's project.json: it reads the session's audio files and shares its render cache."""
    path = Path(path)
    if path.parent.name == "takes" and (path.parent.parent / "project.json").exists():
        return path.parent.parent
    return path


def read_rev(path: Path) -> int:
    f = Path(path) / "project.json"
    try:
        return int(json.loads(f.read_text(encoding="utf-8")).get("rev", 0))
    except (OSError, ValueError, AttributeError):
        return 0


def _atomic_write(file: Path, text: str) -> None:
    tmp = file.with_name(f"{file.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    for i in range(50):
        try:
            tmp.replace(file)
            return
        except PermissionError:  # Windows: a reader has the file open for a moment
            time.sleep(0.02 * (i + 1) if i < 10 else 0.2)
    tmp.replace(file)


# ---- cross-process project lock ---------------------------------------------
# The MCP server, the CLI and the web editor are separate processes that all edit project.json. Every
# read-modify-write holds this lock so one editor can't overwrite another's change made in between.

_held = threading.local()
_thread_locks: dict[str, threading.RLock] = {}
_thread_locks_guard = threading.Lock()


class LockTimeout(TimeoutError):
    pass


@contextmanager
def project_lock(path: Path, timeout: float = 60.0):
    key = str(Path(path).resolve()).lower()
    depth = getattr(_held, "depth", {})
    _held.depth = depth
    if depth.get(key):
        depth[key] += 1
        try:
            yield
        finally:
            depth[key] -= 1
        return
    with _thread_locks_guard:
        tl = _thread_locks.setdefault(key, threading.RLock())
    if not tl.acquire(timeout=timeout):
        raise LockTimeout(f"Project {path} is busy (another edit is in progress)")
    try:
        Path(path).mkdir(parents=True, exist_ok=True)
        fh = open(Path(path) / ".lock", "a+b")  # noqa: SIM115 - held for the duration of the lock
        try:
            _os_lock(fh, timeout, path)
            depth[key] = 1
            try:
                yield
            finally:
                depth.pop(key, None)
                _os_unlock(fh)
        finally:
            fh.close()
    finally:
        tl.release()


@contextmanager
def file_lock(file: Path, timeout: float = 60.0):
    """Cross-process lock on one file (created if missing). Not re-entrant."""
    Path(file).parent.mkdir(parents=True, exist_ok=True)
    fh = open(file, "a+b")  # noqa: SIM115 - held for the duration of the lock
    try:
        _os_lock(fh, timeout, file)
        try:
            yield
        finally:
            _os_unlock(fh)
    finally:
        fh.close()


def _os_lock(fh, timeout: float, path) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            if time.monotonic() > deadline:
                raise LockTimeout(f"{path} is busy (another process holds its lock)") from None
            time.sleep(0.02)


def _os_unlock(fh) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


# ---- undo / redo: snapshots of project.json --------------------------------

def _hist(path: Path) -> tuple[Path, Path]:
    h = path / "history"
    (h / "redo").mkdir(parents=True, exist_ok=True)
    return h, h / "redo"


def _push_history(path: Path) -> None:
    h, redo = _hist(path)
    shutil.copy2(path / "project.json", h / f"{time.time_ns()}.json")
    for f in redo.glob("*.json"):
        f.unlink()
    snaps = sorted(h.glob("*.json"))
    for f in snaps[:-HISTORY_LIMIT]:
        f.unlink()


def undo(path: Path) -> bool:
    with project_lock(path):
        return _undo(path)


def redo(path: Path) -> bool:
    with project_lock(path):
        return _redo(path)


def _restore(snap: Path, path: Path) -> None:
    """Put a snapshot back as project.json, keeping the revision counter moving forward."""
    try:
        d = json.loads(snap.read_text(encoding="utf-8"))
        d["rev"] = read_rev(path) + 1
        _atomic_write(path / "project.json", json.dumps(d, indent=1))
        snap.unlink()
    except (OSError, ValueError):
        snap.replace(path / "project.json")


def _undo(path: Path) -> bool:
    h, redo = _hist(path)
    snaps = sorted(h.glob("*.json"))
    if not snaps:
        return False
    shutil.copy2(path / "project.json", redo / f"{time.time_ns()}.json")
    _restore(snaps[-1], path)
    return True


def _redo(path: Path) -> bool:
    h, rd = _hist(path)
    snaps = sorted(rd.glob("*.json"))
    if not snaps:
        return False
    shutil.copy2(path / "project.json", h / f"{time.time_ns()}.json")
    _restore(snaps[-1], path)
    return True
