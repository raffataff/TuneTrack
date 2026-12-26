"""The console's own tools: stored mixes (scenes), copying a strip's settings, fader groups.

A scene is the whole mix as it stood: every strip's level, pan, mute, solo, inserts, sends and routing, and the
master's level and inserts. Eight of them, "A".."H", live in the project (Project.scenes), so they travel with it,
with its takes and with undo. Notes, instruments and fader automation are not part of a scene. Called through
api.mix_scene / api.mix_copy; the bench (bench.py) reads scene_list to light the console's keys.
"""
from __future__ import annotations

import copy
import json
import time

from .model import Device, Project, Track

SLOTS = tuple("ABCDEFGH")
GROUPS = tuple("ABCDEFGH")
# what a recall can be limited to -> the strip fields it covers (as project.json has them, with their blanks)
PARTS = {"levels": {"volume_db": 0.0}, "pans": {"pan": 0.0}, "mutes": {"mute": False, "solo": False},
         "inserts": {"fx": []}, "sends": {"sends": []}, "routing": {"output": "master"}}
STRIP = {k: v for part in PARTS.values() for k, v in part.items()}
MASTER = {"volume_db": 0.0, "fx": []}
COPY = ("level", "pan", "inserts", "sends", "output")


def group_name(group: str | None) -> str | None:
    g = str(group or "").strip().upper()
    if g in ("", "NONE"):
        return None
    if g not in GROUPS:
        raise ValueError(f"No group {group!r}: use one of {', '.join(GROUPS)}, or \"\" for none")
    return g


def shift_lane(t: Track, k: str, v: float) -> float:
    """An automated fader or pan plays its curve, not its value: a new value moves the curve by the difference.
    Returns how far it moved (0 when there is no curve). The caller sets the value itself."""
    lo, hi = (-120.0, 24.0) if k == "volume_db" else (-1.0, 1.0)
    by = float(v) - float(getattr(t, k))
    if not t.automation.get(k) or abs(by) <= 1e-9:
        return 0.0
    t.automation[k] = [[b, round(min(hi, max(lo, float(x) + by)), 3)] for b, x in t.automation[k]]
    return round(by, 3)


# ---- scenes ----------------------------------------------------------------------------------------------------

def _slot(slot) -> str:
    s = str(slot or "").strip().upper()
    if s not in SLOTS:
        raise ValueError(f"No scene slot {slot!r}: use one of {', '.join(SLOTS)}")
    return s


def state(doc: dict) -> dict:
    """The mix of a project document, as a scene stores it."""
    m = doc.get("master") or {}
    return copy.deepcopy({
        "tracks": {t["id"]: {k: t.get(k) or blank for k, blank in STRIP.items()} for t in doc.get("tracks", [])},
        "master": {k: m.get(k) or blank for k, blank in MASTER.items()}})


def scene_list(doc: dict) -> list[dict]:
    """[{slot, name, at, now}] for the stored scenes. now: the mix is exactly this scene (for the tracks it knows)."""
    scenes = doc.get("scenes") or {}
    if not scenes:
        return []
    cur = state(doc)
    out = []
    for slot in SLOTS:
        s = scenes.get(slot)
        if not s:
            continue
        both = [i for i in s.get("tracks") or {} if i in cur["tracks"]]
        now = s.get("master") == cur["master"] and all(s["tracks"][i] == cur["tracks"][i] for i in both)
        out.append({"slot": slot, "name": s.get("name") or "", "at": s.get("at"), "now": now})
    return out


def scene(p: Project, op: str, slot, name: str | None = None, what: list | None = None) -> dict:
    slot = _slot(slot)
    if op == "save":
        old = p.scenes.get(slot) or {}
        p.scenes = {**p.scenes, slot: {"name": (old.get("name") or "") if name is None else str(name)[:40],
                                       "at": round(time.time()), **state(p.to_json())}}
        return {"scene": slot, "stored": len(p.scenes[slot]["tracks"]), "scenes": scene_list(p.to_json())}
    if slot not in p.scenes:
        raise KeyError(f"Scene {slot} is empty: nothing is stored there")
    if op == "name":
        p.scenes = {**p.scenes, slot: {**p.scenes[slot], "name": str(name or "")[:40]}}
        return {"scene": slot, "scenes": scene_list(p.to_json())}
    if op == "delete":
        p.scenes = {k: v for k, v in p.scenes.items() if k != slot}
        return {"scene": slot, "scenes": scene_list(p.to_json())}
    if op != "recall":
        raise ValueError(f"op is save, recall, name, delete or list, not {op!r}")
    return _recall(p, slot, what)


