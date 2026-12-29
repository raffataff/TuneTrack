"""Every TuneTrack operation, shared by the MCP server, the CLI and the web UI.

Functions take plain JSON-able arguments and return JSON-able dicts. Each mutating call loads the project from
disk, changes it, and saves it (with an undo snapshot), so the UI and agents never overwrite each other's edits.
Positions accept beats (16) or "bar:beat" strings ("5:1" = bar 5, beat 1). Lengths accept beats or "2 bars".
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from . import analysis, config, drumkits, edit, engine, eqmap, generators, notation, plugins, synths, theory, tracking
from . import clipedit, cues, drumbook, mixdesk, phrasing, warp
from . import harmony as harm
from . import picture as pic
from . import reference as refs
from .model import Clip, Device, Note, Project, Track, project_lock, redo as _redo, session_root, undo as _undo

STATE_FILE = config.HOME / "state.json"


# ---- current project ---------------------------------------------------------------------------------------

def _state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def _set_current(path: Path) -> None:
    set_default_project(None)  # opening a project leaves whatever take this process was working in
    config.HOME.mkdir(parents=True, exist_ok=True)
    st = _state()
    st["current"] = str(path)
    recent = [r for r in st.get("recent", []) if r != str(path)]
    st["recent"] = [str(path)] + recent[:19]
    STATE_FILE.write_text(json.dumps(st, indent=1), encoding="utf-8")


# This process's own default project. A crew agent's tools work in its take (takes.py) without passing project=
# on every call, and without moving the editor's "current project" under the user.
_default_project: Path | None = Path(os.environ["TUNETRACK_PROJECT"]) if os.environ.get("TUNETRACK_PROJECT") else None


def set_default_project(path: str | Path | None) -> None:
    global _default_project
    _default_project = Path(path).resolve() if path else None


def _path(project: str | None) -> Path:
    if isinstance(project, str) and project.strip().lower() in ("none", "null", ""):
        project = None  # agents write project="none" when they mean "the one I am working in"
    if not project and _default_project:
        if not (_default_project / "project.json").exists():
            raise FileNotFoundError(f"No TuneTrack project at {_default_project}")
        return _default_project
    if project:
        p = Path(project)
        explicit = False
        if not p.exists() and not p.is_absolute() and _default_project:
            # a crew agent naming a take of its own session: "tk2", "takes/tk2"
            root = session_root(_default_project)
            take = root / "takes" / Path(str(project).strip().lower()).name
            if (take / "project.json").exists():
                p = take
            elif str(project).strip().lower() in ("session", "."):
                p, explicit = root, True
        if not p.exists() and not p.is_absolute():
            cand = config.PROJECTS_DIR / project
            if cand.exists():
                p = cand
            else:
                cand = config.PROJECTS_DIR / plugins.slug(project)
                if cand.exists():
                    p = cand
        # absolute, so worker processes (which run in another folder) find the project's cache files
        p = (p.parent if p.is_file() else p).resolve()
        if _default_project and not explicit and p == session_root(_default_project) != _default_project:
            # Tools that point at a take, called with the take's own session by name or path (seen live: a Mix agent
            # passed project="shop-loop" on every call): that is the project the caller means, not a way past its
            # take. Its edits went to the session unheard, the take stayed empty and was put away. "session" (or
            # take_use("session") first) still reaches the session itself.
            return _default_project
        return p
    cur = _state().get("current")
    if not cur:
        raise RuntimeError("No project open. Use project_new or project_open first.")
    return Path(cur)


def load(project: str | None = None) -> Project:
    return Project.load(_path(project))


class ConflictError(RuntimeError):
    """The project changed since the caller last read it; the edit was not applied."""


# Set by the web editor per request: the project revision its edit was based on (None = don't check).
expected_rev: contextvars.ContextVar[int | None] = contextvars.ContextVar("expected_rev", default=None)


class _Edit:
    """with _Edit(project) as p: ...  -> locks the project, loads, yields, saves with an undo snapshot.

    The lock is held from load to save, so concurrent editors (MCP server, web UI, CLI) are serialised and
    never overwrite each other's changes."""

    def __init__(self, project: str | None):
        self.path = _path(project)
        self._lock = project_lock(self.path)

    def __enter__(self) -> Project:
        self._lock.__enter__()
        try:
            self.p = load(str(self.path))
            want = expected_rev.get()
            if want is not None and int(want) != self.p.rev:
                raise ConflictError(f"The project changed since you loaded it (revision {want} -> {self.p.rev}); "
                                    f"reload and try again")
        except BaseException:
            self._lock.__exit__(None, None, None)
            raise
        return self.p

    def __exit__(self, exc_type, *_):
        try:
            if exc_type is None:
                self.p.save()
        finally:
            self._lock.__exit__(None, None, None)
        return False


# ---- parsing helpers ------------------------------------------------------------------------------------------

def parse_device(spec, instrument: bool = True) -> Device | None:
    """'synth:pad' | 'kit:<drum kit>' | 'drum:<sound>' | 'patch:<id>' | 'vst3:<plugin>' | 'sfz:<path>' | 'preset:<as sounds() gives it>' (saved as a patch) | 'builtin:reverb' | 'eq:ssl' | dict | None."""
    if spec in (None, "", "none"):
        return None
    if isinstance(spec, Device):
        return spec
    if isinstance(spec, dict):
        d = dict(spec)
        if d.get("type") == "patch" or ("patch" in d and "type" not in d):
            pid = d.get("patch") or d.get("name")
            meta = plugins.get_patch(pid)
            return Device("vst3", meta["plugin"], patch=pid, params=d.get("params", {}))
        if d.get("patch") and not d.get("name"):
            d["name"] = plugins.get_patch(d["patch"])["plugin"]
        if d.get("type") == "eq":  # {"type": "eq", "engine": "ssl", "params": {...}}
            d.update(type="builtin", name="eq")
        if d.get("engine"):
            if (d.get("type"), d.get("name")) != ("builtin", "eq"):
                raise ValueError("engine applies only to the EQ (builtin:eq): ssl, nova or builtin")
            d["engine"] = eqmap.engine_name(d["engine"])
        if d.get("type") in ("kit", "drum"):
            dev = parse_device(f"{d['type']}:{d['name']}")
            dev.params = drumkits.check_params({**dev.params, **d.get("params", {})}, keyboard=dev.type == "drum")
            return dev
        return Device.from_json(d)
    s = str(spec).strip()
    if ":" in s and not re.match(r"^[A-Za-z]:[\\/]", s):
        kind, name = s.split(":", 1)
        kind, name = kind.strip().lower(), name.strip()
    else:
        kind, name = ("sfz" if s.lower().endswith(".sfz") else ("synth" if s in synths.SYNTHS else
                      "builtin" if s in synths.FX and not instrument else "vst3")), s
    if kind == "patch":
        meta = plugins.get_patch(name)
        return Device("vst3", meta["plugin"], patch=name)
    if kind == "preset":
        from . import sounds
        meta = sounds.keep_preset(f"preset:{name}")
        return Device("vst3", meta["plugin"], patch=meta["id"])
    if kind in ("fx", "effect"):
        kind = "builtin"
    if kind == "eq" and not instrument:  # eq:ssl / eq:nova / eq:builtin - the EQ on a chosen engine
        return Device("builtin", "eq", engine=eqmap.engine_name(name))
    if (kind, name) == ("synth", "drums"):  # the old one-voice drum machine: songs that have it keep it, new tracks get a kit
        kind, name = "kit", drumbook.DEFAULT_KIT
    if kind == "kit":
        base, params = drumkits.expand(name)
        return Device("kit", base, params=params)
    if kind == "drum":
        return Device("drum", drumkits.sound_id(name))
    if kind not in ("synth", "sfz", "vst3", "builtin"):
        raise ValueError(f"Unknown device kind {kind!r}; use synth:, kit:, drum:, patch:, vst3:, sfz: or builtin:")
    if kind == "synth" and name not in synths.SYNTHS:
        raise KeyError(f"Unknown synth {name!r}. Built-in synths: {', '.join(synths.SYNTHS)}")
    if kind == "builtin" and name not in synths.FX:
        raise KeyError(f"Unknown built-in effect {name!r}. Effects: {', '.join(synths.FX)}")
    if kind == "vst3":
        name = plugins.resolve(name, "instrument" if instrument else None)["name"]
    return Device(kind, name)


def _pitch(v) -> int:
    return theory.note_number(v) if isinstance(v, str) else int(v)


def _key(p: Project, key: str | None) -> theory.Key:
    return theory.Key(key or p.key)


def _clip_for(p: Project, t: Track, start: float, end: float, name: str | None = None) -> Clip:
    """The clip covering [start, end) on a track - extended or created (bar-aligned) as needed."""
    bpb = p.beats_per_bar
    hits = [c for c in t.clips if c.kind == "midi" and c.start <= end + 1e-9 and c.end >= start - 1e-9]
    if hits:
        c = min(hits, key=lambda c: c.start)
        for other in hits[1:]:
            # merge clips the new range bridges
            for n in other.notes:
                n.start += other.start - c.start
                c.notes.append(n)
            for k, pts in other.cc.items():
                c.cc.setdefault(k, []).extend([[b + other.start - c.start, v] for b, v in pts])
            c.length = max(c.end, other.end) - c.start
            t.clips.remove(other)
        if start < c.start:
            shift = c.start - (start // bpb) * bpb
            for n in c.notes:
                n.start += shift
            for pts in c.cc.values():
                for pt in pts:
                    pt[0] += shift
            c.start -= shift
            c.length += shift
        if end > c.end:
            c.length = math.ceil((end - c.start) / bpb - 1e-9) * bpb
        if name:
            c.name = name
        return c
    s = (start // bpb) * bpb
    e = max(s + bpb, math.ceil(end / bpb - 1e-9) * bpb)
    c = Clip(id=p.new_id("c"), name=name or t.name, start=s, length=e - s)
    t.clips.append(c)
    return c


def _put_notes(p: Project, t: Track, notes: list[Note], at: float, length: float, mode: str,
               name: str | None = None) -> dict:
    """Place notes (positions relative to `at`) on a track. mode replace clears notes starting in the range first."""
    if t.kind != "midi":
        raise ValueError(f"Track '{t.name}' is a {t.kind} track; notes need a midi track")
    length = max(length, max((n.end for n in notes), default=0.0), 1e-3)
    c = _clip_for(p, t, at, at + length, name)
    if mode == "replace":
        # edges shifted by 1/24 beat so humanized notes go with the beat they belong to (an old downbeat note nudged
        # just before `at` is replaced too; the next range's downbeat nudged just before the end is kept)
        lo, hi = at - c.start - 1 / 24, at - c.start + length - 1 / 24
        c.notes = [n for n in c.notes if not (lo - 1e-9 <= n.start < hi - 1e-9)]
    elif mode != "merge":
        raise ValueError("mode must be 'replace' or 'merge'")
    for n in notes:
        c.notes.append(Note(n.pitch, n.start + at - c.start, n.dur, n.vel))
    edit.trim_overlaps(c.notes)
    c.sort()
    return {"track": t.name, "clip": c.id, "added": len(notes), "range": f"{p.fmt_pos(at)} - {p.fmt_pos(at + length)}"}


def _abs_notes(t: Track) -> list[tuple[Clip, Note]]:
    return [(c, n) for c in t.clips if c.kind == "midi" for n in c.notes]


def _fit_clip(p: Project, c: Clip, moved: list[Note] | None = None) -> None:
    """Grow a MIDI clip (bar-aligned) so the notes an edit moved are still played: the renderer skips notes that
    start past a clip's end. `moved` = the edited notes that were audible before the edit (default: all notes).
    Notes pushed before the song start are dropped."""
    bpb = p.beats_per_bar
    c.notes = [n for n in c.notes if c.start + n.start >= -1e-9]
    for n in c.notes:
        n.start = max(n.start, -c.start)
    keep = {id(n) for n in c.notes}
    moved = [n for n in (c.notes if moved is None else moved) if id(n) in keep]
    if not moved:
        return
    first = min(n.start for n in moved)
    if first < -1e-9:
        shift = c.start - max(0.0, math.floor((c.start + first) / bpb + 1e-9) * bpb)
        for n in c.notes:
            n.start += shift
        for pts in c.cc.values():
            for pt in pts:
                pt[0] += shift
        c.start -= shift
        c.length += shift
    last = max(n.start for n in moved) + 1e-3
    if last > c.length + 1e-9:
        c.length = math.ceil((c.start + last) / bpb - 1e-9) * bpb - c.start


def _note_key(notes) -> list:
    return sorted((int(n[0]), round(float(n[1]), 4), round(float(n[2]), 4), int(n[3])) for n in notes)


# ---- project ----------------------------------------------------------------------------------------------------

def project_new(name: str, folder: str | None = None, tempo: float = 120, key: str = "C major",
                time_sig: str = "4/4", brief: dict | None = None, overwrite: bool = False,
                eq_engine: str | None = None) -> dict:
    """eq_engine: what builtin:eq inserts run on (builtin | ssl | nova); defaults to config.json's "eq_engine"."""
    config.ensure_dirs()
    path = Path(folder) if folder else config.PROJECTS_DIR / plugins.slug(name)
    if (path / "project.json").exists() and not overwrite:
        raise FileExistsError(f"A project already exists at {path} (open it, or pass overwrite=true)")
    num, den = (int(x) for x in str(time_sig).split("/"))
    theory.Key(key)
    cfg = config.load_config()
    brief = dict(brief or {})
    brief.update({k: v for k, v in _brief_styles(brief).items() if v})
    p = Project(name=name, tempo=float(tempo), key=key, time_sig=[num, den], brief=brief, path=path,
                sample_rate=int(cfg.get("default_sample_rate", 48000)),
                eq_engine=eqmap.engine_name(eq_engine or cfg.get("eq_engine")))
    p.save(snapshot=False)
    _set_current(path)
    return {"project": str(path), "name": name, "eq_engine": p.eq_engine, **_eq_engine_notes(p.eq_engine)}


def _brief_styles(b: dict) -> dict:
    """Takes the genre style sheets (skill/styles) out of a brief's changes: style, and style2 to blend in. Each a
    known name, "none", or None to go by the genre's words."""
    from . import styles
    return {k: styles.check(b.pop(k)) for k in ("style", "style2") if k in b}


def _eq_engine_notes(eng: str) -> dict:
    if eng != "builtin" and not eqmap.plugin_entry(eng):
        return {"notes": [f"{eqmap.ENGINES[eng]} isn't in the plugin registry (install it or run plugins_scan): "
                          f"until it is, builtin:eq inserts use the built-in EQ"]}
    return {}


def project_open(path: str) -> dict:
    p = load(path)
    _set_current(p.path)
    return project_info(str(p.path))


def project_list() -> dict:
    st = _state()
    found = []
    if config.PROJECTS_DIR.exists():
        for f in sorted(config.PROJECTS_DIR.glob("*/project.json")):
            found.append(str(f.parent))
    recent = st.get("recent", [])
    return {"current": st.get("current"), "recent": recent, "projects_dir": found,
            "details": [_project_card(p) for p in dict.fromkeys([*recent, *found])]}


def _project_card(path: str) -> dict:
    """What the Projects screen shows for one folder: read straight from project.json, never loaded or migrated."""
    f = Path(path) / "project.json"
    card = {"path": path, "name": Path(path).name, "exists": f.is_file()}
    if not card["exists"]:
        return card
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return card
    sig = d.get("time_sig") or [4, 4]
    tracks = [t for t in d.get("tracks", []) if isinstance(t, dict)]
    card.update(name=d.get("name") or card["name"], tempo=d.get("tempo"), key=d.get("key"),
                time_sig=f"{sig[0]}/{sig[1]}" if isinstance(sig, list) and len(sig) == 2 else str(sig),
                brief=d.get("brief") or {}, tracks=sum(t.get("kind") != "bus" for t in tracks),
                modified=f.stat().st_mtime)
    return card


def project_info(project: str | None = None, clips: bool = True) -> dict:
    p = load(project)
    bpb = p.beats_per_bar
    tracks = []
    for t in p.tracks:
        d = {"id": t.id, "name": t.name, "kind": t.kind}
        if t.instrument:
            d["instrument"] = t.instrument.label()
            if t.instrument.params:
                d["instrument_params"] = t.instrument.params
            if t.instrument.automation:
                d["instrument_automation"] = sorted(t.instrument.automation)
        d["volume_db"] = t.volume_db
        if t.pan:
            d["pan"] = t.pan
        for k in ("mute", "solo"):
            if getattr(t, k):
                d[k] = True
        if t.output != "master":
            d["output"] = t.output
        if t.sends:
            d["sends"] = t.sends
        if t.fx:
            d["fx"] = [_fx_label(p, f) + (" (bypassed)" if f.bypass else "") for f in t.fx]
        if t.role:
            d["role"] = t.role
        if t.layer:
            d["layer"] = t.layer
        if t.automation:
            d["automation"] = {k: len(v) for k, v in t.automation.items()}
        if clips:
            d["clips"] = [{"id": c.id, "name": c.name, "start": p.fmt_pos(c.start), "bars": round(c.length / bpb, 3),
                           **({"notes": len(c.notes)} if c.kind == "midi" else {"file": c.file}),
                           **({"cc": list(c.cc)} if c.cc else {}), **({"muted": True} if c.muted else {}),
                           **({"pass": c.lane} if c.lane else {})}
                          for c in sorted(t.clips, key=lambda c: c.start)]
        tracks.append(d)
    return {
        "project": str(p.path), "name": p.name, "rev": p.rev, "brief": _brief_out(p), "tempo": p.tempo, "key": p.key,
        "time_sig": f"{p.time_sig[0]}/{p.time_sig[1]}", "length_bars": round(p.end / bpb, 2),
        "duration_s": round(p.tempo_map().sec(p.end), 1),
        "loop": {"start": p.fmt_pos(p.loop["start"]), "end": p.fmt_pos(p.loop["end"])} if p.loop else None,
        **({"punch": {"start": p.fmt_pos(p.punch["start"]), "end": p.fmt_pos(p.punch["end"])}} if p.punch else {}),
        "markers": [{"at": p.fmt_pos(m["at"]), "name": m["name"]} for m in sorted(p.markers, key=lambda m: m["at"])],
        **({"chord_track": harm.summary(p)} if p.chord_track else {}),
        "master": {k: (v if k != "fx" else [_fx_label(p, f) for f in v]) for k, v in p.master.items()},
        "eq_engine": p.eq_engine,
        **({"tempo_changes": p.tempo_changes} if p.tempo_changes else {}),
        **({"picture": _picture_line(p)} if p.picture else {}),
        **({"hits": [{k: r[k] for k in ("name", "at", "off_ms", "on", "soft") if k in r}
                     for r in pic.hit_rows(p)]} if p.hits else {}),
        "tracks": tracks,
    }


def _brief_out(p: Project) -> dict:
    """The brief, each reference track with what is borrowed from it in a line."""
    if not p.brief.get("reference_tracks"):
        return p.brief
    return {**p.brief, "reference_tracks": [refs.line(p, r) for r in refs.rows(p)], "reference_tracks_are": refs.HOW}


def _picture_line(p: Project) -> dict:
    d = p.picture
    return {"file": d["file"], "duration_s": d.get("duration"), "fps": d.get("fps"), "start_s": d.get("start", 0.0),
            **({"tc": d["tc"]} if d.get("tc") else {}), **({"drop_frame": True} if d.get("df") else {})}


# ---- picture ----------------------------------------------------------------------------------------------------

def picture(file: str | None = None, start: float | None = None, clear: bool = False, note: str | None = None,
            threshold: float = pic.CUT, drop_frame: bool | None = None, remove_still: str | int | None = None,
            project: str | None = None) -> dict:
    """The video the music is written to, and screenshots. file: a video (copied into the session, becomes the
    picture) or an image (kept as a screenshot with `note`). start: the song time in seconds at which the video's
    first frame plays. drop_frame: count timecode drop-frame (29.97 / 59.94 only). remove_still: a screenshot's
    number (from 1) or file. No arguments: what is there - the cuts, where the production sound is loud, the hits."""
    if file or start is not None or clear or drop_frame is not None or remove_still is not None:
        with _Edit(project) as p:
            if clear:
                p.picture = None
            if file and Path(file).suffix.lower() in pic.IMAGE_EXT:
                pic.add_still(p, file, note or "")
            elif file:
                pic.set_video(p, file, float(start or 0.0))
            elif start is not None:
                if not p.picture:
                    raise ValueError("no picture to move: set one with picture(file=...)")
                p.picture = {**p.picture, "start": round(float(start), 4)}
            if drop_frame is not None:
                if not p.picture:
                    raise ValueError("no picture: set one with picture(file=...)")
                if drop_frame and not pic._drop(float(p.picture.get("fps") or 0)):
                    raise ValueError(f"drop-frame timecode is for 29.97 and 59.94 fps; this picture runs at "
                                     f"{p.picture.get('fps')} fps")
                p.picture = {**p.picture, "df": bool(drop_frame)}
            if remove_still is not None:
                pic.remove_still(p, remove_still)
    p = load(project)
    out: dict = {"picture": None}
    if p.picture:
        sc, tm, (fps, tc0, df) = pic.scan(p), p.tempo_map(), pic.tc_args(p)
        where = lambda t: p.fmt_pos(round(tm.beat(pic.song_sec(p, t)), 2)) if pic.song_sec(p, t) >= 0 else None  # noqa: E731
        end = float(p.picture.get("duration") or 0)
        out["picture"] = {**_picture_line(p), "size": p.picture.get("size"), "ends_at": where(end),
                          "ends_tc": pic.timecode(end, fps, tc0, df)}
        out["cuts"] = [[t, where(t)] for t in pic.cuts(p, float(threshold))]
        snd = sc.get("sound") or {}
        if snd:
            out["sound"] = {"loud": pic._loud(snd.get("level") or []), "peaks": snd.get("peaks") or []}
    if p.brief.get("stills"):
        out["stills"] = p.brief["stills"]
    if p.hits:
        out["hits"] = pic.hit_rows(p)
    return out


# ---- reference tracks -------------------------------------------------------------------------------------------------

def reference(file: str | None = None, use=None, note: str | None = None, remove: str | int | None = None,
              project: str | None = None) -> dict:
    """Recordings the piece takes something from. file: a recording to add (copied into the session), or one already
    here (number from 1, or name) to change. use: what is borrowed, any of mix, form, groove, key, chords (default mix).
    remove: a number or name. Returns every reference with its whole sheet, measured once per file."""
    if (use is not None or note is not None) and file is None:
        raise ValueError("which reference? pass file: a path, or the number or name of one that is here")
    if use is not None:
        refs._uses(use)
    if file is not None:
        known = refs.known(load(project), file)
        if not known:
            refs.sheet(load(project), refs.check(file))  # measured first: a file that cannot be used changes nothing
        with _Edit(project) as p:
            refs.adopt(p)
            if known:
                refs.edit(p, file, use, note)
            else:
                refs.add(p, file, use, note)
    if remove is not None:
        with _Edit(project) as p:
            refs.edit(p, remove, remove=True)
    p = load(project)
    out = []
    for i, r in enumerate(refs.rows(p), 1):
        row = {"n": i, "file": r["file"], "use": r["use"], **({"note": r["note"]} if r.get("note") else {})}
        try:
            s = refs.sheet(p, r["path"])
        except ValueError as e:
            s, row["problem"] = None, str(e)
        if s:
            row.update(seconds=s["seconds"], **{k: s[k] for k in (*refs.USES, "curve")})
            if not s["chords"]:
                row["chords"] = {"missing": refs.chordbeat.missing()}
        elif "problem" not in row:
            row["problem"] = f"no file at {r['path']}"
        out.append(row)
    return {"references": out}


def picture_frames(at=None, start=None, end=None, count: int = 12, project: str | None = None) -> dict:
    """Frames of the picture on one image (a contact sheet), each labelled with its number, timecode and bar:beat.
    at: a list of picture times, "cuts" (the first frame of every shot), "hits", or "stills" (the screenshots).
    Without it: `count` frames spread evenly from start to end (picture seconds; default the whole video)."""
    p = load(project)
    out = pic.folder(p) / "sheets" / f"sheet-{os.getpid()}.jpg"
    if at == "stills":
        return pic.stills_sheet(p, out)
    if not p.picture:
        raise ValueError("this project has no picture: set one with picture(file=...)")
    (fps, tc0, df), dur = pic.tc_args(p), float(p.picture.get("duration") or 0)
    a = pic.parse_time(start, fps, tc0, df) if start is not None else 0.0
    b = pic.parse_time(end, fps, tc0, df) if end is not None else dur
    if at == "cuts":
        times = [0.0] + [t + 2 / fps for t in pic.cuts(p)]
    elif at == "hits":
        times = [h["t"] for h in p.hits]
    elif at:
        times = [pic.parse_time(t, fps, tc0, df) for t in (at if isinstance(at, (list, tuple)) else [at])]
    else:
        n = max(1, min(int(count), 24))
        times = [a + (b - a) * (i + 0.5) / n for i in range(n)]
    times = [t for t in times if max(a, 0.0) - 1e-6 <= t <= min(b, dur)]
    if not times:
        raise ValueError("no frames in that range")
    rep = pic.sheet(p, times[:24], out)
    if len(times) > 24:
        rep["more"] = f"{len(times) - 24} more after {round(times[23], 1)} s: pass start= for the rest"
    return rep


def hits(add: list | None = None, remove: list | None = None, clear: bool = False, project: str | None = None) -> dict:
    """Hit points: moments of the picture the music should mark. add: [{"t": 12.4 | "1:02.5" | "01:00:12:10",
    "name": "door slams" [, "soft": true]}] (t = picture time; or "at": "9:1" for what is at that bar now).
    remove: names or times. Each hit comes back with its bar:beat and its distance from the nearest beat."""
    if add or remove or clear:
        with _Edit(project) as p:
            pic.edit_hits(p, add, remove, clear)
    p = load(project)
    return {"hits": pic.hit_rows(p)}


def tempo_fit(mode: str = "steady", low: float | None = None, high: float | None = None, tempo: float | None = None,
              bend: float = 8.0, on: str = "beat", grid: float = 1.0, apply: bool = False,
              free_start: bool = False, project: str | None = None) -> dict:
    """Find the tempo that puts the hit points on beats. mode "steady": the best constant tempos between low and
    high; free_start: the picture's first frame may move by under a beat as well (where the music enters), each
    candidate saying the `start` it needs. mode "map": around `tempo`, a tempo map that lands every hard hit
    exactly (see picture.fit_map). apply=True writes the result (steady: `tempo`, else the best candidate)."""
    p = load(project)
    if not p.hits:
        raise ValueError("no hit points yet: add them with hits(add=[...])")
    start = None
    if mode == "map":
        from .model import TempoMap
        fit = pic.fit_map(p, float(tempo or p.tempo), float(bend), on)
        res = {**fit, "hits": pic.hit_rows(p, tm=TempoMap(fit["tempo"], fit["tempo_changes"]))}
        new = (fit["tempo"], fit["tempo_changes"])
    else:
        lo, hi = float(low or max(40.0, p.tempo * 0.75)), float(high or min(240.0, p.tempo * 1.25))
        cands = pic.fit_constant(p, lo, hi, float(grid), free_start=bool(free_start))
        res = {"candidates": cands}
        new = (float(tempo) if tempo else cands[0]["tempo"], [])
        if free_start:
            start = pic.best_start(p, new[0], float(grid))
    if apply:
        with _Edit(project) as q:
            q.tempo, q.tempo_changes = new[0], [list(c) for c in new[1]]
            if start is not None:
                q.picture = {**q.picture, "start": start}
        res.update(applied=True, tempo=new[0], hits=pic.hit_rows(load(project)),
                   **({"start": start} if start is not None else {}))
    return res


def project_set(project: str | None = None, name: str | None = None, tempo: float | None = None,
                key: str | None = None, time_sig: str | None = None, brief: dict | None = None,
                loop: str | dict | None = None, length: str | float | None = None, tail: float | None = None,
                target_lufs: float | None = None, ceiling_db: float | None = None,
                master_volume_db: float | None = None, tempo_changes: list | None = None,
                eq_engine: str | None = None, punch: str | dict | None = None) -> dict:
    bad: list[str] = []

    def field(name, fn):
        """Apply one setting; a bad value is named and the rest still checked (nothing is saved on any error)."""
        try:
            fn()
        except (ValueError, KeyError, TypeError, IndexError) as e:
            bad.append(f"{name}: {e}")

    def set_range(p, attr, v):
        if v in ("off", "", False):
            setattr(p, attr, None)
            return
        if isinstance(v, dict):
            a, b = v["start"], v["end"]
        else:
            parts = re.split(r"\s*(?:-|to|\.\.)\s*", str(v).strip(), maxsplit=1)
            if len(parts) != 2 or not all(parts):
                raise ValueError(f"{v!r} is one position; a {attr} is a range from its first bar to the bar after "
                                 f"its last, e.g. \"1:1-25:1\" for 24 bars")
            a, b = parts
        r = {"start": p.pos(a), "end": p.pos(b)}
        if r["end"] <= r["start"]:
            raise ValueError(f"{attr} end must be after its start")
        setattr(p, attr, r)

    def set_loop(p):
        set_range(p, "loop", loop)

    def set_length(p):
        if length in ("auto", 0, ""):
            p.length = None
        elif isinstance(length, str) and ":" in length:
            p.length = p.pos(length)  # an end position, e.g. "33:1"
        else:
            p.length = p.dur(length)

    def set_brief(p):
        b = dict(brief)
        b.update(_brief_styles(b))  # None clears one, below
        if b.get("reference_tracks"):
            raise ValueError("reference tracks are added, changed and removed with reference()")
        b.pop("reference_tracks", None)
        ref = b.get("reference_file")
        if ref:  # listen() compares every mix with it, so a wrong path is refused now rather than skipped later
            path = refs.find(p, ref)
            if not path.is_file():
                raise ValueError(f"reference_file {ref!r} is not a file (absolute, or relative to the project folder)")
            if path.suffix.lower() not in _AUDIO_EXT:
                raise ValueError(f"reference_file {ref!r}: one of {', '.join(sorted(_AUDIO_EXT))}")
        for k in [k for k, v in b.items() if v is None or v == ""]:  # an emptied field clears what was set
            b.pop(k)
            p.brief.pop(k, None)
        p.brief.update(b)

    def put(p, attr, value):
        setattr(p, attr, value)

    with _Edit(project) as p:
        if eq_engine is not None:
            field("eq_engine", lambda: put(p, "eq_engine", eqmap.engine_name(eq_engine)))
        if name:
            p.name = name
        if tempo:
            field("tempo", lambda: put(p, "tempo", float(tempo)))
        if key:
            field("key", lambda: put(p, "key", theory.Key(key).text))
        if time_sig:
            field("time_sig", lambda: put(p, "time_sig", [int(x) for x in str(time_sig).split("/")]))
        if brief:
            field("brief", lambda: set_brief(p))
        if loop is not None:
            field("loop", lambda: set_loop(p))
        if punch is not None:
            field("punch", lambda: set_range(p, "punch", punch))
        if length is not None:
            field("length", lambda: set_length(p))
        if tail is not None:
            field("tail", lambda: put(p, "tail", float(tail)))
        if target_lufs is not None:
            field("target_lufs", lambda: p.master.__setitem__("target_lufs", float(target_lufs)))
        if ceiling_db is not None:
            field("ceiling_db", lambda: p.master.__setitem__("ceiling_db", float(ceiling_db)))
        if master_volume_db is not None:
            field("master_volume_db", lambda: p.master.__setitem__("volume_db", float(master_volume_db)))
        if tempo_changes is not None:
            field("tempo_changes", lambda: put(p, "tempo_changes", [[p.pos(a), float(b)] for a, b in tempo_changes]))
        if bad:
            raise ValueError("Nothing was changed. " + "; ".join(bad))
    info = project_info(project, clips=False)
    if brief and {"genre", "style", "style2"} & set(brief):
        from . import styles
        info["style_sheets"] = styles.label(info["brief"])  # what the genre came to: seen at once when it is wrong
    return {**info, **_eq_engine_notes(info["eq_engine"])} if eq_engine is not None else info


def markers(project: str | None = None, add: list | None = None, remove: list | None = None, clear: bool = False) -> dict:
    """add: [{"at": "9:1", "name": "Chorus"}] ; remove: names or positions."""
    with _Edit(project) as p:
        if clear:
            p.markers = []
        for r in remove or []:
            p.markers = [m for m in p.markers if m["name"] != r and p.fmt_pos(m["at"]) != str(r)]
        for m in add or []:
            p.markers.append({"at": p.pos(m["at"]), "name": m["name"]})
    return {"markers": [{"at": p.fmt_pos(m["at"]), "name": m["name"]} for m in sorted(p.markers, key=lambda m: m["at"])]}


def _end_bar(p: Project, end) -> float:
    """A reading range's end: a bare bar number ("24"; a number is beats) runs through the end of that bar, the
    way "bars 1-24" is meant; "24:1" stays exclusive."""
    if isinstance(end, str) and re.fullmatch(r"\s*(?:bar\s*)?\d+\s*", end.lower()):
        return p.pos(end) + p.beats_per_bar
    return p.pos(end)


def _span(p: Project, at=None, end=None, section: str | None = None,
          through: bool = False) -> tuple[float, float | None]:
    """A range from a marker section and/or at/end positions (at/end override the section's edges).
    through: a bare bar number as end includes that bar (reading tools: score, listen)."""
    s, e = harm.section_range(p, section) if section else (0.0, None)
    if at is not None:
        s = p.pos(at)
    if end is not None:
        e = _end_bar(p, end) if through else p.pos(end)
    if e is not None and e <= s + 1e-9:
        raise ValueError(f"the range ends ({p.fmt_pos(e)}) before it starts ({p.fmt_pos(s)})")
    return s, e


def harmony(progression: str | None = None, at=None, end=None, section: str | None = None, chord_length=None,
            key: str | None = None, clear: bool = False, project: str | None = None) -> dict:
    """The chord track: one harmonic timeline that chords()/pattern() follow when given no progression and that
    score() checks the parts against.

    Set: progression ("i VI III VII", "Am7 F/A G", "i:2 iv:2 V7:4", '%' repeats, 'N.C.' leaves a gap) replaces the
    range from `at` (or the marker `section`); with `end` or `section` it repeats to fill that range, else it lasts
    as written. Roman numerals follow the project key, or `key` for this range (a modulation).
    clear=True: removes the range (everything without one). Neither: read (optionally a range).
    """
    if not progression and not clear:
        p = load(project)
        s, e = _span(p, at, end, section) if (at is not None or end is not None or section) else (None, None)
        out = {"key": p.key, "chord_track": harm.listing(p, s, e)}
        if not p.chord_track:
            out["hint"] = "empty: set it with harmony(progression='i VI III VII', section='A') before writing parts"
        return out
    res: dict = {}
    with _Edit(project) as p:
        s, e = _span(p, at, end, section)
        if progression:
            k = _key(p, key)
            cl = p.dur(chord_length) if chord_length is not None else p.beats_per_bar
            prog = theory.parse_progression(progression, k, cl)
            total = sum(ln for _, ln in prog)
            if total <= 1e-9:
                raise ValueError("empty progression")
            span = (e - s) if e is not None else total
            if total < span - 1e-6:
                res["repeated"] = f"{span / total:g}x to fill {p.fmt_pos(s)} - {p.fmt_pos(s + span)}"
            elif total > span + 1e-6:
                res["warnings"] = [(f"the progression is {total / p.beats_per_bar:g} bars but the range is "
                                    f"{span / p.beats_per_bar:g}: the rest was cut")]
            extra = {"key": k.text} if key and k.text != theory.Key(p.key).text else {}
            new, t = [], s
            for c, ln in harm.fill(prog, span):
                if c is not None:
                    new.append({"at": t, "len": ln, "chord": c.symbol, **extra})
                t += ln
            p.chord_track = harm.put(p.chord_track, new, s, s + span)
            res["set"] = f"{p.fmt_pos(s)} - {p.fmt_pos(s + span)}"
        elif at is None and end is None and not section:
            p.chord_track = []
            res["cleared"] = "all"
        else:
            p.chord_track = harm.cut(p.chord_track, s, e if e is not None else math.inf)
            res["cleared"] = f"{p.fmt_pos(s)} - {p.fmt_pos(e) if e is not None else 'end'}"
    res["chord_track"] = harm.listing(p)
    return res


def undo(project: str | None = None) -> dict:
    return {"undone": _undo(_path(project))}


def redo(project: str | None = None) -> dict:
    return {"redone": _redo(_path(project))}


# ---- tracks ------------------------------------------------------------------------------------------------------

def _pan_value(v, notes: list | None = None) -> float:
    """A pan on the -1 (left) .. 1 (right) scale. 1 < |v| <= 100 is read as percent (noted); beyond that raises."""
    x = float(v)
    if abs(x) <= 1.0:
        return x
    if abs(x) <= 100.0:
        if notes is not None:
            notes.append(f"pan {x:g} read as {x / 100:g} (pan is -1 left .. 1 right)")
        return x / 100.0
    raise ValueError(f"pan {x:g} is out of range: pan is -1 (left) .. 1 (right)")


def _is_modo(dev: Device | None) -> bool:
    """A MODO DRUM kit: the instrument whose pieces can play on outputs of their own."""
    if dev is None or dev.type != "vst3":
        return False
    name = dev.name
    if dev.patch:
        try:
            name = plugins.get_patch(dev.patch).get("plugin", name)
        except KeyError:
            return False
    return "modo drum" in str(name).lower()


def _kit_groups(dev: Device | None) -> list[str]:
    """The pieces a drum kit splits into, one output track each. Empty: not a kit that splits."""
    if dev is not None and dev.type == "kit":
        return list(drumkits.GROUPS)
    if _is_modo(dev):
        from . import modo
        return list(modo.SPLIT_GROUPS)
    return []


def _fit_outputs(p: Project, t: Track, bus: str) -> list[str]:
    """Give a split kit's track one output track per piece of the kit it plays now: those it has stay as they are
    mixed, missing ones are added after them (into `bus`), and pieces this kit has not got go. Returns the names added."""
    groups = _kit_groups(t.instrument)
    have = {(o.feed or {}).get("group"): o for o in engine.outputs_of(p, t)}
    made = []
    at = p.tracks.index(t) + 1
    for i, group in enumerate(groups):
        o = have.get(group)
        if o is None:
            name = f"{t.name} {group}"
            while any(x.name.lower() == name.lower() for x in p.tracks):
                name += "'"
            o = Track(id=p.new_id("t"), name=name, kind="output", output=bus, role=t.role or "drums", layer=t.layer, color=t.color)
            p.tracks.insert(at, o)
            made.append(o.name)
        o.feed = {"track": t.id, "bus": i + 1, "group": group}
        at = p.tracks.index(o) + 1
    for group, o in have.items():
        if group not in groups:
            _drop_output(p, o, t.id)
    return made


def _split_kit(p: Project, t: Track, notes: list[str]) -> list[str]:
    """Split a drum kit's track into its pieces: one output track per group (_kit_groups) right after it, all into a
    bus named "<track> Bus" that goes where the track went. The MIDI stays on the track. A MODO DRUM kit's own strip
    keeps what MODO does not send out (its FX returns), into the bus too; a built-in kit's plays nothing any more, so
    its mix moves on (inserts, fader and pan to the bus, plain sends to every piece) and the kit sounds as before.
    Returns the names of the tracks made."""
    if engine.outputs_of(p, t):
        return []
    built_in = t.instrument.type == "kit"
    mixed = built_in and bool(t.fx or t.automation or t.volume_db or t.pan)
    names = {x.name.lower(): x for x in p.tracks}
    name, n = f"{t.name} Bus", 2
    bus = names.get(name.lower())
    if bus is not None and (bus.kind != "bus" or mixed):  # a mixed strip needs a bus of its own to keep its sound
        while name.lower() in names:
            name, n = f"{t.name} Bus {n}", n + 1
        bus = None
    made = []
    if bus is None:
        bus = Track(id=p.new_id("t"), name=name, kind="bus", output=t.output, role=t.role or "drums",
                    layer=t.layer, color=t.color)
        p.tracks.insert(p.tracks.index(t) + 1, bus)
        made.append(bus.name)
    pieces_send = []
    if built_in:
        if mixed:
            bus.fx, bus.automation, bus.volume_db, bus.pan, bus.sends = t.fx, t.automation, t.volume_db, t.pan, t.sends
            t.fx, t.automation, t.volume_db, t.pan = [], {}, 0.0, 0.0
            notes.append(f"the kit's inserts, fader and sends are on '{bus.name}' now, so it sounds as it did")
        else:
            pieces_send = t.sends
        t.sends = []
    t.output = bus.id
    pieces = _fit_outputs(p, t, bus.id)
    made += pieces
    for o in engine.outputs_of(p, t):
        o.sends = [dict(s) for s in pieces_send]
    kick = _kit_kick(p, t)
    if kick is not None and (moved := _rekey(p, t.id, kick.id)):
        notes.append(f"sidechain keys on '{t.name}' now key from '{kick.name}' ({', '.join(moved)})")
    if not built_in:
        try:
            from . import modo
            from .engine import resolve_device
            inst = resolve_device(t.instrument, p, True)
            if inst and inst.get("state"):
                notes += modo.route_state(Path(inst["state"]).read_bytes(),
                                          {g: i + 1 for i, g in enumerate(modo.SPLIT_GROUPS)})[1]
        except Exception:  # noqa: BLE001 - the notes are a courtesy
            pass
    notes.append(f"'{t.name}' is split into its pieces: mix each on its own track ({', '.join(pieces)}), the kit as a "
                 f"whole on '{bus.name}'. Write the drum notes on '{t.name}'"
                 + (", which makes no sound itself." if built_in else "; its own strip keeps only MODO's FX returns."))
    return made


def _drop_output(p: Project, o: Track, key: str) -> None:
    """Remove one output track of a split kit; what was keyed from it is keyed from track `key`."""
    _rekey(p, o.id, key)
    p.tracks.remove(o)
    for x in p.tracks:
        x.sends = [s for s in x.sends if s["to"] != o.id]
        if x.output == o.id:
            x.output = "master"


def _unsplit_kit(p: Project, t: Track) -> list[str]:
    """Remove the output tracks of a split kit; the kit plays whole on its own strip again (with the sends all of a
    built-in kit's pieces had)."""
    gone = engine.outputs_of(p, t)
    if gone and t.instrument is not None and t.instrument.type == "kit":
        t.sends += [s for s in gone[0].sends if all(s in o.sends for o in gone) and s not in t.sends]
    for o in gone:
        _drop_output(p, o, t.id)  # a key on a piece hears the whole kit again
    return [o.name for o in gone]


def _seated_note(t: Track, notes: list) -> None:
    """Every BBC Symphony Orchestra instrument is recorded in its place on the stage: a mixer pan adds to that."""
    panned = t.pan or any(v for _, v in t.automation.get("pan", []))
    if panned and t.instrument and t.instrument.type == "vst3" and "bbc symphony" in t.instrument.name.lower():
        notes.append(f"'{t.name}' already sits in its orchestra seat inside BBC Symphony Orchestra: this pan pushes it "
                     f"further. Set pan=0 and clear any pan automation, unless the user asked for it")


def track_add(name: str, instrument=None, kind: str = "midi", project: str | None = None, volume_db: float = 0.0,
              pan: float = 0.0, role: str | None = None, layer: str | None = None, output: str = "master",
              color: str | None = None, fx: list | None = None, split: bool | None = None) -> dict:
    """split (a built-in or MODO DRUM kit, on by default): each piece on an output track of its own (_split_kit)."""
    notes: list[str] = []
    pan = _pan_value(pan, notes)
    if kind == "output":
        raise ValueError("output tracks come from splitting a drum kit: track_add(..., instrument=<kit>) or "
                         "track_update(<kit track>, split=True)")
    with _Edit(project) as p:
        if any(t.name.lower() == name.lower() for t in p.tracks):
            raise ValueError(f"A track named {name!r} already exists")
        t = Track(id=p.new_id("t"), name=name, kind=kind, instrument=parse_device(instrument) if kind == "midi" else None,
                  volume_db=float(volume_db), pan=pan, role=role, layer=layer, color=color)
        _check_builtin(t.instrument)
        if output != "master":
            t.output = p.track(output).id
        for f in fx or []:
            d = parse_device(f, instrument=False)
            _check_builtin(d)
            t.fx.append(d)
        p.tracks.append(t)
        _seated_note(t, notes)
        made = []
        if kind == "midi" and split is not False and _kit_groups(t.instrument):
            made = _split_kit(p, t, notes)
    return {"track": t.id, "name": t.name, "instrument": t.instrument.label() if t.instrument else None,
            **({"made": made} if made else {}), **({"notes": notes} if notes else {})}


def track_update(track: str, project: str | None = None, name: str | None = None, instrument=None,
                 volume_db: float | None = None, pan: float | None = None, mute: bool | None = None,
                 solo: bool | None = None, output: str | None = None, sends: list | None = None,
                 role: str | None = None, layer: str | None = None, color: str | None = None,
                 instrument_params: dict | None = None, input: list | int | None = None,
                 split: bool | None = None, solo_safe: bool | None = None, group: str | None = None) -> dict:
    """sends: [{"to": "Reverb", "db": -12}] replaces the send list; "pre": True sends from before the fader and pan.
    solo_safe: it keeps playing while other tracks are soloed. group: the console's fader group, "A".."H" ("" = none).
    instrument_params merges into the instrument.
    split (built-in and MODO DRUM kits): True puts each piece on an output track of its own, False removes them.
    input (audio tracks): the interface input it records, from 1 (2, or [1, 2] for a stereo pair; 0 = none).
    volume_db / pan on a track whose fader is automated moves its whole curve by the change (answer: `moved`)."""
    moved = {}
    notes: list[str] = []
    if pan is not None:
        pan = _pan_value(pan, notes)
    with _Edit(project) as p:
        t = p.track(track)
        # An automated fader plays its curve, not its level: a new level moves the curve by the difference, so
        # the fader still does what it says (the Desk's faders and an agent alike).
        for k, v in (("volume_db", volume_db), ("pan", pan)):
            if v is not None and (by := mixdesk.shift_lane(t, k, v)):
                moved[k] = by
        if name:
            t.name = name
        if input is not None:
            if t.kind != "audio":
                raise ValueError(f"'{t.name}' is not an audio track: only audio tracks record an interface input")
            chans = [int(c) for c in (input if isinstance(input, (list, tuple)) else [input]) if int(c) > 0][:2]
            t.input = chans or None
        if instrument is not None:
            was = _kit_groups(t.instrument)
            t.instrument = parse_device(instrument)
            _check_builtin(t.instrument)
            if engine.outputs_of(p, t):
                now = _kit_groups(t.instrument)
                if not now:
                    notes.append(f"removed the kit's output tracks ({', '.join(_unsplit_kit(p, t))}): "
                                 f"the new instrument plays on '{t.name}' itself")
                elif now != was:  # MODO DRUM to a built-in kit or back: the pieces both have keep their mix
                    before = {o.name for o in engine.outputs_of(p, t)}
                    added = _fit_outputs(p, t, t.output)
                    gone = sorted(before - {o.name for o in engine.outputs_of(p, t)})
                    notes.append(f"the split follows the new kit: added {', '.join(added) or 'nothing'}, "
                                 f"removed {', '.join(gone) or 'nothing'}")
        if instrument_params:
            if not t.instrument:
                raise ValueError("track has no instrument")
            if t.instrument.type in ("kit", "drum"):  # an empty value takes a setting back
                t.instrument.params = drumkits.check_params({**t.instrument.params, **instrument_params},
                                                            keyboard=t.instrument.type == "drum")
            else:
                _check_builtin(t.instrument, instrument_params)
                t.instrument.params.update(instrument_params)
        if group is not None:
            t.group = mixdesk.group_name(group)
        for k, v in (("volume_db", volume_db), ("pan", pan), ("mute", mute), ("solo", solo), ("role", role),
                     ("layer", layer), ("color", color), ("solo_safe", solo_safe)):
            if v is not None:
                setattr(t, k, v)
        if pan is not None or instrument is not None:
            _seated_note(t, notes)
        if output is not None:
            to = None if output == "master" else p.track(output)
            seen, cur = set(), to
            while cur is not None and cur.id not in seen:  # follow the route: it must not come back to this track
                if cur.id == t.id:
                    raise ValueError(f"{t.name} cannot be routed into {to.name}: its sound would be fed back into itself")
                seen.add(cur.id)
                cur = next((x for x in p.tracks if x.id == cur.output), None)
            t.output = to.id if to else "master"
        if sends is not None:
            t.sends = [{"to": p.track(s["to"]).id, "db": float(s.get("db", -12)), **({"pre": True} if s.get("pre") else {})}
                       for s in sends]
        made = []
        if split is True:
            if t.kind != "midi" or not _kit_groups(t.instrument):
                raise ValueError(f"'{t.name}' has no kit that splits: only a built-in drum kit (kit:<name>) or MODO DRUM does")
            made = _split_kit(p, t, notes)
            if not made:
                notes.append(f"'{t.name}' is already split")
        elif split is False and engine.outputs_of(p, t):
            notes.append(f"removed {', '.join(_unsplit_kit(p, t))}: the whole kit plays on '{t.name}'")
    return {"track": t.id, "name": t.name, **({"made": made} if made else {}), **({"moved": moved} if moved else {}),
            **({"notes": notes} if notes else {})}


def track_remove(track: str, project: str | None = None) -> dict:
    with _Edit(project) as p:
        t = p.track(track)
        with_it = _unsplit_kit(p, t)  # a split kit's output tracks go with it
        p.tracks.remove(t)
        unkeyed = []
        for o in p.tracks:
            o.sends = [s for s in o.sends if s["to"] != t.id]
            if o.output == t.id:
                o.output = "master"
        for owner, chain in [(o.name, o.fx) for o in p.tracks] + [("master", p.master.get("fx", []))]:
            for i, f in enumerate(chain):
                if isinstance(f, Device) and f.sidechain == t.id:
                    f.sidechain = None
                    unkeyed.append(f"{owner} fx {i} ({f.label()})")
    res: dict = {"removed": t.name}
    if with_it:
        res["also_removed"] = with_it
    if unkeyed:
        res["warnings"] = [f"{u} lost its sidechain key '{t.name}'. A plugin whose external sidechain switch is still "
                           f"on won't react to anything now: give it a new key or turn the switch off "
                           f"(fx_update sidechain=..., params=...)" for u in unkeyed]
    return res


def track_duplicate(track: str, new_name: str | None = None, with_clips: bool = True, project: str | None = None) -> dict:
    with _Edit(project) as p:
        t = p.track(track)
        d = Track.from_json(json.loads(json.dumps(t.to_json())))
        d.id = p.new_id("t")
        d.name = new_name or f"{t.name} 2"
        d.clips = []
        if with_clips:
            for c in t.clips:
                cc = Clip.from_json(c.to_json())
                cc.id = p.new_id("c")
                d.clips.append(cc)
        p.tracks.insert(p.tracks.index(t) + 1, d)
    return {"track": d.id, "name": d.name}


def _fx_chain(p: Project, track: str) -> list[Device]:
    return p.master["fx"] if track == "master" else p.track(track).fx


def _fx_at(chain: list[Device], track: str, index) -> Device:
    """The effect at a place in a chain, or an error that says what the chain holds and what to call instead."""
    i = int(index)
    if 0 <= i < len(chain):
        return chain[i]
    have = ", ".join(f"[{k}] {f.label()}" for k, f in enumerate(chain))
    raise IndexError(f"{track} has no effect at index {i}: its chain is {have or 'empty'}. "
                     + ("Add one with fx_add(track, device) first; track_add and track_update do not set effects."
                        if not chain else "Index 0 is the first effect."))


def _eq_label(p: Project, f: Device) -> str:
    """builtin:eq's label with the plugin it runs on: "builtin:eq (TDR Nova)", "eq:ssl (built-in: ... not installed)"."""
    eng = eqmap.engine_for(f, p)
    if eng == "builtin":
        return f.label()
    entry = eqmap.plugin_entry(eng)
    return f"{f.label()} ({entry['name']})" if entry else f"{f.label()} (built-in: {eqmap.ENGINES[eng]} not installed)"


def _fx_label(p: Project, f: Device) -> str:
    """An effect's label, with the plugin an EQ runs on, the track that keys its sidechain and what is automated."""
    auto = f" ~{','.join(sorted(f.automation))}" if f.automation else ""
    if eqmap.is_eq(f):
        return _eq_label(p, f) + auto
    if not f.sidechain:
        return f.label() + auto
    key = next((t.name for t in p.tracks if t.id == f.sidechain), f"missing track {f.sidechain}")
    return f"{f.label()} <- sidechain {key}{auto}"


def _sidechain_device_check(dev: Device) -> None:
    """Raise unless the effect has a sidechain input TuneTrack can feed."""
    if dev.type == "builtin":
        if dev.name not in synths.SIDECHAIN_FX:
            raise ValueError(f"builtin:{dev.name} has no sidechain input. Built-in effects with one: "
                             f"{', '.join(sorted(synths.SIDECHAIN_FX))}")
        return
    if dev.type != "vst3":
        raise ValueError(f"{dev.label()} is not an effect with a sidechain input")
    entry = plugins.resolve(dev.name)
    if entry.get("host") == "pedalboard":
        raise ValueError(f"{entry['name']} is hosted through pedalboard (a Waves-style shell), which can't feed a "
                         f"sidechain input. Use a DawDreamer-hosted compressor (e.g. SSL Native Bus Compressor 2) or "
                         f"builtin:compressor")
    if entry.get("inputs") is not None and int(entry["inputs"]) <= 2:
        raise ValueError(f"{entry['name']} has no sidechain input (it takes {entry['inputs']} input channels)")


def _kit_kick(p: Project, t: Track) -> Track | None:
    """The Kick output of a split kit's track (None when it is not split)."""
    return next((o for o in engine.outputs_of(p, t) if (o.feed or {}).get("group") == "Kick"), None)


def _rekey(p: Project, old: str, new: str) -> list[str]:
    """Point every sidechain keyed from track `old` at track `new`; the effects moved, as "<owner> fx <i>"."""
    moved = []
    for owner, chain in [(o.name, o.fx) for o in p.tracks] + [("master", p.master.get("fx", []))]:
        for i, f in enumerate(chain):
            if isinstance(f, Device) and f.sidechain == old:
                f.sidechain = new
                moved.append(f"{owner} fx {i}")
    return moved


def _sidechain_key(p: Project, owner: str, ref, notes: list[str] | None = None) -> str | None:
    """Resolve the sidechain source for an effect on `owner` (track name/id or "master") to a track id. A split
    kit keys from its Kick output: the pieces do not play on the kit's own strip."""
    if ref in (None, "", "none", False):
        return None
    key = p.track(ref)
    if key.kind == "bus":
        raise ValueError(f"'{key.name}' is a bus. A sidechain key must be a MIDI or audio track (its own sound, "
                         f"before its fader)")
    if (kick := _kit_kick(p, key)) is not None:
        if notes is not None:
            notes.append(f"keyed from '{kick.name}': the split kit's own strip does not play the pieces")
        key = kick
    if owner != "master":
        t = p.track(owner)
        if t.id == key.id:
            raise ValueError("An effect can't key from its own track; leave sidechain empty and it reacts to the "
                             "track's own signal")
        if t.kind != "bus" and _keys_on(p, key.id, t.id):
            raise ValueError(f"Sidechain loop: '{key.name}' already depends on '{t.name}' through its own sidechain")
    return key.id


def _keys_on(p: Project, start: str, target: str) -> bool:
    """True if track `start`'s render depends on track `target` through sidechain keys (directly or via others)."""
    by_id = {t.id: t for t in p.tracks}
    seen, todo = set(), [start]
    while todo:
        tid = todo.pop()
        if tid == target:
            return True
        if tid in seen or tid not in by_id:
            continue
        seen.add(tid)
        todo += [f.sidechain for f in by_id[tid].fx if f.sidechain]
    return False


def _sidechain_switches(dev: Device, on: bool, user_params: dict | None = None) -> tuple[dict, list[str]]:
    """Params that turn the plugin's external-sidechain switch(es) on or off ("External S/C", "Low Ext S/C",
    "EXT Sidechain"...), unless the caller already set one. Runs the plugin in a worker to read its parameters."""
    if dev.type == "builtin" and dev.name == "imprint" and "shift" not in {**dev.params, **(user_params or {})}:
        return ({"shift": 0.0}, []) if on else ({}, [])  # the key's own shape, not one moved up as it is without a key
    if dev.type != "vst3":
        return {}, []
    try:
        names = [d["name"] for d in plugin_params(dev.label() if not dev.patch else f"patch:{dev.patch}",
                                                  limit=100000)["params"]
                 if plugins.is_ext_sidechain_switch(d["name"])]
    except Exception as e:  # noqa: BLE001 - the key still gets connected; tell the agent what to check
        return {}, [f"couldn't read {dev.name}'s parameters ({e}); if it has an external sidechain switch, turn it "
                    f"{'on' if on else 'off'} with fx_update params"]
    if not names:
        return {}, ([f"{dev.name} has no parameter that looks like an external sidechain switch; it may use the key "
                     f"as soon as it's connected (check plugin_params)"] if on else [])
    already = {k.lower() for k in {**dev.params, **(user_params or {})}}
    if on and any(n.lower() in already for n in names):
        return {}, []
    return {n: 1.0 if on else 0.0 for n in names}, [
        f"switched {'on' if on else 'off'} {', '.join(repr(n) for n in names)}"
        + (" (set any of them in params yourself to key only some bands)" if on and len(names) > 1 else "")]


def fx_add(track: str, device, project: str | None = None, index: int | None = None, sidechain: str | None = None) -> dict:
    """track = a track name/id or "master". device = 'builtin:reverb', 'vst3:TDR Nova', 'patch:<id>' or dict.
    sidechain = a track whose sound (pre-fader, its own instrument + inserts) feeds the effect's sidechain input."""
    dev = parse_device(device, instrument=False)
    _check_builtin(dev)
    notes: list[str] = []
    if sidechain not in (None, "", "none"):
        _sidechain_device_check(dev)
        load(project).track(sidechain)  # fail fast on a bad name before starting a plugin worker
        switch, notes = _sidechain_switches(dev, True)
        dev.params.update(switch)
    with _Edit(project) as p:
        dev.sidechain = _sidechain_key(p, track, sidechain, notes)
        notes += _eq_notes(p, dev)
        chain = _fx_chain(p, track)
        chain.insert(len(chain) if index is None else int(index), dev)
        labels = [_fx_label(p, f) for f in chain]
    return {"track": track, "fx": labels, **({"params": dev.params} if dev.sidechain else {}),
            **({"notes": notes} if notes else {})}


def _check_builtin(dev: Device | None, params: dict | None = None) -> dict:
    """A built-in effect's or synth's settings checked by name and range when they're set (`params`, or the
    device's own), so a bad one is an error now rather than a track dropped at render. Others pass through."""
    params = dev.params if params is None and dev is not None else (params or {})
    if dev is None or dev.type not in ("builtin", "synth"):
        return dict(params)
    if eqmap.is_eq(dev):
        eqmap.settings(params)
        return {k: float(v) for k, v in params.items()}
    return synths.check_params(dev.type, dev.name, params)


def mix_problems(project: str | None = None, p: Project | None = None) -> list[str]:
    """Tracks a render would drop, found without rendering: an audible track whose instrument or effects can't be
    built (a bad built-in setting, a missing SFZ or patch). Bus and master effects too: a bad one silences its bus."""
    p = p or load(project)
    playing = engine.soloed_sources(p)
    out = []
    for t in p.tracks:
        if t.mute or (t.kind != "bus" and t.id not in playing):
            continue
        if t.kind == "midi" and not (t.instrument and any(c.notes for c in t.clips if not c.muted)):
            continue
        devs = [(d, False) for d in t.fx] + ([(t.instrument, True)] if t.kind == "midi" else [])
        for d, inst in devs:
            if d is None or d.bypass:
                continue
            try:
                _check_builtin(d)
                engine.resolve_device(d, p, inst)
            except Exception as e:  # noqa: BLE001 - reported, not raised: the caller decides
                out.append(f"track '{t.name}': {d.label()}: {e}")
    for i, d in enumerate(p.master.get("fx", [])):
        if isinstance(d, Device) and not d.bypass:
            try:
                _check_builtin(d)
                engine.resolve_device(d, p, False)
            except Exception as e:  # noqa: BLE001
                out.append(f"master fx {i}: {d.label()}: {e}")
    return out


def _eq_notes(p: Project, dev: Device) -> list[str]:
    """What an EQ's settings become on its engine's plugin: values it can't reach (clamped). Raises on bad names."""
    if not eqmap.is_eq(dev):
        return []
    eng = eqmap.engine_for(dev, p)
    notes = eqmap.translate(eng, dev.params)[1]
    if eng != "builtin" and not eqmap.plugin_entry(eng):
        notes.append(f"{eqmap.ENGINES[eng]} isn't installed: this EQ uses the built-in one")
    return [f"{eqmap.ENGINES[eng] or 'EQ'}: {n}" for n in notes]


def fx_update(track: str, index: int, project: str | None = None, params: dict | None = None,
              bypass: bool | None = None, replace=None, sidechain: str | None = None) -> dict:
    """sidechain: a track name to key the effect from, "" to disconnect it, None to leave it as it is.
    A replaced device keeps the old one's sidechain key."""
    old = _fx_at(_fx_chain(load(project), track), track, index)
    new = parse_device(replace, instrument=False) if replace is not None else old
    _check_builtin(new, {**(new.params if replace is not None else {}), **(params or {})})
    key = old.sidechain if sidechain is None else (None if str(sidechain).lower() in ("", "none") else sidechain)
    switch, notes = {}, []
    if key and (sidechain not in (None, "") or replace is not None):  # newly keyed, or a new device to key
        _sidechain_device_check(new)
        switch, notes = _sidechain_switches(new, True, params)
    elif not key and old.sidechain and replace is None:
        switch, notes = _sidechain_switches(old, False)
    with _Edit(project) as p:
        chain = _fx_chain(p, track)
        dev = _fx_at(chain, track, index)
        if replace is not None:
            dev = chain[int(index)] = new
        if sidechain is not None or replace is not None:
            dev.sidechain = _sidechain_key(p, track, key, notes)
        dev.params.update(switch)
        if params:
            dev.params.update(params)
        if bypass is not None:
            dev.bypass = bool(bypass)
        notes += _eq_notes(p, dev)
        labels = [_fx_label(p, f) for f in chain]
    return {"track": track, "fx": labels, "params": dev.params, **({"notes": notes} if notes else {})}


def device_state(track: str, slot: str | int, state: str, project: str | None = None) -> dict:
    """Keep what was set in a plugin's own window: `state` (a file under the session folder, relative to it) becomes
    the device's saved state, and its settings, which that state now holds, are cleared. slot: "inst" or the
    effect's place in the track's chain (the master's: track "master")."""
    with _Edit(project) as p:
        if str(slot) == "inst":
            dev = p.track(track).instrument
            if dev is None or dev.type != "vst3":
                raise ValueError(f"{track} has no plugin instrument")
        else:
            dev = _fx_at(_fx_chain(p, track), track, int(slot))
            if dev.type != "vst3":
                raise ValueError(f"effect {slot} on {track} is not a plugin")
        dev.state = str(state)
        dev.params = {}
    return {"track": track, "slot": slot, "state": dev.state}


def fx_remove(track: str, index: int, project: str | None = None) -> dict:
    with _Edit(project) as p:
        chain = _fx_chain(p, track)
        removed = _fx_at(chain, track, index)
        chain.remove(removed)
        labels = [_fx_label(p, f) for f in chain]
    return {"removed": removed.label(), "fx": labels}


def fx_move(track: str, index: int, to_index: int | None = None, to_track: str | None = None, copy: bool = False,
            project: str | None = None) -> dict:
    """Move an effect along its chain, or onto another track, bus or "master", with everything it has: settings,
    saved state, automation, sidechain key. The signal runs from place 0 up, so the order is the sound.
    to_index: the place it ends up at (0 = first; None = last). copy=True leaves the original where it is."""
    with _Edit(project) as p:
        src = _fx_chain(p, track)
        dev = _fx_at(src, track, index)
        dest = track if to_track in (None, "") else to_track
        dst = _fx_chain(p, dest)
        if dst is not src and dev.sidechain:
            try:  # its key may be the very track it would land on, or be keyed by that track
                _sidechain_key(p, dest, dev.sidechain)
            except ValueError as e:
                raise ValueError(f"{dev.label()} stays where it is: {e}. Disconnect its sidechain first") from None
        if copy:
            dev = Device.from_json(json.loads(json.dumps(dev.to_json())))
        else:
            del src[int(index)]
        at = len(dst) if to_index is None else max(0, min(len(dst), int(to_index)))
        dst.insert(at, dev)
        out = {"moved" if not copy else "copied": dev.label(), "track": dest, "index": at,
               "fx": [_fx_label(p, f) for f in dst]}
        if dst is not src:
            out["from"] = [_fx_label(p, f) for f in src]
    return out


def mix_copy(track: str, to: list | str, what: list | None = None, project: str | None = None) -> dict:
    """Copy one strip's settings onto others. what: any of "level", "pan", "inserts", "sends", "output" (default:
    inserts, sends and pan). Inserts replace the ones there."""
    with _Edit(project) as p:
        return mixdesk.copy_strip(p, track, [to] if isinstance(to, str) else list(to), what)


def mix_scene(op: str = "list", slot: str | None = None, name: str | None = None, what: list | None = None,
              project: str | None = None) -> dict:
    """The console's stored mixes, eight slots "A".."H" kept with the project. op: "save" stores the whole mix as it
    is (levels, pans, mutes, solos, inserts, sends, routing, the master), "recall" brings one back, "name", "delete",
    "list". what (recall): only some of "levels", "pans", "mutes", "inserts", "sends", "routing", "master".
    Notes, instruments and fader automation are never touched, tracks added since are left alone, and a recall is
    one edit: undo takes it back."""
    if op == "list":
        return {"scenes": mixdesk.scene_list(load(project).to_json())}
    with _Edit(project) as p:
        return mixdesk.scene(p, op, slot, name, what)


def balance(levels: dict | None = None, rest: str = "roles", start=None, end=None, section: str | None = None,
            apply: bool = True, project: str | None = None) -> dict:
    """A rough mix: measure how loud each part is where it plays and set the faders so that it sits where asked.
    levels: {track, kit or bus: dB against the lead (0), or "front", "near", "mid", "behind", "far"}. rest: "roles"
    puts every other part at the usual place for its role, "keep" leaves them. Volume curves move as a whole. The
    old mix is stored as a scene first, in the same edit. apply=False: only what it would do."""
    from . import balance as _bal
    if rest not in ("roles", "keep"):
        raise ValueError(f'rest is "roles" or "keep", not {rest!r}')
    p = load(project)
    span = None
    if start is not None or end is not None or section:
        s, e = _span(p, start, end, section, through=True)
        span = (s, e if e is not None else max(p.end, p.beats_per_bar))
    rev = p.rev
    moved, out = _bal.work_out(p, levels, rest == "roles", span)
    if not apply:
        return {"applied": False, **out}
    if not moved:
        return {"applied": False, "why": "every part is already in its place", **out}
    with _Edit(project) as now:
        if now.rev != rev:
            raise ConflictError("The project changed while its parts were measured: nothing was moved, call it again")
        slot = _bal.keep_before(now)
        for t in now.tracks:
            if t.id in moved:
                mixdesk.shift_lane(t, "volume_db", moved[t.id])
                t.volume_db = moved[t.id]
    back = f'mix_scene("recall", "{slot}", what=["levels"]) or undo()' if slot else "undo() (every scene slot is taken)"
    return {"applied": True, "old_mix": back, **out}


def _auto_target(p: Project, track: str, device, param: str) -> tuple[Device, str, bool]:
    """(device, its label, whether its values are numbers) for a device automation lane, or an error that says
    what to pass."""
    if device == "instrument" or device == "inst":
        if track == "master":
            raise ValueError("the master has no instrument; device is an index into its effects")
        t = p.track(track)
        dev = t.instrument
        if dev is None:
            raise ValueError(f"{t.name} has no instrument")
        if dev.type in ("sfz", "kit", "drum"):
            raise ValueError("a sampled instrument has no settings to automate: shape it with cc() (CC1/CC11, bend), "
                             "or automate an effect on the track")
    else:
        try:
            index = int(device)
        except (TypeError, ValueError):
            raise ValueError(f"device is an effect index (as fx_update takes) or 'instrument', not {device!r}") from None
        dev = _fx_at(_fx_chain(p, track), track, index)
    if dev.type == "synth":
        known = [k for k in synths.SYNTHS[dev.name][2] if k not in ("freq", "gain", "gate")]
    elif dev.type == "builtin":
        known = list(synths.FX[dev.name][1])
    else:
        return dev, _fx_label(p, dev), False  # a plugin's parameters are checked when it loads (plugin_params lists them)
    if param not in known:
        raise ValueError(f"{dev.label()} has no setting {param!r}. Settings: {', '.join(known)}")
    return dev, _fx_label(p, dev), True


def automation(track: str, param: str = "volume_db", points: list | None = None, clear: bool = False,
               project: str | None = None, device=None) -> dict:
    """Automation lanes, straight lines between points: [[pos, value], ...]. device=None: the track's fader
    (param volume_db or pan). device=<n>: effect n of the track's chain (track="master" for the master's), or
    "instrument"; param is then one of its settings (as fx_update / track_update take them; a VST3 value is 0..1
    or the text the plugin shows, e.g. "2 kHz"). An automated setting ignores its static value."""
    with _Edit(project) as p:
        if device is None:
            if str(track).strip().lower() == "master":
                raise ValueError("The master has no fader lane. Automate its effects with device=<n>, or a "
                                 "track's volume_db (static master level: project_set master_volume_db).")
            if param not in ("volume_db", "pan"):
                raise ValueError("param must be volume_db or pan for the fader; pass device=<effect index> or "
                                 "'instrument' to automate a device setting (cc() shapes instrument expression)")
            t = p.track(track)
            lanes, who = t.automation, {"track": t.name}
            numeric = True
        else:
            dev, _label, numeric = _auto_target(p, track, device, param)
            lanes, who = dev.automation, {"track": track if track == "master" else p.track(track).name}
        lane = [] if clear else list(lanes.get(param, []))
        notes: list[str] = []
        for pos, v in points or []:
            b = p.pos(pos)
            if device is None and param == "pan":
                v = _pan_value(v, notes)
            elif device is not None and numeric:
                v = _check_builtin(dev, {param: v})[param]
            elif numeric or not isinstance(v, str):
                v = float(v)
            lane = [pt for pt in lane if abs(pt[0] - b) > 1e-6] + [[b, v]]
        if lane:
            lanes[param] = sorted(lane, key=lambda q: q[0])
        else:
            lanes.pop(param, None)
        if device is None and param == "pan" and points:
            _seated_note(t, notes)
        if device is not None:
            who["device"] = _fx_label(p, dev)
    return {**who, param: [[p.fmt_pos(b), v] for b, v in lanes.get(param, [])],
            **({"notes": sorted(set(notes))} if notes else {})}


# ---- writing notes --------------------------------------------------------------------------------------------------

def write(track: str, notes: str, at=0, project: str | None = None, mode: str = "replace", vel: int | None = None,
          transpose: int = 0, clip_name: str | None = None) -> dict:
    """Write TTN notation at a position. mode=replace clears notes that start inside the written range."""
    with _Edit(project) as p:
        t = p.track(track)
        parsed, length, warnings = notation.parse(notes, p.beats_per_bar, vel=vel or 90)
        for n in parsed:
            n.pitch += int(transpose)
        res = _put_notes(p, t, parsed, p.pos(at), length, mode, clip_name)
    if warnings:
        res["warnings"] = warnings
    return res


def add_notes(track: str, notes: list, project: str | None = None, mode: str = "merge") -> dict:
    """notes: [[pitch, pos, dur_beats, vel], ...] with absolute positions; pitch as 60 or 'C4'."""
    with _Edit(project) as p:
        t = p.track(track)
        absn = [Note(_pitch(n[0]), p.pos(n[1]), float(n[2]), int(n[3]) if len(n) > 3 else 90) for n in notes]
        if not absn:
            return {"added": 0}
        at = min(n.start for n in absn)
        rel = [Note(n.pitch, n.start - at, n.dur, n.vel) for n in absn]
        res = _put_notes(p, t, rel, at, max(n.end for n in rel), mode)
    return res


def _progression(p: Project, progression: str | None, at, end, section, key, chord_length) -> tuple[float, list, bool]:
    """(start, [(chord | None, beats)], followed_the_chord_track) for chords()/pattern().

    An explicit progression works as it always has (from `at`, each chord chord_length); with `end`/`section` it
    repeats to fill that range. Without one, the chord track over [at, end) / the section is used (end defaults to
    the end of the chord track)."""
    s, e = _span(p, at, end, section)
    if progression:
        cl = p.dur(chord_length) if chord_length is not None else p.beats_per_bar
        prog = theory.parse_progression(progression, _key(p, key), cl)
        return s, (harm.fill(prog, e - s) if e is not None else prog), False
    if not p.chord_track:
        raise ValueError("No progression given and the chord track is empty: set it first with "
                         "harmony(progression='i VI III VII', section='A'), or pass progression=...")
    e = harm.track_end(p) if e is None else e
    prog = harm.progression(p, s, e) if e > s + 1e-9 else []
    if all(c is None for c, _ in prog):
        raise ValueError(f"The chord track has no chords in {p.fmt_pos(s)} - {p.fmt_pos(max(e, s))}: "
                         f"harmony() shows what it has")
    return s, prog, True


def chords(track: str, progression: str | None = None, at=None, project: str | None = None, key: str | None = None,
           chord_length=None, rhythm: str | None = None, voices: int = 4, low="C3", high="G5", vel: int = 80,
           gate: float = 1.0, bass: bool = False, bass_octave: int = 2, mode: str = "replace", end=None,
           section: str | None = None) -> dict:
    """Voice-led block chords from 'i VI III VII' (roman, in the key) or 'Dm Bb F C'; ':beats' per chord overrides.
    Without a progression they follow the chord track over [at, end) or a marker section."""
    with _Edit(project) as p:
        t = p.track(track)
        s, prog, followed = _progression(p, progression, at, end, section, key, chord_length)
        notes = generators.chord_notes(prog, rhythm, int(voices), _pitch(low), _pitch(high), int(vel), float(gate),
                                       bool(bass), int(bass_octave))
        res = _put_notes(p, t, notes, s, sum(l for _, l in prog), mode)
    res["chords"] = [c.symbol if c is not None else "N.C." for c, _ in prog]
    if followed:
        res["followed"] = "chord track"
    return res


def pattern(track: str, progression: str | None = None, pattern: str | None = None, at=None,
            project: str | None = None, key: str | None = None, chord_length=None, rate: float = 0.5, octave: int = 4,
            vel: int = 85, gate: float = 0.9, restart: bool = True, mode: str = "replace", end=None,
            section: str | None = None) -> dict:
    """Arpeggios, basslines and ostinatos from chord-degree patterns ('1 5 8 5', '1 . 1 5- 8 -') that follow chords:
    the progression given, else the chord track over [at, end) or a marker section."""
    if not pattern:
        raise ValueError("pattern is required (chord degrees like '1 5 8 5')")
    with _Edit(project) as p:
        t = p.track(track)
        s, prog, followed = _progression(p, progression, at, end, section, key, chord_length)
        notes = generators.pattern_notes(prog, pattern, float(rate), int(octave), int(vel), float(gate), 0.0, bool(restart))
        res = _put_notes(p, t, notes, s, sum(l for _, l in prog), mode)
    if followed:
        res["followed"] = "chord track"
    return res


def drums(track: str, grid: dict, at=0, bars: int = 1, project: str | None = None, steps_per_beat: int = 4,
          swing: float = 0.0, vel: int = 100, drum_map: dict | None = None, mode: str = "replace") -> dict:
    with _Edit(project) as p:
        t = p.track(track)
        dm = dict(drum_map or {})
        if not dm and t.instrument and t.instrument.patch:
            dm = plugins.get_patch(t.instrument.patch).get("drum_map", {})
        notes = generators.drum_grid(grid, int(steps_per_beat), int(bars), p.beats_per_bar, dm, float(swing), int(vel))
        res = _put_notes(p, t, notes, p.pos(at), int(bars) * p.beats_per_bar, mode)
    return res


def cc(track: str, controller, start, end=None, from_value: float | None = None, to_value: float | None = None,
       points: list | None = None, shape: str = "linear", resolution: float | None = None, project: str | None = None,
       mode: str = "replace") -> dict:
    """Expression curves. controller: 1 (mod/dynamics), 11 (expression), 7, 64 (sustain) ... or "bend" (-1..1).

    Ramp: start/end + from_value/to_value with shape linear | exp | log | swell (up then back down).
    Points: [[pos, value], ...], each held until the next. mode=replace clears this controller in [start, end) first.
    resolution: beats between a ramp's points (default 0.25; a bend gets enough of them to be heard as a slide).
    """
    lane = "bend" if str(controller).lower() in ("bend", "pitchbend", "pb") else str(int(controller))
    with _Edit(project) as p:
        t = p.track(track)
        s = p.pos(start)
        pts: list[tuple[float, float]] = []
        if points:
            pts = [(p.pos(a), float(v)) for a, v in points]
        if end is not None and from_value is not None and to_value is not None:
            e = p.pos(end)
            steps = max(1, int(round((e - s) / (resolution or 0.25))))
            if lane == "bend" and not resolution:  # about 5 cents a step, on a sound that bends two semitones
                steps = max(steps, math.ceil(abs(to_value - from_value) * (80 if shape == "swell" else 40)))
            for i in range(steps + 1):
                x = i / steps
                f = {"linear": x, "exp": x * x, "log": x ** 0.5, "swell": 1 - abs(2 * x - 1)}.get(shape)
                if f is None:
                    raise ValueError("shape must be linear, exp, log or swell")
                pts.append((s + (e - s) * x, from_value + (to_value - from_value) * f))
        if not pts:
            raise ValueError("give points, or end + from_value + to_value: points=[['1:1', 40], ['3:1', 100]] "
                             "or end='5:1', from_value=40, to_value=100")
        lo, hi = min(b for b, _ in pts), max(b for b, _ in pts)
        c = _clip_for(p, t, lo, max(hi, lo + 1e-3))
        lst = c.cc.setdefault(lane, [])
        if mode == "replace":
            lst[:] = [pt for pt in lst if not (lo - c.start - 1e-9 <= pt[0] <= hi - c.start + 1e-9)]
        lst.extend([[b - c.start, v] for b, v in pts])
        lst.sort()
    return {"track": t.name, "clip": c.id, "lane": lane, "points": len(pts)}


def notes_read(track: str | None = None, start=None, end=None, project: str | None = None,
               format: str = "ttn", exact: bool = False) -> dict:
    """Read notes back. format ttn (compact notation per clip) or list ([pitch, bar:beat, dur, vel]).

    Unless exact=True, TTN shows timing on a 1/24-beat grid and velocities to the nearest 4, so humanized parts stay
    readable as the written rhythm.
    """
    p = load(project)
    s = p.pos(start) if start is not None else None
    e = _end_bar(p, end) if end is not None else None
    flats = theory.Key(p.key).flats
    out = []
    for t in ([p.track(track)] if track else p.tracks):
        for c in sorted(t.clips, key=lambda c: c.start):
            if c.kind != "midi":
                continue
            if (s is not None and c.end <= s) or (e is not None and c.start >= e):
                continue
            ns = [n for n in c.notes if (s is None or c.start + n.start >= s - 1e-9) and (e is None or c.start + n.start < e - 1e-9)]
            item = {"track": t.name, "clip": c.id, "start": p.fmt_pos(c.start), "bars": round(c.length / p.beats_per_bar, 3)}
            if format == "list":
                item["notes"] = [[theory.note_name(n.pitch, flats), p.fmt_pos(c.start + n.start), round(n.dur, 4), n.vel] for n in ns]
            else:
                offset = (c.start % p.beats_per_bar)
                if exact:
                    shifted = [Note(n.pitch, n.start + offset, n.dur, n.vel) for n in ns]
                else:
                    shifted = [Note(n.pitch, round((n.start + offset) * 24) / 24, max(1, round(n.dur * 24)) / 24,
                                    max(1, min(127, int(round(n.vel / 4) * 4)))) for n in ns]
                txt = notation.format_notes(shifted, p.beats_per_bar, flats)
                item["ttn"] = txt
            if c.cc:
                item["cc"] = {k: len(v) for k, v in c.cc.items()}
            out.append(item)
    return {"clips": out}


def notes_edit(track: str, op: str, start=None, end=None, low=None, high=None, project: str | None = None,
               **args) -> dict:
    """Edit notes on a track in [start, end) and pitch [low, high]. ops and their args:
    transpose(semitones=0, steps=0 [diatonic]) | quantize(grid=0.25, strength=1, swing=0, ends=False) |
    humanize(timing_ms=12, velocity=6, seed=1) | velocity(set, scale, add, ramp_from, ramp_to) |
    legato(overlap=0) | length(dur, scale) | stretch(factor) | shift(beats) | reverse | invert(axis) |
    double(interval=12) | delete | fit_scale | dedupe
    """
    with _Edit(project) as p:
        t = p.track(track)
        s = p.pos(start) if start is not None else None
        e = p.pos(end) if end is not None else None
        lo = _pitch(low) if low is not None else None
        hi = _pitch(high) if high is not None else None
        key = theory.Key(p.key)
        touched = 0
        for c in t.clips:
            if c.kind != "midi":
                continue
            sel = edit.select(c.notes, None if s is None else s - c.start, None if e is None else e - c.start, lo, hi)
            if not sel:
                continue
            touched += len(sel)
            audible = [n for n in sel if n.start < c.length - 1e-9]
            if op == "transpose":
                edit.transpose(sel, int(args.get("semitones", 0)), int(args.get("steps", 0)), key)
            elif op == "quantize":
                edit.quantize(sel, float(args.get("grid", 0.25)), float(args.get("strength", 1.0)),
                              bool(args.get("ends", False)), float(args.get("swing", 0.0)))
            elif op == "humanize":
                beats = float(args.get("timing_ms", 12)) / 1000.0 * p.tempo / 60.0
                edit.humanize(sel, beats, int(args.get("velocity", 6)), int(args.get("seed", 1)))
            elif op == "velocity":
                ramp = (int(args["ramp_from"]), int(args["ramp_to"])) if "ramp_from" in args else None
                edit.velocity(sel, args.get("set"), float(args.get("scale", 1.0)), int(args.get("add", 0)), ramp)
            elif op == "legato":
                edit.legato(sel, float(args.get("overlap", 0.0)))
            elif op == "length":
                edit.set_length(sel, args.get("dur"), float(args.get("scale", 1.0)))
            elif op == "stretch":
                edit.stretch(sel, float(args["factor"]), (s - c.start) if s is not None else 0.0)
            elif op == "shift":
                edit.shift(sel, float(args["beats"]))
            elif op == "reverse":
                a = (s - c.start) if s is not None else min(n.start for n in sel)
                b = (e - c.start) if e is not None else max(n.end for n in sel)
                edit.reverse(sel, a, b)
            elif op == "invert":
                edit.invert(sel, _pitch(args["axis"]) if "axis" in args else None, key if args.get("diatonic", True) else None)
            elif op == "double":
                added = edit.double(sel, int(args.get("interval", 12)))
                c.notes.extend(added)
                audible += [n for n in added if n.start < c.length - 1e-9]
            elif op == "delete":
                ids = {id(n) for n in sel}
                c.notes = [n for n in c.notes if id(n) not in ids]
            elif op == "fit_scale":
                edit.fit_to_scale(sel, key)
            elif op == "dedupe":
                edit.dedupe(c.notes)
            else:
                raise ValueError(f"Unknown op {op!r}")
            edit.trim_overlaps(c.notes)
            _fit_clip(p, c, audible)
            c.sort()
    return {"track": t.name, "op": op, "notes": touched}


# ---- clips & arrangement -------------------------------------------------------------------------------------------

def clip_edit(clip, op: str, project: str | None = None, to=None, track: str | None = None,
              times: int = 1, length=None, at=None, name: str | None = None, bpm=None, pitch=None,
              by=None, rows=None, grid=None, strength=1.0, swing=0.0, ends=False, notes=None,
              sensitivity=0.5, fade_in=None, fade_out=None, gain_db=None, markers=None) -> dict:
    """clip: an id or a list of ids (one undo step). ops: move/copy(to | by beats, track | rows) |
    duplicate(times) | resize(length) | split(at) | trim(at = new left edge) | glue | delete | rename(name) |
    mute | unmute | quantize(grid, strength, swing, ends, notes; audio: hit markers moved to the grid, the audio
    stretched between them) | warp(markers = [[file second, beat in clip], ...] | [] clears | "hits" finds them) |
    slice(sensitivity) | fade(fade_in, fade_out s) | gain(gain_db) | stretch(bpm, pitch)"""
    kw = dict(to=to, track=track, times=times, length=length, at=at, name=name, bpm=bpm, pitch=pitch, by=by,
              rows=rows, grid=grid, strength=strength, swing=swing, ends=ends, notes=notes, markers=markers,
              sensitivity=sensitivity, fade_in=fade_in, fade_out=fade_out, gain_db=gain_db)
    with _Edit(project) as p:
        if isinstance(clip, (list, tuple)):
            return _clip_edit_many(p, [str(x) for x in clip], op, kw)
        t, c = p.clip(clip)
        if op == "glue":
            o = clipedit.next_clip(t, c)
            if o is None:
                raise ValueError("glue: no clip after this one on its track")
            kept, gone = clipedit.glue(p, [(t, c), (t, o)])
            return {"clip": kept.id, "removed": [g.id for g in gone], "length_beats": round(kept.length, 3)}
        return _clip_op(p, t, c, op, kw, single=True)


def _clip_edit_many(p: Project, refs: list[str], op: str, kw: dict) -> dict:
    pairs, seen = [], set()
    for r in refs:
        t, c = p.clip(r)
        if c.id not in seen:
            seen.add(c.id)
            pairs.append((t, c))
    if not pairs:
        raise ValueError("no clips given")
    out: dict = {"clips": [], "created": [], "removed": []}
    if op == "glue":
        kept, gone = clipedit.glue(p, pairs)
        out.update(clips=[kept.id], removed=[g.id for g in gone])
        return out
    if op in ("move", "copy") and kw["to"] is not None:  # the group keeps its shape: the earliest lands on `to`
        kw = {**kw, "by": p.pos(kw["to"]) - min(c.start for _, c in pairs) + float(kw["by"] or 0), "to": None}
    last = None
    for t, c in pairs:
        if not any(c in tt.clips for tt in p.tracks):  # removed by an earlier step (e.g. glued away)
            continue
        try:
            r = _clip_op(p, t, c, op, kw, single=False)
        except clipedit.Skip as e:
            last = e
            continue
        out["clips"].append(c.id)
        out["created"] += r.pop("created", [])
        out["removed"] += r.pop("removed", [])
        for k, v in r.items():
            if isinstance(v, bool):
                out[k] = out.get(k, False) or v
            elif isinstance(v, (int, float)) and k in ("hits", "moved", "markers", "on_grid"):
                out[k] = out.get(k, 0) + v
            else:
                out.setdefault(k, {})
                if isinstance(out[k], dict):
                    out[k][c.id] = v
    if not out["clips"]:
        raise ValueError(f"{op} applied to none of the clips: {last}" if last else f"{op} applied to none of the clips")
    return out


def _clip_op(p: Project, t, c: Clip, op: str, kw: dict, single: bool) -> dict:
    """One op on one clip. single=True keeps clip_edit's long-standing answer shapes; else ids in created/removed."""
    res: dict = {"clip": c.id} if single else {}
    by = float(kw["by"] or 0)
    if op in ("move", "copy") and kw["to"] is not None:
        by += p.pos(kw["to"]) - c.start
    if op == "move":
        clipedit.move(p, t, c, by, kw["track"], kw["rows"])
    elif op == "copy":
        n = clipedit.copy(p, t, c, by, kw["track"], kw["rows"])
        res["created"] = [{"clip": n.id, "start": p.fmt_pos(n.start)}] if single else [n.id]
    elif op == "duplicate":
        made = []
        for i in range(int(kw["times"])):
            n = Clip.from_json(c.to_json())
            n.id = p.new_id("c")
            n.start = c.start + c.length * (i + 1)
            t.clips.append(n)
            made.append({"clip": n.id, "start": p.fmt_pos(n.start)} if single else n.id)
        res["created"] = made
    elif op == "resize":
        n = p.dur(kw["length"])
        if n <= 0:
            raise ValueError("length must be > 0 beats")
        warp.cut_end(p, c, n)
        c.length = n
    elif op == "split":
        a = p.pos(kw["at"])
        if not c.start < a < c.end:
            raise clipedit.Skip("split point must be inside the clip")
        n = tracking.split_clip(p, t, c, a)
        res["created"] = n.id if single else [n.id]
    elif op == "trim":
        if kw["at"] is None:
            raise ValueError("trim needs at (the new left edge)")
        res.update(clipedit.trim(p, t, c, p.pos(kw["at"])))
    elif op == "delete":
        t.clips.remove(c)
        if not single:
            res["removed"] = [c.id]
    elif op == "rename":
        c.name = kw["name"] or c.name
    elif op in ("mute", "unmute"):
        c.muted = op == "mute"
    elif op in ("quantize", "slice"):
        grid = p.dur(kw["grid"]) if kw["grid"] is not None else 0.25
        if grid <= 0:
            raise ValueError("grid must be > 0 beats")
        strength = min(1.0, max(0.0, float(kw["strength"])))
        swing = min(1.0, max(0.0, float(kw["swing"] or 0)))
        if op == "slice":
            if c.kind != "audio":
                raise clipedit.Skip("slice is for audio clips")
            sl, n = clipedit.slice_clip(p, t, c, float(kw["sensitivity"]))
            res.update(hits=n, created=[s.id for s in sl[1:]])
        elif c.kind == "midi":
            res["moved"] = clipedit.quantize_midi(c, grid, strength, swing, bool(kw["ends"]), kw["notes"])
        else:
            res.update(warp.quantize(p, c, grid, strength, swing, float(kw["sensitivity"])))
    elif op == "warp":
        if c.kind != "audio":
            raise clipedit.Skip("hit markers are for audio clips")
        m = kw["markers"]
        if m == "hits":
            res.update(warp.detect(p, c, float(kw["sensitivity"])))
        elif isinstance(m, (list, tuple)):
            c.warp = warp.clean(c, m)
            res["markers"] = len(c.warp)
        else:
            raise ValueError('warp needs markers: [[file second, beat in the clip], ...], [] to clear, or "hits"')
    elif op == "fade":
        res.update(clipedit.fade(p, c, kw["fade_in"], kw["fade_out"]))
    elif op == "gain":
        res.update(clipedit.gain(c, kw["gain_db"]))
    elif op == "stretch":
        bpm, pitch = kw["bpm"], kw["pitch"]
        if c.kind != "audio":
            raise clipedit.Skip("stretch is for audio clips (bpm = the tempo the audio was played at, pitch = "
                                "semitones)")
        if bpm is None and pitch is None:
            raise ValueError("stretch needs bpm (the tempo the audio was played at, 0 = stop following the "
                             "tempo) and/or pitch (semitones, -24..24)")
        new_bpm, new_pitch = _stretch_args(c.bpm if bpm is None else bpm, c.pitch if pitch is None else pitch)
        if new_bpm != c.bpm:  # keep the same stretch of source audio: its length in beats changes
            tm = p.tempo_map()
            secs = c.length * 60 / c.bpm if c.bpm else tm.sec(c.end) - tm.sec(c.start)
            n = secs * new_bpm / 60 if new_bpm else tm.beat(tm.sec(c.start) + secs) - c.start
            warp.rebpm(p, c, new_bpm, n)
            c.length = n
        c.bpm, c.pitch = new_bpm, new_pitch
        res.update(bpm=c.bpm, pitch=c.pitch, length_beats=round(c.length, 3))
    else:
        raise ValueError(f"Unknown clip op {op!r}")
    return res


def comp(track: str, start, end, use: int, project: str | None = None, group: bool = False) -> dict:
    """Choose which recording pass is heard on a track between two positions (comping). Each time round a loop
    while recording, and each new recording over old material, is a pass (`pass` in project_info's clips; 0 = what
    was there before any recording). use: the pass to hear from start to end; every other clip in that stretch is
    muted, cut at the edges where it runs past them. Nothing is deleted: comp again to change your mind.
    group: the tracks recorded together with that pass (the mics of a drum kit, a keyboard played with them)
    follow, each to its own pass of the same time round."""
    with _Edit(project) as p:
        t = p.track(track)
        a, b = p.pos(start), p.pos(end)
        also = tracking.mates(p, t, a, b, int(use)) if group else []
        res = tracking.comp(p, t, a, b, int(use))
        if also:
            res["with"] = {o.name: tracking.comp(p, o, a, b, lane)["heard"] for o, lane in also}
    return {"track": t.id, **res}


def arrange(op: str, start, end, to=None, tracks: list | None = None, project: str | None = None,
            mode: str = "replace") -> dict:
    """Song-level editing across tracks (notes, CC, audio clips, automation; markers, tempo changes, loop region,
    song length and the chord track too when no `tracks` filter is given; copy takes the chord track along in
    replace mode):
    copy(start, end, to[, mode]) - copy a section (e.g. verse) to another position. mode="replace" (default)
        clears the destination's notes/CC first; mode="merge" layers the copy on top of what's there
    move(start, end, to) | insert(start, end) - open a gap of end-start beats at start, pushing later material
    delete(start, end) - remove a section and close the gap | clear(start, end) - empty a section
    """
    if mode not in ("replace", "merge"):
        raise ValueError("mode must be 'replace' or 'merge'")
    with _Edit(project) as p:
        s, e = p.pos(start), p.pos(end)
        span = e - s
        sel = [p.track(x) for x in tracks] if tracks else p.tracks
        for t in sel:
            if t.kind == "bus":
                continue
            if op in ("copy", "move"):
                d = p.pos(to)
                grabbed, gcc = [], {}
                for c in t.clips:
                    if c.kind != "midi":
                        continue
                    for n in c.notes:
                        a = c.start + n.start
                        if s - 1e-9 <= a < e - 1e-9:
                            grabbed.append(Note(n.pitch, a - s, min(n.dur, e - a + 8), n.vel))
                    for k, pts in c.cc.items():
                        gcc.setdefault(k, []).extend([[c.start + b - s, v] for b, v in pts if s <= c.start + b < e])
                if op == "move":
                    _clear(t, s, e)
                if op == "copy" and mode == "replace":
                    _clear(t, d, d + span, audio=False)
                if grabbed or gcc:
                    c = _clip_for(p, t, d, d + span)
                    for n in grabbed:
                        c.notes.append(Note(n.pitch, n.start + d - c.start, n.dur, n.vel))
                    for k, pts in gcc.items():
                        c.cc.setdefault(k, []).extend([[b + d - c.start, v] for b, v in pts])
                    edit.trim_overlaps(c.notes)
                    c.sort()
            elif op == "insert":
                for c in t.clips:
                    if c.start >= s - 1e-9:
                        c.start += span
                    elif c.end > s:
                        for n in c.notes:
                            if c.start + n.start >= s - 1e-9:
                                n.start += span
                        for pts in c.cc.values():
                            for pt in pts:
                                if c.start + pt[0] >= s:
                                    pt[0] += span
                        c.length += span
            elif op in ("delete", "clear"):
                _clear(t, s, e)
                if op == "delete":
                    for c in list(t.clips):
                        if c.start >= e - 1e-9:
                            c.start -= span
                        elif c.end > e:
                            for n in c.notes:
                                if c.start + n.start >= e - 1e-9:
                                    n.start -= span
                            c.length -= min(span, max(0.0, c.end - s))
            else:
                raise ValueError("op must be copy, move, insert, delete or clear")
        if not tracks and (op == "move" or (op == "copy" and mode == "replace")):
            got = harm.grab(p.chord_track, s, e)
            if got:
                d = p.pos(to)
                if op == "move":
                    p.chord_track = harm.cut(p.chord_track, s, e)
                p.chord_track = harm.put(p.chord_track, [{**x, "at": x["at"] + d} for x in got], d, d + span)
        if op in ("insert", "delete"):
            lanes = []
            for t in ([p.track(x) for x in tracks] if tracks else p.tracks):
                lanes += [t.automation] + [d.automation for d in [t.instrument, *t.fx] if d is not None]
            if not tracks:
                lanes += [d.automation for d in p.master.get("fx", []) if isinstance(d, Device)]
            for auto in lanes:
                for lane, pts in list(auto.items()):
                    auto[lane] = _shift_lane(pts, s, e, op)
            if not tracks:
                _shift_timeline(p, s, e, op)
        for t in p.tracks:
            t.clips = [c for c in t.clips if c.length > 1e-6]
    return {"op": op, "range": f"{p.fmt_pos(s)} - {p.fmt_pos(e)}", "length_bars": round(p.end / p.beats_per_bar, 2)}


def _lane_value(pts: list, at: float):
    """A lane's value at a beat (a text value, a plugin's shown setting, holds until the next point)."""
    pts = sorted(pts, key=lambda q: q[0])
    if at <= pts[0][0]:
        return pts[0][1]
    for (b0, v0), (b1, v1) in zip(pts, pts[1:]):
        if b0 <= at <= b1:
            if isinstance(v0, str) or isinstance(v1, str):
                return v1 if at >= b1 else v0
            return v0 if b1 - b0 < 1e-9 else v0 + (v1 - v0) * (at - b0) / (b1 - b0)
    return pts[-1][1]


def _shift_lane(pts: list, s: float, e: float, op: str) -> list:
    """Automation points (linear) after inserting a gap at s (held at the value there) or deleting [s, e)."""
    if not pts:
        return pts
    span = e - s
    if op == "insert":
        v = _lane_value(pts, s)
        out = [[b, x] for b, x in pts if b < s - 1e-9] + [[b + span, x] for b, x in pts if b >= s - 1e-9]
        if pts[0][0] < s < pts[-1][0] + 1e-9 or any(abs(b - s) < 1e-9 for b, _ in pts):
            out += [[s, v], [s + span, v]]
    else:
        v = _lane_value(pts, e)
        has_after = any(b >= e - 1e-9 for b, _ in pts)
        out = [[b, x] for b, x in pts if b < s - 1e-9] + [[b - span, x] for b, x in pts if b >= e - 1e-9]
        if has_after and pts[0][0] < e:
            out.append([s, v])
    dedup: dict[float, float] = {}
    for b, x in sorted(out, key=lambda q: q[0]):
        dedup[round(b, 9)] = x
    return [[b, x] for b, x in sorted(dedup.items())]


def _shift_timeline(p: Project, s: float, e: float, op: str) -> None:
    """Move markers, tempo changes, the loop region, the explicit song length and the chord track with an
    insert/delete."""
    span = e - s
    p.chord_track = harm.shift(p.chord_track, s, e, op)
    if op == "insert":
        for m in p.markers:
            if m["at"] >= s - 1e-9:
                m["at"] += span
        for tc in p.tempo_changes:
            if tc[0] >= s - 1e-9:
                tc[0] += span
        if p.loop:
            if p.loop["start"] >= s - 1e-9:
                p.loop["start"] += span
            if p.loop["end"] > s + 1e-9:
                p.loop["end"] += span
        if p.length is not None and p.length > s + 1e-9:
            p.length += span
        return
    bpm_after = p.tempo_map().bpm_at(e)
    p.markers = [m for m in p.markers if not (s - 1e-9 <= m["at"] < e - 1e-9)]
    for m in p.markers:
        if m["at"] >= e - 1e-9:
            m["at"] -= span
    kept = [tc for tc in p.tempo_changes if tc[0] < s - 1e-9]
    later = [[tc[0] - span, tc[1]] for tc in p.tempo_changes if tc[0] >= e - 1e-9]
    p.tempo_changes = kept + later
    if abs(p.tempo_map().bpm_at(s) - bpm_after) > 1e-6:
        p.tempo_changes = sorted([tc for tc in p.tempo_changes if abs(tc[0] - s) > 1e-9] + [[s, bpm_after]])

    def moved(b: float) -> float:
        return b if b <= s else (s if b < e else b - span)

    if p.loop:
        p.loop = {"start": moved(p.loop["start"]), "end": moved(p.loop["end"])}
        if p.loop["end"] - p.loop["start"] < 1e-6:
            p.loop = None
    if p.length is not None:
        p.length = moved(p.length)


def _clear(t: Track, s: float, e: float, audio: bool = True) -> None:
    for c in list(t.clips):
        if c.end <= s or c.start >= e:
            continue
        if c.kind == "audio":
            if audio and c.start >= s and c.end <= e:
                t.clips.remove(c)
            continue
        c.notes = [n for n in c.notes if not (s - 1e-9 <= c.start + n.start < e - 1e-9)]
        for k in c.cc:
            c.cc[k] = [pt for pt in c.cc[k] if not (s <= c.start + pt[0] < e)]
        if not c.notes and c.start >= s and c.end <= e:
            t.clips.remove(c)


def _file_digest(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _audio_dest(folder: Path, src: Path) -> Path:
    """Where to copy an imported file: reuse an identical copy already in the project, else a free name
    (tone.wav, tone-2.wav, ...) so different recordings with the same filename never collide."""
    folder.mkdir(parents=True, exist_ok=True)
    digest = None
    for i in range(1, 10000):
        cand = folder / (src.name if i == 1 else f"{src.stem}-{i}{src.suffix}")
        if not cand.exists():
            return cand
        try:
            if cand.resolve() == src.resolve():
                return cand
        except OSError:
            pass
        if cand.stat().st_size == src.stat().st_size:
            digest = digest or _file_digest(src)
            if _file_digest(cand) == digest:
                return cand
    raise FileExistsError(f"Too many files named like {src.name} in {folder}")


def audio_import(track: str, file: str, at=0, project: str | None = None, copy: bool = True, gain_db: float = 0.0,
                 fade_in: float = 0.0, fade_out: float = 0.0, bpm: float | None = None, pitch: float = 0.0) -> dict:
    """Place an audio file on an audio track. bpm: the tempo it was played at, so it follows the project's
    tempo (pitch kept); pitch: transpose in semitones (length kept)."""
    import soundfile as sf
    bpm, pitch = _stretch_args(bpm, pitch)
    with _Edit(project) as p:
        t = p.track(track)
        if t.kind != "audio":
            raise ValueError(f"Track '{t.name}' is not an audio track (create one with kind='audio')")
        src = Path(file)
        if not src.exists():
            raise FileNotFoundError(file)
        rel = src
        if copy:
            dst = _audio_dest(p.root / "audio", src)
            if not dst.exists():
                shutil.copy2(src, dst)
            rel = Path("audio") / dst.name
        info = sf.info(str(src))
        s = p.pos(at)
        tm = p.tempo_map()
        length = info.duration * bpm / 60 if bpm else tm.beat(tm.sec(s) + info.duration) - s
        c = Clip(id=p.new_id("c"), kind="audio", name=src.stem, start=s, length=length, file=str(rel).replace("\\", "/"),
                 gain_db=gain_db, fade_in=fade_in, fade_out=fade_out, bpm=bpm, pitch=pitch)
        t.clips.append(c)
    return {"clip": c.id, "length_beats": round(length, 3), "duration_s": round(info.duration, 2)}


def _stretch_args(bpm, pitch) -> tuple[float | None, float]:
    """Validated (bpm or None, pitch) for an audio clip's stretch; bpm 0/None = don't follow the tempo."""
    try:
        bpm = float(bpm) if bpm else None
        pitch = float(pitch or 0)
    except (TypeError, ValueError):
        raise ValueError("bpm and pitch must be numbers: bpm = the tempo the audio was played at (20-400, 0 = "
                         "don't follow the tempo), pitch = semitones (-24..24)") from None
    if bpm is not None and not 20 <= bpm <= 400:
        raise ValueError(f"bpm {bpm:g} is out of range: pass the tempo the audio was played at (20-400), or 0 "
                         f"to stop following the project tempo")
    if not -24 <= pitch <= 24:
        raise ValueError(f"pitch {pitch:g} is out of range: pass semitones between -24 and 24")
    return bpm, pitch


def midi_import(file: str, at=0, project: str | None = None, instrument=None) -> dict:
    """Import a MIDI file: one new track per MIDI track/channel with notes and CCs."""
    import mido
    mf = mido.MidiFile(file)
    tpb = mf.ticks_per_beat
    with _Edit(project) as p:
        base = p.pos(at)
        made = []
        for i, mt in enumerate(mf.tracks):
            tick = 0
            name = None
            open_: dict = {}
            notes: list[Note] = []
            ccs: dict[str, list] = {}
            for msg in mt:
                tick += msg.time
                b = tick / tpb
                if msg.type == "track_name":
                    name = msg.name
                elif msg.type == "note_on" and msg.velocity > 0:
                    open_.setdefault(msg.note, []).append((b, msg.velocity))
                elif msg.type in ("note_off", "note_on") and open_.get(msg.note):
                    on, v = open_[msg.note].pop(0)
                    notes.append(Note(msg.note, on, max(1e-3, b - on), v))
                elif msg.type == "control_change":
                    ccs.setdefault(str(msg.control), []).append([b, msg.value])
                elif msg.type == "pitchwheel":
                    ccs.setdefault("bend", []).append([b, msg.pitch / 8191])
            if not notes:
                continue
            tname = name or f"MIDI {i + 1}"
            while any(t.name.lower() == tname.lower() for t in p.tracks):
                tname += "'"
            t = Track(id=p.new_id("t"), name=tname, instrument=parse_device(instrument) if instrument else None)
            end = max(n.end for n in notes)
            c = _clip_for(p, t, base, base + end, tname)
            for n in notes:
                c.notes.append(Note(n.pitch, n.start + base - c.start, n.dur, n.vel))
            c.cc = {k: [[b + base - c.start, v] for b, v in pts] for k, pts in ccs.items()}
            p.tracks.append(t)
            made.append({"track": t.id, "name": tname, "notes": len(notes)})
    return {"tracks": made}


def midi_export(path: str | None = None, project: str | None = None) -> dict:
    p = load(project)
    out = Path(path) if path else p.path / "renders" / f"{engine._safe(p.name)}.mid"
    return {"file": engine.export_midi(p, out)}


# ---- theory -----------------------------------------------------------------------------------------------------------

def theory_info(scale: str | None = None, chord: str | None = None, progression: str | None = None,
                key: str | None = None, range: str | None = None, chords_in_key: str | None = None,
                sevenths: bool = False, project: str | None = None) -> dict:
    out: dict = {}
    if scale:
        out["scale"] = theory.describe_scale(theory.Key(scale))
    if chords_in_key:
        k = theory.Key(chords_in_key)
        romans = ["I", "II", "III", "IV", "V", "VI", "VII"]
        out["chords_in_key"] = dict(zip(romans, theory.diatonic_chords(k, sevenths)))
    if chord:
        c = theory.parse_chord(chord)
        out["chord"] = {"symbol": chord, "notes": [theory.SHARP_NAMES[pc] for pc in c.pcs]}
    if progression:
        if key is None:
            try:
                key = load(project).key
            except Exception:  # noqa: BLE001 - no project open; default to C major
                key = "C major"
        k = theory.Key(key)
        prog = theory.parse_progression(progression, k)
        names = theory.FLAT_NAMES if k.flats else theory.SHARP_NAMES
        out["progression"] = [{"chord": c.symbol, "root": names[c.root], "notes": [names[pc] for pc in c.pcs]}
                              if c is not None else {"chord": "N.C."} for c, _ in prog]
    if range:
        r = theory.range_of(range)
        if not r:
            out["range"] = f"unknown instrument; known: {', '.join(sorted(theory.RANGES))}"
        else:
            out["range"] = {"instrument": range, "full": f"{theory.note_name(r[0])}-{theory.note_name(r[1])}",
                            "comfortable": f"{theory.note_name(r[2])}-{theory.note_name(r[3])}"}
    return out


# ---- library -----------------------------------------------------------------------------------------------------------

def library_status() -> dict:
    reg = plugins.load_registry()
    inst = [p["name"] for p in reg["plugins"] if p["kind"] == "instrument"]
    fx = [p["name"] for p in reg["plugins"] if p["kind"] == "effect"]
    patches = plugins.list_patches()
    sfz = plugins.find_sfz()
    return {
        "library": str(config.HOME),
        "vst3_instruments": inst,
        "vst3_effects": fx,
        "patches": [{"id": m["id"], "name": m["name"], "plugin": m["plugin"], "tags": m.get("tags", [])} for m in patches],
        "sfz_instruments": len(sfz),
        "builtin_synths": [s for s in synths.SYNTHS if s != "drums"],
        "drum_kits": [k["id"] for k in drumkits.kits()],
        "builtin_effects": list(synths.FX),
        "eq_engines": {k: ("built-in" if not v else v if eqmap.plugin_entry(k) else f"{v} (not installed)")
                       for k, v in eqmap.ENGINES.items()},
        "notes": ([] if patches else ["No patches yet: VST3 instruments like HALion Sonic start empty. Ask the user to "
                                      "capture patches (patch_capture opens the plugin window to pick a sound)."])
                 + ([] if sfz else ["No SFZ libraries installed in library/instruments (see README for free ones)."]),
    }


def plugins_list(kind: str | None = None, query: str | None = None) -> dict:
    reg = plugins.load_registry()
    q = (query or "").lower()
    items = [{"name": p["name"], "kind": p["kind"], "host": p["host"]} for p in reg["plugins"]
             if (not kind or p["kind"] == kind) and q in p["name"].lower()]
    return {"plugins": items, "failed": len(reg.get("failed", []))}


def plugins_scan(force: bool = False, retry_failed: bool = False) -> dict:
    return plugins.scan(force=force, retry_failed=retry_failed)


def plugin_params(device: str, query: str | None = None, limit: int = 120) -> dict:
    """Parameters of a VST3 plugin (or a patch: 'patch:<id>') with current values and display text."""
    dev = parse_device(device, instrument=False)
    return _params_of(engine.resolve_device(dev, Project("tmp"), False), query, limit)


def device_params(track: str, slot: str | int, project: str | None = None, query: str | None = None,
                  limit: int = 5000) -> dict:
    """A plugin's parameters as one device of the project has them: its own saved state and settings applied, so
    each text is what that device shows. slot: "inst" or the effect's place in the chain."""
    p = load(project)
    if str(slot) == "inst":
        dev, inst = p.track(track).instrument, True
    else:
        dev, inst = _fx_at(_fx_chain(p, track), track, int(slot)), False
    if dev is None or dev.type != "vst3":
        raise ValueError("not a plugin")
    spec = engine.resolve_device(Device(**{**dev.__dict__, "bypass": False, "automation": {}}), p, inst)
    return _params_of(spec, query, limit)


def _params_of(spec: dict, query: str | None, limit: int) -> dict:
    config.HOME.mkdir(parents=True, exist_ok=True)
    jf = config.HOME / f".params_{os.getpid()}.json"
    jf.write_text(json.dumps({"device": spec, "query": query, "limit": limit}), encoding="utf-8")
    try:
        return plugins.run_worker("params", str(jf), timeout=180)
    finally:
        jf.unlink(missing_ok=True)


def patches_list(query: str | None = None, kind: str | None = None, plugin: str | None = None) -> dict:
    return {"patches": [{k: m.get(k) for k in ("id", "name", "plugin", "kind", "tags", "description", "range",
                                                "dynamics_cc", "drum_map", "channel") if m.get(k) is not None}
                        for m in plugins.list_patches(query, kind, plugin)]}


def patch_capture(plugin: str, name: str, tags: list | None = None, description: str = "",
                  base_patch: str | None = None, role: str | None = None, dynamics_cc: int | None = None,
                  drum_map: dict | None = None, patch_id: str | None = None) -> dict:
    """Opens the plugin window on the user's screen. The user picks/tweaks a sound and closes the window;
    the plugin state is saved as a reusable patch. Requires the user at the computer."""
    extra = {k: v for k, v in (("role", role), ("dynamics_cc", dynamics_cc), ("drum_map", drum_map)) if v is not None}
    meta = plugins.capture(plugin, name, tags, description, patch_id, base_patch, extra=extra)
    try:
        meta["audition"] = audition(f"patch:{meta['id']}", phrase="drums" if drum_map or "drums" in (tags or []) else "auto")
        if meta["audition"].get("silent"):
            meta["warning"] = "the captured patch is silent - was a program loaded before closing the window?"
        plugins.save_patch({k: v for k, v in meta.items() if k not in ("warning",)})
    except Exception as e:  # noqa: BLE001 - the patch is saved either way
        meta["audition_error"] = str(e)
    return meta


def patch_import(plugin: str, preset_file: str, name: str, tags: list | None = None, description: str = "",
                 role: str | None = None) -> dict:
    extra = {"role": role} if role else None
    return plugins.import_preset(plugin, preset_file, name, tags, description, extra=extra)


def patch_import_folder(plugin: str, folder: str, tags: list | None = None, role: str | None = None) -> dict:
    return plugins.import_folder(plugin, folder, tags, role)


def patch_update(patch_id: str, name: str | None = None, tags: list | None = None, description: str | None = None,
                 role: str | None = None, dynamics_cc: int | None = None, drum_map: dict | None = None,
                 range: list | None = None, channel: int | None = None) -> dict:
    if channel is not None and not 1 <= channel <= 16:
        raise ValueError("channel must be 1-16")
    meta = plugins.get_patch(patch_id)
    for k, v in (("name", name), ("tags", tags), ("description", description), ("role", role),
                 ("dynamics_cc", dynamics_cc), ("drum_map", drum_map), ("range", range), ("channel", channel)):
        if v is not None:
            meta[k] = v
    return plugins.save_patch(meta)


def patch_delete(patch_id: str) -> dict:
    plugins.delete_patch(patch_id)
    return {"deleted": patch_id}


def synths_list(old: bool = False) -> dict:
    return synths.catalog(bool(old))


# ---- finding a sound by what it sounds like (sounds.py) ----

def sounds_find(want: str = "", like: str | None = None, beside: list | None = None, together: int | None = None,
                plays: str | None = None, source: str | None = None, favourites: bool = False, count: int = 8) -> dict:
    from . import sounds
    return sounds.find(want or "", like, beside, together, plays, source, bool(favourites), count)


def sounds_scan(action: str = "state") -> dict:
    """action: state | start | stop. The scan runs in the background, in its own process."""
    from . import sounds
    if action not in ("state", "start", "stop"):
        raise ValueError("action: state, start or stop")
    return {"state": sounds.scan_state, "start": sounds.scan_start, "stop": sounds.scan_stop}[action]()


def sounds_favourite(sound: str, on: bool = True) -> dict:
    from . import sounds
    return sounds.favourite(sound, bool(on))


def sounds_about(sound: str) -> dict:
    from . import sounds
    return sounds.about(sound)


# ---- drum kits (drumkits.py) ----

def drum_kits(kit: str | None = None, piece: str | None = None, track: str | None = None, save: str | None = None,
              delete: str | None = None, project: str | None = None) -> dict:
    """The built-in drum kits and sounds. Nothing given: every kit by style. kit / track: what each slot plays.
    piece: the sounds there are for it. track + save: keep that track's kit as one of your own."""
    if delete:
        return drumkits.delete(delete)
    if piece:
        by: dict[str, dict] = {}
        for s in drumkits.sounds(piece):
            by.setdefault(s["family"], {})[s["id"]] = s["about"]
        return {"piece": piece, "sounds": by}
    if track or save:
        t = load(project).track(track) if track else None
        if t is None or t.instrument is None or t.instrument.type != "kit":
            raise ValueError("name a track that plays a kit:<name> instrument")
        if save:
            return {"saved": drumkits.save(save, t.instrument.name, t.instrument.params)}
        kit, params = t.instrument.name, t.instrument.params
    elif kit:
        params = {}
    else:
        styles: dict[str, dict] = {}
        for k in drumkits.kits():
            styles.setdefault(k["style"], {})[k["id"]] = k["about"]
        return {"kits": styles, "pieces": list(drumkits.SLOTS), "dials": {k: v[3] for k, v in drumkits.DIALS.items()}}
    rows = drumkits.layout(kit, params)
    return {"kit": kit, "slots": {r["slot"]: r["sound"] or "off" for r in rows}, **({"changed": params} if params else {})}


def drum_catalog() -> dict:
    """Everything the kit picker shows: kits, sounds, slots and dials."""
    kits = [{**k, "pieces": {r["slot"]: r["sound"] for r in drumkits.layout(k["id"])}} for k in drumkits.kits()]
    return {"kits": kits, "sounds": drumkits.sounds(), "default": drumbook.DEFAULT_KIT,
            "slots": [{"slot": k, "label": v[0], "piece": v[2], "notes": list(v[1])} for k, v in drumkits.SLOTS.items()],
            "dials": [{"id": k, "min": v[0], "max": v[1], "default": v[2], "about": v[3]} for k, v in drumkits.DIALS.items()]}


def drum_layout(kit: str, params: dict | None = None) -> dict:
    """What each slot of a kit plays with a track's settings over it."""
    return {"slots": drumkits.layout(kit, params)}


def drum_save(name: str, kit: str, params: dict | None = None) -> dict:
    return drumkits.save(name, kit, params)


def drum_delete(name: str) -> dict:
    return drumkits.delete(name)


def sfz_list(query: str | None = None) -> dict:
    files = plugins.find_sfz(query)
    return {"sfz": files[:200], "total": len(files)}


def sfz_info(path: str) -> dict:
    import difflib
    from . import sfz
    p = Path(str(path).removeprefix("sfz:"))
    if not p.exists():
        for base in config.load_config().get("sample_dirs", []):
            if base and (Path(base) / p).exists():
                p = Path(base) / p
                break
        else:
            files = plugins.find_sfz(limit=100000)
            close = difflib.get_close_matches(str(p), files, n=5, cutoff=0.4)
            by_name = {Path(f).name.lower(): f for f in files}
            close += [by_name[n] for n in difflib.get_close_matches(p.name.lower(), list(by_name), n=5, cutoff=0.4)
                      if by_name[n] not in close]
            hint = f" Closest: {', '.join(close[:5])}." if close else ""
            raise FileNotFoundError(f"No SFZ {str(path)!r}.{hint} Call sfz_list(query) for real paths.")
    d = sfz.describe(p)
    d["range_names"] = f"{theory.note_name(d['range'][0])}-{theory.note_name(d['range'][1])}"
    d["keyswitch_names"] = [theory.note_name(k) for k in d["keyswitches"]]
    return d


def audition(instrument, phrase: str = "auto", out: str | None = None, tempo: float = 100) -> dict:
    """Render a short test phrase through an instrument ('patch:<id>', 'synth:pad', 'sfz:<path>', 'vst3:<name>').
    phrase: auto | chords | melody | bass | drums | any TTN text. Returns level/brightness stats and the file."""
    import numpy as np
    import soundfile as sf
    if isinstance(instrument, str) and instrument.startswith("preset:"):  # only listened to: no patch is made of it
        from . import sounds
        dev, label = sounds.preset_device(instrument), instrument
    else:
        dev = parse_device(instrument)
        label = dev.label()
    tmp = config.HOME / "audition"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    p = Project(name="audition", tempo=tempo, path=tmp)
    t = Track(id="t1", name="inst", instrument=dev)
    texts = {
        "chords": "(C3 G3 E4):h!70 (A2 E3 C4):h | (F2 C3 A3):h!85 (G2 D3 B3):h!100 | (C3 G3 E4 C5):w!90",
        "melody": "C4:e!60 D4 E4 F4 G4 A4 B4 C5 | D5:q!90 C5 B4 G4 | C5:w!110",
        "bass": "C2:q!100 C2:e C3 G2:q E2 | F2:q F2:e F3 C2:q G2 | C2:w",
        "drums": "C2:q!100 F#2:e F#2 D2:q F#2 | C2:e C2 F#2:e A#2 D2:q C#3",
    }
    if phrase == "auto" and dev.type in ("kit", "drum"):
        phrase = "drums" if dev.type == "kit" else "bass"
    if phrase == "auto":
        lo_hi = None
        if dev.patch:
            meta = plugins.get_patch(dev.patch)
            if meta.get("drum_map") or "drums" in meta.get("tags", []):
                phrase = "drums"
            lo_hi = meta.get("range")
        if phrase == "auto":
            phrase = "chords" if not lo_hi or lo_hi[0] < 48 else "melody"
    try:
        notes, length, _ = notation.parse(texts.get(phrase, phrase))
    except ValueError as e:
        raise ValueError(f"{e}. phrase is TTN as in write: velocity !40 or !mf (not v40); "
                         "@beat is its own token, not a modifier.") from None
    t.clips.append(Clip(id="c1", start=0, length=max(length, 4), notes=notes))
    p.tracks.append(t)
    p.tail = 2.0
    p.save(snapshot=False)
    r = engine.Renderer(p)
    rep = r.run()
    mix = r.master
    res = {"instrument": label, "phrase": phrase, **analysis.stem_stats(mix), "warnings": rep["warnings"]}
    res["silent"] = float(np.abs(mix).max(initial=0)) < 1e-4
    if not res["silent"]:
        from scipy.signal import welch
        f, pw = welch(mix.mean(axis=0), p.sample_rate, nperseg=4096)
        res["brightness_hz"] = int((f * pw).sum() / max(pw.sum(), 1e-12))
    dest = Path(out) if out else config.HOME / "auditions" / f"{plugins.slug(label)}.wav"
    dest.parent.mkdir(parents=True, exist_ok=True)
    peak = float(np.abs(mix).max(initial=0))
    sf.write(str(dest), (mix / max(peak, 1e-9) * 0.89 if peak > 0.89 else mix).T, p.sample_rate, subtype="PCM_24")
    res["file"] = str(dest)
    return res


# ---- render & review ---------------------------------------------------------------------------------------------------

def _takes_left_out(path: Path, rep: dict) -> None:
    """An export of the session does not contain work that is still in takes (seen live: a final mix went out
    without a part that had been handed in and never auditioned). Say so where the caller reads warnings."""
    try:
        from . import takes
        left = [t for t in takes.take_pending(str(path))["takes"] if t["changes"]]
    except Exception:  # noqa: BLE001 - a board that cannot be read must not fail a render
        return
    if not left:
        return
    rep["not_in_this_render"] = [f"{t['take']} ({t['seat']}) {t['name']}: {t['status']}" for t in left]
    n = len(left)
    rep.setdefault("warnings", []).append(
        f"{n} take{'s' if n != 1 else ''} with work in {'them' if n != 1 else 'it'} "
        f"{'are' if n != 1 else 'is'} not in this export ({', '.join(t['take'] for t in left)}): accept, return or "
        f"discard {'each' if n != 1 else 'it'} first, or leave {'them' if n != 1 else 'it'} out on purpose.")


def _brief_seconds(p: Project, v) -> tuple[float, float] | None:
    """The length a brief asks for as a (shortest, longest) span in seconds: "about 2 minutes", "1:30", "60-90 s",
    "32 bars", 90. A single value gets 15% either way. None when it says no length."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) * 0.85, float(v) * 1.15
    s = str(v or "").lower()
    unit = {"min": 60.0, "sec": 1.0, "s": 1.0, "bar": p.tempo_map().sec(p.beats_per_bar)}
    u = r"(min|sec|s\b|bar)"
    m = re.search(r"(\d+):([0-5]\d)", s)
    if m:
        x = int(m.group(1)) * 60 + int(m.group(2))
        return x * 0.85, x * 1.15
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)\s*" + u, s)
    if m:
        k = unit[m.group(3)]
        return float(m.group(1)) * k * 0.95, float(m.group(2)) * k * 1.05
    m = re.search(r"(\d+(?:\.\d+)?)\s*" + u, s)
    if m:
        x = float(m.group(1)) * unit[m.group(2)]
        return x * 0.85, x * 1.15
    return None


def _delivery(p: Project, r, rep: dict) -> dict:
    """Checks an export of the session against what was asked for: length, loop, every part present, left/right
    balance, a one-shot's tail dying away, the loop seam. Warnings only: the caller decides."""
    import numpy as np
    out: list[str] = []
    looped = any(str(f).endswith(".loop.json") for f in rep.get("files", []))
    tm = p.tempo_map()
    secs = tm.sec(p.loop["end"]) - tm.sec(p.loop["start"]) if p.loop and looped else tm.sec(p.end)
    want = _brief_seconds(p, p.brief.get("length")) if p.brief.get("length") is not None else None
    if want and not want[0] <= secs <= want[1]:
        out.append(f"length {secs:.0f} s{' (the loop)' if looped else ''}; the brief asks for "
                   f"{p.brief.get('length')!s}")
    said = " ".join(str(v) for k, v in p.brief.items() if k not in ("style", "style2")).lower()
    if re.search(r"\bloop", said) and not re.search(r"\b(no|not a|don't|not) loop", said) and not looped:
        out.append("the brief asks for a loop but this export is not looped: project_set(loop=\"1:1-<bar after the "
                   "last>:1\") and render(loop=\"auto\")")
    playing = engine.soloed_sources(p)
    pre = getattr(r, "pre", {}) or {}
    for t in getattr(r, "p", p).tracks:  # in a loop export, only what the loop plays
        if t.kind == "midi" and not t.mute and t.id in playing and any(c.notes for c in t.clips if not c.muted):
            a = pre.get(t.id)
            if a is None or float(np.abs(a).max(initial=0)) < 1e-4:
                out.append(f"'{t.name}' has notes but is not in the mix")
    mix = getattr(r, "final", None)
    if mix is not None and mix.ndim == 2 and mix.shape[0] == 2 and mix.shape[1]:
        rms = [float(np.sqrt(np.mean(ch ** 2))) for ch in mix]
        if max(rms) > 1e-5:
            lr = max(-60.0, min(60.0, 20 * math.log10(max(rms[0], 1e-9) / max(rms[1], 1e-9))))
            if abs(lr) > 3:
                out.append(f"left is {abs(lr):.1f} dB {'louder' if lr > 0 else 'quieter'} than right: check the pans")
        tail = mix[:, -int(0.5 * p.sample_rate):]
        if not looped and tail.size:
            t_db = 20 * math.log10(max(float(np.sqrt(np.mean(tail ** 2))), 1e-9))
            if t_db > -60:
                out.append(f"the last 0.5 s is still at {t_db:.0f} dB (should be under -60): the end is cut off; "
                           "check reverb decay, or extend length/tail")
    seam = rep.get("loop_seam") or {}
    if looped and seam.get("warning"):
        out.append("loop seam: " + seam["warning"])
    return {"ok": not out, **({"warnings": out} if out else {}), "length_s": round(secs, 1)}


def render(project: str | None = None, out: str | None = None, format: str = "wav", bits: int = 24,
           loop: str = "auto", normalize: bool = True, stems: bool = False, layers: bool = False,
           midi: bool = False) -> dict:
    """Render the mix. out = a folder or a file path (extension picks the format); a relative out is inside the
    project's folder (the session's, for a take). out="cue.mp4" (.mov, .webm): the picture with the music on it.
    Returns files + analysis."""
    p = load(project)
    if out and not Path(out).is_absolute():
        out = str(session_root(p.path) / out)  # not wherever the calling process happens to run
    t0 = time.time()
    film = Path(out) if out and Path(out).suffix.lower() in pic.VIDEO_EXT else None
    if film:  # the picture with the music on it: render the mix one-shot, then put it under the video
        if not p.picture:
            raise ValueError("this project has no picture to export with: set one with picture(file=...)")
        out, loop = str(p.path / "renders" / f"{film.stem}.wav"), "off"
    rep = engine.render_project(p, out, format, int(bits), loop, normalize, stems, layers, midi)
    r = rep.pop("renderer", None)
    if film:
        rep["files"] = [pic.mux(p, rep["files"][0], film)] + list(rep["files"])
    rep["seconds"] = round(time.time() - t0, 1)
    if out and session_root(p.path) == p.path:
        _takes_left_out(p.path, rep)
        try:
            rep["delivery"] = _delivery(p, r, rep)
        except Exception as e:  # noqa: BLE001 - a check that breaks must not lose the export
            rep["delivery"] = {"ok": False, "warnings": [f"delivery check failed: {e}"]}
    (p.path / "renders").mkdir(exist_ok=True)
    (p.path / "renders" / "last.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return rep


def analyze(project: str | None = None, images: bool = True, start=None, end=None) -> dict:
    """Note-level checks + a piano-roll overview PNG (and a spectrogram of the last render). View the PNGs."""
    p = load(project)
    rep = analysis.notes_report(p)
    hw = harm.warnings(p, p.pos(start) if start is not None else None, p.pos(end) if end is not None else None)
    if hw:
        rep["harmony_warnings"] = hw[:12] + ([f"... {len(hw) - 12} more: score() shows them bar by bar"]
                                             if len(hw) > 12 else [])
    if images:
        out = p.path / "renders"
        out.mkdir(exist_ok=True)
        rep["piano_roll_png"] = analysis.piano_roll_png(p, out / "piano_roll.png",
                                                        p.pos(start) if start is not None else None,
                                                        p.pos(end) if end is not None else None)
        last = out / "last.json"
        if last.exists():
            files = json.loads(last.read_text(encoding="utf-8")).get("files", [])
            if files and Path(files[0]).exists() and files[0].endswith((".wav", ".flac", ".ogg")):
                import soundfile as sf
                data, sr = sf.read(files[0], dtype="float32", always_2d=True)
                rep["spectrogram_png"] = analysis.spectrogram_png(data.T, sr, out / "spectrogram.png")
    return rep


def cue_catalog(action: str = "check", soundtrack: str | None = None, cue: str | None = None,
                plan: dict | None = None, theme: str | None = None, project: str | None = None) -> dict:
    """List, check or save cues for one soundtrack (defaults to brief.game). Check a plan before composing with
    key, tempo, meter, palette (roles/device labels), lead, form, rhythm or shape. A score check reads the latter
    three labels from the brief and measures the notes, opening motif and density from the arrangement.
    Save registers the accepted session, even from a take. Reuse its cue ID to refresh it. Give variations the same
    theme to mark intentional similarities. Only shared, available axes contribute to the reported similarity."""
    if action not in {"list", "check", "save"} or (plan is not None and action != "check"):
        raise ValueError("Use list, check (optionally with plan), or save")
    needs_score = action == "save" or (action == "check" and plan is None)
    p = load(project) if (needs_score or not soundtrack or project) else None
    if action == "save" and session_root(p.path) != p.path:
        p = Project.load(session_root(p.path))
    soundtrack = soundtrack or (p.brief.get("game") if p else None)
    if not isinstance(soundtrack, str) or not soundtrack.strip():
        raise ValueError("Pass soundtrack or set brief.game to the soundtrack name")
    sig = cues.plan_signature(plan) if plan is not None else {}
    if needs_score:
        sig = cues.signature(p)
        if action == "save" and "palette" not in sig and not any(
            t.kind == "audio" and not t.mute and any(not c.muted for c in t.clips) for t in p.tracks
        ):
            raise ValueError("Write or import a cue before registering it")
    return cues.catalog(soundtrack, action, cue or (session_root(p.path).name if p else ""), sig, theme)


def phrasing_report(tracks: list[str] | None = None, start: Any = None, end: Any = None, section: str | None = None,
                    compare: str | None = None, grid: float = 0.25, project: str | None = None) -> dict:
    """Measure MIDI articulation, velocity, CC11, sustain and timing against grid (quarter-note beats).
    Tracks default to unmuted MIDI parts. Gaps and overlaps within 350 ms count, touching within 3 ms.
    Compare with another project/take, or compare="session" in a take. Deltas are current minus baseline."""
    if not math.isfinite(grid) or grid <= 0:
        raise ValueError("grid must be a positive number of beats")
    p = load(project)
    s, e = _span(p, start, end, section, through=True)
    selected = [p.track(ref) for ref in tracks] if tracks else [t for t in p.tracks if t.kind == "midi" and not t.mute]
    if any(t.kind != "midi" for t in selected):
        raise ValueError("Phrasing is measured on MIDI tracks")
    rows = [phrasing.measure(p, t, s, e, grid) for t in selected]
    result = {"project": p.name, "revision": p.rev, "grid_beats": grid, "tracks": rows}
    if compare:
        root = session_root(p.path)
        if compare == "session":
            other = Project.load(root)
        elif Path(compare).name == compare and (root / "takes" / compare / "project.json").is_file():
            other = Project.load(root / "takes" / compare)
        else:
            other = load(compare)
        baseline_start, baseline_end = _span(other, start, end, section, through=True)
        same_session = session_root(p.path).resolve() == session_root(other.path).resolve()

        def identity(t):
            return t.id if same_session else t.name.casefold()

        before = {identity(t): t for t in other.tracks if t.kind == "midi" and (tracks or not t.mute)}
        if not same_session:
            names = [t.name.casefold() for t in other.tracks if t.kind == "midi" and (tracks or not t.mute)]
            current_names = [t.name.casefold() for t in selected]
            if len(set(current_names)) != len(current_names) or any(names.count(n) > 1 for n in current_names):
                raise ValueError("Comparing separate projects requires a unique name for each selected MIDI track")
        for t, row in zip(selected, rows):
            old = before.pop(identity(t), None)
            if old is None:
                row["comparison"] = "added"
                continue
            base = phrasing.measure(other, old, baseline_start, baseline_end, grid)
            row["delta"] = {k: round(v - base[k], 2) for k, v in row.items()
                            if type(v) in (int, float) and type(base[k]) in (int, float)}
        result.update(baseline=other.name, baseline_revision=other.rev,
                      baseline_only=[] if tracks else [t.name for t in before.values()])
    return result


def score(start=None, end=None, section: str | None = None, tracks: list | None = None, check: bool = True,
          project: str | None = None) -> dict:
    """Bar-by-bar text score: the chord on each beat (chord track, else inferred from the notes, marked *) and every
    part's notes in TTN, columns lined up by beat, plus harmony warnings (clashes on strong beats, parallel 5ths/8ves
    between bass and lead, voice crossings, parts that disagree with the chord track, unresolved leading tones and 7ths at V-I, a doubled
    leading tone, +6/Neapolitan chords that skip V, leaps a melody can't carry, a loop that closes on V-I) with
    bar:beat and a fix.
    Default range: the whole song, at most 32 bars. Drum tracks are left out unless named in `tracks`."""
    p = load(project)
    s, e = _span(p, start, end, section, through=True)
    song_end = max(p.end, harm.track_end(p))
    if e is None:
        e = min(song_end, s + 32 * p.beats_per_bar)
    if e <= s + 1e-9:
        return {"score": "nothing written yet: no notes and no chord track", "bars": None}
    res = harm.score(p, s, e, tracks, bool(check))
    if e < song_end - 1e-9 and end is None and section is None:
        res["more"] = f"showing to {p.fmt_pos(e)} of {p.fmt_pos(song_end)}: pass start/end for the rest"
    return res


def _mix_references(p: Project, reference: str | None) -> tuple[list[dict], list[str]]:
    """What listen() holds the mix against: the recording asked for (a path, or a reference's number or name), else
    every reference of the brief used for the mix. Also a warning for each one that cannot be read."""
    rows = [r for r in refs.rows(p) if "mix" in r["use"]]
    if reference is not None:
        if refs.known(p, reference):
            rows = [refs.rows(p)[refs._which(p, reference)]]
        else:
            return [{"file": str(reference), "sheet": refs.sheet(p, refs.check(refs.find(p, reference)))}], []
    out, warns = [], []
    for r in rows:
        try:
            s = refs.sheet(p, r["path"])
            why = "there is no such file"
        except (ValueError, OSError) as e:
            s, why = None, str(e)
        if s:
            out.append({"file": r["file"], "sheet": s})
        else:
            warns.append(f"the mix was not compared with the reference {r['file']!r}: {why}")
    return out, warns


def listen(project: str | None = None, reference: str | None = None, probe: bool = True,
           section_bars: int | None = None, tracks: list | None = None, start=None, end=None,
           section: str | None = None) -> dict:
    """Measure what the mix sounds like (the agent's ears): per-section loudness/brightness/width/balance and a
    loudness value per bar, masking between tracks, a check of each track's audio against its notes (with probe
    renders of every pitch it uses), and an optional comparison with a reference recording. start/end or a marker
    section: sections, bar_lufs and masking for that range only."""
    from . import listening
    p = load(project)
    span = None
    if start is not None or end is not None or section:
        s, e = _span(p, start, end, section, through=True)
        span = (s, e if e is not None else max(p.end, p.beats_per_bar))
    t0 = time.time()
    held, missing = _mix_references(p, reference)  # the brief's references anchor every listen
    r = engine.Renderer(p)
    rep = r.run()
    res = listening.report(p, r, references=held, probe=probe,
                           section_bars=int(section_bars) if section_bars else None, tracks=tracks, span=span)
    res["warnings"] = missing + [w for w in rep["warnings"]] + res["warnings"]
    res["seconds"] = round(time.time() - t0, 1)
    (p.path / "renders").mkdir(exist_ok=True)
    (p.path / "renders" / "listen.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def scope(project: str | None = None, target: str = "mix", start=None, end=None, section: str | None = None,
          images: bool = True) -> dict:
    """OmniScope's meters on the mix as delivered (normalised + limited), one track or bus in the mix (at the mix's
    normalisation gain), or an audio file: loudness (integrated, momentary/short-term max, LRA, PLR, PSR), stereo
    (correlation, width, mono loss, per-band balance), spectrum tilt and bulges, resonances, warnings; images=True
    also writes one PNG (loudness timeline, spectrum, goniometer)."""
    import numpy as np

    from . import listening, scope as sc
    tgt = (target or "mix").strip()
    as_file = Path(tgt).suffix.lower() in (".wav", ".flac", ".ogg", ".mp3", ".aif", ".aiff") or Path(tgt).is_file()
    p = None if as_file and not project and not _state().get("current") else load(project)
    t0 = time.time()
    notes, drums, part, stems, label, marks = None, False, False, None, tgt, []
    where = None
    if as_file:
        f = Path(tgt)
        if p is not None and not f.is_absolute() and (session_root(p.path) / tgt).is_file():
            f = session_root(p.path) / tgt
        if not f.is_file():
            raise FileNotFoundError(f"no audio file at {f}")
        import soundfile as sf
        data, sr = sf.read(str(f), dtype="float32", always_2d=True)
        audio = data[:, :2].T if data.shape[1] > 1 else np.repeat(data.T, 2, axis=0)
        a, b = 0, audio.shape[1]
        if p is not None and (start is not None or end is not None or section):
            s, e = _span(p, start, end, section, through=True)
            tm = p.tempo_map()
            a, b = int(tm.sec(s) * sr), int(tm.sec(e) * sr) if e is not None else b
        audio = audio[:, a:b]
        label = f.name
    else:
        r = engine.Renderer(p)
        r.run()
        sr, tm, bpb = r.sr, r.tm, p.beats_per_bar
        song_end = max(p.end, bpb)
        music_n = min(r.master.shape[1], int(round(tm.sec(song_end) * sr)))
        target_lufs = float(p.master.get("target_lufs", -16.0))
        if p.loop and p.loop["end"] > p.loop["start"]:
            cur = analysis.lufs(r.master[:, int(tm.sec(p.loop["start"]) * sr):int(tm.sec(p.loop["end"]) * sr)], sr)
        else:
            cur = analysis.lufs(r.master[:, :music_n], sr)
        gain = 10 ** (max(-30.0, min(30.0, target_lufs - cur)) / 20) if cur > -100 else 1.0
        ranged = start is not None or end is not None or section
        s, e = _span(p, start, end, section, through=True) if ranged else (0.0, None)
        e = song_end if e is None else e
        a, b = int(tm.sec(s) * sr), min(r.master.shape[1], int(tm.sec(e) * sr))
        if tgt.lower() in ("mix", "master"):
            audio, _gr = engine.limiter(r.master[:, :music_n] * gain, sr, float(p.master.get("ceiling_db", -1.0)))
            audio = audio[:, a:b]
            notes = listening.sounding_notes(p, p.tracks, s)
            stems = listening.scope_stems(p, r.post, a, min(b, music_n), s)
            label = "mix"
        else:
            want = tgt.lower().removesuffix(" (bus)")
            t = next((t for t in p.tracks if t.id == tgt or t.name.lower() == want), None)
            if t is None:
                raise KeyError(f"no track or bus named {tgt!r}: one of {', '.join(t.name for t in p.tracks)}, "
                               f"'mix' or an audio file")
            strips = [r.post[x.id] for x in (t, *engine.outputs_of(p, t)) if x.id in r.post]
            sig = sum(strips[1:], strips[0]) if strips else None  # a split kit is all its pieces
            if sig is None or float(np.abs(sig).max(initial=0)) < 1e-6:
                raise ValueError(f"'{t.name}' makes no sound in this render (muted, empty or silent)")
            audio = sig[:, a:b] * gain
            notes, drums = listening.scope_part(p, t, s)
            part = True
            label = t.name + (" (bus)" if t.kind == "bus" else "")
        off = s

        def where(sec: float) -> str:  # noqa: F811 - names a moment of the slice as a bar of the song
            return f"bar {int(tm.beat(sec + tm.sec(off)) // bpb) + 1}"
        marks = []
        step = 4 if (e - s) / bpb <= 64 else 8
        first = int(s // bpb)
        for bar in range(first, math.ceil(e / bpb), step):
            ts = tm.sec(bar * bpb) - tm.sec(s)
            if ts >= 0:
                marks.append((ts, str(bar + 1)))
    if audio.shape[1] < int(0.5 * sr):
        raise ValueError("less than half a second of audio to measure: widen the range")
    rep, curves = sc.measure(audio, sr, where, notes, drums, part, stems)
    rep = {"target": label, **rep}
    if images:
        out = (p.path if p is not None else config.HOME) / "renders"  # never beside the user's own recording
        out.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", label).strip("_") or "mix"
        rep["png"] = sc.scope_png(audio, sr, rep, curves, out / f"scope_{safe}.png", label, marks)
    rep["seconds"] = round(time.time() - t0, 1)
    return rep


def _version(p: Project, which) -> Project:
    """Another version of a song to hold `p` against: a revision number of p, "session", a take, a song or folder."""
    m = re.fullmatch(r"(?:rev(?:ision)?\s*)?(\d+)", str(which).strip().lower())
    if m:
        for f in sorted((p.path / "history").glob("*.json"), reverse=True):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if int(d.get("rev", 0)) == int(m[1]):
                return Project.from_json(d, path=p.path)
        raise ValueError(f"revision {m[1]} of {p.name} is not in its undo history (it is at {p.rev}, and keeps the "
                         f"last 100 edits)")
    root = session_root(p.path)
    if str(which).strip().lower() in ("session", "."):
        return Project.load(root)
    take = root / "takes" / Path(str(which).strip().lower()).name
    return Project.load(take) if (take / "project.json").is_file() else load(str(which))


def compare(before, start=None, end=None, section: str | None = None, project: str | None = None) -> dict:
    """What this version of a song changed against `before` (a song, a take, "session" or one of its own revisions):
    the notes, every setting, and the sound of both renders - parts, sections, brightness - with what stayed the
    same. start/end or section: the sound of those bars only."""
    from . import compare as _cmp
    p = load(project)
    old = _version(p, before)
    if old.path == p.path and old.rev == p.rev:
        raise ValueError(f"before is the version it is compared with ({p.name}, revision {p.rev}): name an earlier "
                         f"revision, another song or a take")

    def span(q: Project):
        if start is None and end is None and not section:
            return None
        s, e = _span(q, start, end, section, through=True)
        return s, e if e is not None else max(q.end, q.beats_per_bar)
    t0 = time.time()
    res = _cmp.report(old, p, (span(old), span(p)))
    res["seconds"] = round(time.time() - t0, 1)
    return res


_AUDIO_EXT = {".wav", ".flac", ".ogg", ".mp3", ".aif", ".aiff"}


def _hear_render(p: Project, span: tuple[float, float | None] | None) -> tuple[bytes, float]:
    """The project's mix over a span of beats, at the loudness listen() judges it at, as a short WAV."""
    from . import hear as _h
    r = engine.Renderer(p)
    r.run()
    sr, tm = r.sr, r.tm
    music_n = min(r.master.shape[1], int(round(tm.sec(max(p.end, p.beats_per_bar)) * sr)))
    cur = analysis.lufs(r.master[:, :music_n], sr)
    gain_db = max(-30.0, min(30.0, float(p.master.get("target_lufs", -16.0)) - cur)) if cur > -100 else 0.0
    s = tm.sec(span[0]) if span else 0.0
    e = tm.sec(span[1]) if span and span[1] is not None else music_n / sr
    return _h.clip_wav(r.master, sr, s, e, gain_db)


def hear(question: str, start=None, end=None, section: str | None = None, compare: list | None = None,
         file: str | None = None, votes: int = 1, project: str | None = None) -> dict:
    """Ask a listening model (config "ears") about the rendered audio: brief fit, generic risk, problems with
    times, an answer to `question`. compare: takes ("tk2", "session") or audio files heard as versions B, C...
    over the same bars, for an A/B verdict. file: hear that recording instead of the project."""
    from . import hear as _h
    p = load(project) if (project or not file or _default_project) else None
    span = None
    if p is not None and (start is not None or end is not None or section):
        span = _span(p, start, end, section, through=True)
    clips: list[tuple[str, bytes]] = []
    lengths = []
    if file:
        wav, secs = _h.clip_wav(*_h.read_audio(file))
        clips.append(("A", wav))
        lengths.append(secs)
    else:
        wav, secs = _hear_render(p, span)
        clips.append(("A", wav))
        lengths.append(secs)
    for i, other in enumerate(compare or []):
        lbl = chr(ord("B") + i)
        f = Path(str(other))
        if f.suffix.lower() in _AUDIO_EXT and f.exists():
            a, sr = _h.read_audio(f)
            wav, secs = _h.clip_wav(a, sr, 0.0, lengths[0])
        else:
            if p is not None and str(other).strip().lower() in ("session", "."):
                other = session_root(p.path)  # also when no crew tool context names a default project
            wav, secs = _hear_render(load(str(other)), span)
        clips.append((lbl, wav))
        lengths.append(secs)
    context = ""
    if p is not None and not file:
        parts = [f"{t.name}" + (f" ({t.role})" if t.role and t.role.lower() not in t.name.lower() else "")
                 for t in p.tracks if t.kind != "bus" and not t.mute]
        where = f"bars {p.fmt_pos(span[0])} to {p.fmt_pos(span[1])}" if span and span[1] is not None else "the whole cue"
        context = f"Clip: {where}, {lengths[0]:.0f} s. Parts: {', '.join(parts)}." if parts else ""
    res = _h.ask(question, clips, p.brief if p is not None else None, context, votes)
    res["clips"] = {lbl: s for (lbl, _), s in zip(clips, lengths)}
    if compare:
        res["versions"] = {"A": "this project" if not file else file,
                           **{chr(ord("B") + i): str(c) for i, c in enumerate(compare)}}
    res["blind_spots"] = _h.BLIND_SPOTS
    if p is not None:
        (p.path / "renders").mkdir(exist_ok=True)
        (p.path / "renders" / "hear.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def play(file: str | None = None, project: str | None = None) -> dict:
    """Open an audio file (default: the last render) in the system player so the user can listen."""
    if not file:
        p = load(project)
        last = p.path / "renders" / "last.json"
        if not last.exists():
            raise FileNotFoundError("Nothing rendered yet")
        file = json.loads(last.read_text(encoding="utf-8"))["files"][0]
    os.startfile(file)  # noqa: S606 - user-requested playback of a local render
    return {"playing": file}


def reveal(file: str, project: str | None = None) -> dict:
    """Show a file of the session (an export, a render) selected in its folder, for the user."""
    root = session_root(load(project).path).resolve()
    f = Path(file).resolve()
    if root not in f.parents or not f.exists():
        raise FileNotFoundError(f"Not a file of this session: {file}")
    subprocess.Popen(["explorer", f"/select,{f}"])  # noqa: S603,S607 - the user's own file manager
    return {"shown": str(f)}


# ---- editor-only helpers (used by the web UI) -------------------------------------------------------------------

def clip_create(track: str, start=0, length="1 bar", name: str | None = None, project: str | None = None) -> dict:
    with _Edit(project) as p:
        t = p.track(track)
        c = Clip(id=p.new_id("c"), kind="midi", name=name or t.name, start=p.pos(start), length=p.dur(length))
        t.clips.append(c)
    return {"clip": c.id}


def clip_set(clip: str, notes: list | None = None, start=None, length=None, name: str | None = None,
             muted: bool | None = None, track: str | None = None, project: str | None = None,
             expect_notes: list | None = None) -> dict:
    """Replace a clip's notes ([[pitch, start_in_clip, dur, vel]]) and/or move/resize it in one step.

    expect_notes: the clip's notes as the caller last saw them. If the clip has changed since (another editor
    wrote to it), nothing is applied and ConflictError is raised, so whole-list saves never clobber edits."""
    with _Edit(project) as p:
        t, c = p.clip(clip)
        if expect_notes is not None and _note_key(n.to_json() for n in c.notes) != _note_key(expect_notes):
            raise ConflictError(f"Clip '{c.name}' was changed by another editor; reloaded - redo your edit")
        if notes is not None:
            c.notes = [Note(int(n[0]), float(n[1]), float(n[2]), int(n[3])) for n in notes]
        if start is not None:
            c.start = max(0.0, p.pos(start))
        if length is not None:
            n = max(0.25, p.dur(length))
            warp.cut_end(p, c, n)
            c.length = n
        if name is not None:
            c.name = name
        if muted is not None:
            c.muted = bool(muted)
        if track and p.track(track) is not t:
            t.clips.remove(c)
            p.track(track).clips.append(c)
    return {"clip": c.id}


def track_move(track: str, index: int, project: str | None = None) -> dict:
    with _Edit(project) as p:
        t = p.track(track)
        p.tracks.remove(t)
        p.tracks.insert(max(0, min(int(index), len(p.tracks))), t)
    return {"order": [t.name for t in p.tracks]}


def preview(project: str | None = None) -> dict:
    """Render the whole timeline (no loop folding) to renders/_preview.wav for the editor's transport."""
    p = load(project)
    rep = engine.render_project(p, str(p.path / "renders" / "_preview.wav"), "wav", 24, "off", True)
    rep.pop("renderer", None)
    return rep


def cleanup(project: str | None = None, dry_run: bool = False) -> dict:
    """Delete the session's cached renders that neither the session nor an open/handed-in take would use."""
    from . import cleanup as _cleanup
    return _cleanup.cleanup(_path(project), dry_run=bool(dry_run))


def guitar_tab(tracks: list | None = None, tuning="standard", capo: int = 0, combine: bool = False,
               octaves: dict | None = None, text: bool = False, project: str | None = None) -> dict:
    """Guitar or bass tab for MIDI tracks: a string and fret per note, placed for a playable hand (tab.fret).
    tracks: ids or names (None: every MIDI track); combine: all of them as one part played together;
    octaves: {track id: whole-part octave shift} (missing: the shift that fits). text: also a plain-text tab."""
    from . import tab as _tab
    p = load(project)
    ts = [p.track(r) for r in tracks] if tracks else [t for t in p.tracks if t.kind == "midi"]
    octaves = octaves or {}

    def notes_of(t):
        out = []
        for c in t.clips:
            if c.kind != "midi" or c.muted:
                continue
            for n in c.notes:
                if n.start < c.length - 1e-9:
                    out.append((n.pitch, c.start + n.start, min(n.dur, c.length - n.start)))
        return out

    groups = [("combined", "+".join(t.name for t in ts), [n for t in ts for n in notes_of(t)])] if combine and ts \
        else [(t.id, t.name, notes_of(t)) for t in ts]
    parts = []
    for tid, name, notes in groups:
        oc = octaves.get(tid)
        parts.append({"track": tid, "name": name, **_tab.fret(notes, tuning, int(capo), None if oc is None else int(oc))})
    out = {"parts": parts, "tunings": {k: v[0] for k, v in _tab.TUNINGS.items()},
           "labels": [_tab._pitch_name(o) for o in _tab.strings_of(tuning)]}
    if text:
        chords = [(e["at"], e["chord"]) for e in sorted(p.chord_track, key=lambda e: e["at"]) if e.get("chord")]
        out["text"] = _tab.ascii_tab(parts, p.beats_per_bar, tuning, int(capo), title=p.name, chords=chords)
    return out