def _recall(p: Project, slot: str, what: list | None) -> dict:
    parts = list(what) if what else [*PARTS, "master"]
    if bad := [w for w in parts if w not in PARTS and w != "master"]:
        raise ValueError(f"what is any of {', '.join([*PARTS, 'master'])}, not {', '.join(map(str, bad))}")
    s = copy.deepcopy(p.scenes[slot])
    ids, buses = {t.id for t in p.tracks}, {t.id for t in p.tracks if t.kind == "bus"}
    keys = {t.id for t in p.tracks if t.kind != "bus"}
    notes: list[str] = []

    def chain(owner: str, fx: list) -> list[Device]:
        out = [Device.from_json(f) for f in fx]
        for d in out:
            if d.sidechain and d.sidechain not in keys:
                notes.append(f"{owner}: {d.label()} lost its sidechain key (that track is gone)")
                d.sidechain = None
        return out

    for t in p.tracks:
        was = s["tracks"].get(t.id)
        if was is None:
            continue
        if "levels" in parts:
            shift_lane(t, "volume_db", was["volume_db"])
            t.volume_db = float(was["volume_db"])
        if "pans" in parts:
            shift_lane(t, "pan", was["pan"])
            t.pan = float(was["pan"])
        if "mutes" in parts:
            t.mute, t.solo = bool(was["mute"]), bool(was["solo"])
        if "inserts" in parts:
            t.fx = chain(t.name, was["fx"])
        if "sends" in parts:
            t.sends = [dict(x) for x in was["sends"] if x.get("to") in buses]
            if len(t.sends) < len(was["sends"]):
                notes.append(f"{t.name}: left out a send to a bus that is gone")
        if "routing" in parts:
            t.output = was["output"] if was["output"] in buses else "master"
            if t.output != was["output"]:
                notes.append(f"{t.name}: its bus is gone, routed to the master")
    if "master" in parts:
        p.master["volume_db"] = float(s["master"]["volume_db"])
        p.master["fx"] = chain("master", s["master"]["fx"])
    if loop := _bus_loop(p):
        raise ValueError(f"Scene {slot} does not fit the routing as it is now: '{loop}' would feed itself. "
                         f"Recall it with the sends and the routing together")
    out: dict = {"scene": slot, "recalled": parts, "tracks": len(ids & set(s["tracks"]))}
    if new := [t.name for t in p.tracks if t.id not in s["tracks"]]:
        notes.append(f"not in this scene, left as they are: {', '.join(new)}")
    if notes:
        out["notes"] = notes
    return out


def _bus_loop(p: Project) -> str | None:
    """The name of a bus whose sound comes back into it, through outputs or sends."""
    to = {t.id: {t.output, *(s.get("to") for s in t.sends)} for t in p.tracks if t.kind == "bus"}
    for start in to:
        seen, todo = set(), list(to[start])
        while todo:
            b = todo.pop()
            if b == start:
                return next(t.name for t in p.tracks if t.id == start)
            if b in to and b not in seen:
                seen.add(b)
                todo += to[b]
    return None


# ---- copying a strip -------------------------------------------------------------------------------------------

def copy_strip(p: Project, track: str, to: list, what: list | None = None) -> dict:
    from . import api
    what = list(what) if what else ["inserts", "sends", "pan"]
    if bad := [w for w in what if w not in COPY]:
        raise ValueError(f"what is any of {', '.join(COPY)}, not {', '.join(map(str, bad))}")
    src, notes, done = p.track(track), [], []
    for ref in to:
        t = p.track(ref)
        if t is src:
            continue
        for w, k in (("level", "volume_db"), ("pan", "pan")):
            if w in what:
                shift_lane(t, k, getattr(src, k))
                setattr(t, k, getattr(src, k))
        if "inserts" in what:
            t.fx = [Device.from_json(json.loads(json.dumps(f.to_json()))) for f in src.fx]
            for f in t.fx:
                if f.sidechain:
                    try:
                        api._sidechain_key(p, t.id, f.sidechain)
                    except ValueError as e:
                        raise ValueError(f"{f.label()} cannot go onto '{t.name}': {e}") from None
        if "sends" in what:
            t.sends = [dict(s) for s in src.sends if s["to"] != t.id]
        if "output" in what:
            if src.output != t.id:
                t.output = src.output
            else:
                notes.append(f"{t.name}: kept its own output ({src.name} plays into it)")
        done.append(t.name)
    if loop := _bus_loop(p):
        raise ValueError(f"'{loop}' would feed itself: copy without the sends and the output")
    return {"from": src.name, "to": done, "what": what, **({"notes": notes} if notes else {})}
