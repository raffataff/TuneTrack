"""Drum kits: what plays on which note, mixing pieces between kits, and the sampled instrument a kit is played from.

Two instruments use this:
  kit:<kit>     a whole kit on the General MIDI drum notes
  drum:<sound>  one sound over the whole keyboard, tuned to the notes (an 808 as the bass, toms as a melody)

A kit's settings are flat, so any one of them can be changed alone (track_update instrument_params):
  kick = "kick-909"         another sound for that slot
  kick = "kit:boom-bap"     that kit's piece; "off" leaves the slot silent
  kick.tune = -2            a dial for one slot: drumsynth.DIALS, and level (dB), pan (-1..1)
  all.room = 0.2            the same dial for the whole kit
An empty value takes a setting back.

Every hit is worked out once (drumsynth.py), at a few strengths, and kept under library/drums with a small .sfz that maps
them; from there on a kit is an ordinary sampled instrument. Files are named by what is in them, so nothing goes stale:
a changed recipe is a new file, and what has not been used for a while is cleared when the folder grows large.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import soundfile as sf

from . import config, drumbook, drumsynth
from .drumbook import KITS, SOUNDS
from .model import file_lock

FORMAT = 1  # bump when the .sfz written here should change for every kit
KEEP_MB, KEEP_DAYS = 600, 14


def _toms() -> dict:
    return {n: {"tune": t, "pan": p} for n, t, p in ((41, -7, .3), (43, -4.5, .2), (45, -2, .08), (47, 0.5, -.05), (48, 3, -.15), (50, 5.5, -.25))}


# slot: (label, {note: that note's own dials, "as": the variant of the sound it plays}, the piece its sounds are listed under)
SLOTS: dict[str, tuple] = {
    "kick": ("Kick", {36: {}}, "kick"),
    "kick2": ("Kick 2", {35: {}}, "kick"),
    "snare": ("Snare", {38: {}}, "snare"),
    "snare2": ("Snare 2", {40: {}}, "snare"),
    "rim": ("Rim", {37: {"pan": -.08}}, "rim"),
    "clap": ("Clap", {39: {}}, "clap"),
    "hat": ("Hats", {42: {"pan": .14}, 44: {"pan": .14, "as": "pedal"}, 46: {"pan": .14, "as": "open"}}, "hat"),
    "tom": ("Toms", _toms(), "tom"),
    "crash": ("Crash", {49: {"pan": -.3}}, "crash"),
    "crash2": ("Crash 2", {57: {"pan": .32}}, "crash"),
    "ride": ("Ride", {51: {"pan": -.24}, 59: {"pan": -.24, "tune": -1}, 53: {"pan": -.24, "as": "bell"}}, "ride"),
    "splash": ("Splash", {55: {"pan": .2}}, "splash"),
    "china": ("China", {52: {"pan": .35}}, "china"),
    "tambourine": ("Tambourine", {54: {"pan": .25}}, "perc"),
    "cowbell": ("Cowbell", {56: {"pan": .18}}, "perc"),
    "shaker": ("Shaker", {70: {"pan": -.28}, 82: {"pan": -.28, "tune": 2}}, "perc"),
    "cabasa": ("Cabasa", {69: {"pan": .28}}, "perc"),
    "claves": ("Claves", {75: {"pan": -.2}}, "perc"),
    "woodblock": ("Wood block", {76: {"pan": .2}, 77: {"pan": .2, "tune": -5}}, "perc"),
    "triangle": ("Triangle", {81: {"pan": -.3}, 80: {"pan": -.3, "decay": .2}}, "perc"),
    "conga": ("Congas", {62: {"pan": .12, "tune": 3, "decay": .5}, 63: {"pan": .12, "tune": 3}, 64: {"pan": .24, "tune": -2}}, "perc"),
    "bongo": ("Bongos", {60: {"pan": -.14, "tune": 2}, 61: {"pan": -.24, "tune": -4}}, "perc"),
    "timbale": ("Timbales", {65: {"pan": -.1, "tune": 2}, 66: {"pan": -.2, "tune": -4}}, "perc"),
    "agogo": ("Agogô", {67: {"pan": .22, "tune": 3}, 68: {"pan": .22, "tune": -3}}, "perc"),
    "guiro": ("Güiro", {73: {"pan": .3, "decay": .6}, 74: {"pan": .3}}, "perc"),
    "vibraslap": ("Vibraslap", {58: {"pan": -.3}}, "perc"),
}
# a slot a kit says nothing about plays a neighbour, changed a little
FOLLOWS = {"kick2": ("kick", {"decay": 1.2, "tune": -1}), "snare2": ("snare", {"tune": 2, "decay": .8}), "crash2": ("crash", {"tune": -2})}
CHOKE = {36: 2, 35: 3, 42: 1, 44: 1, 46: 1, 73: 4, 74: 4, 80: 5, 81: 5, 62: 6, 63: 6}  # notes that cut each other off

# a kit over several mixer tracks: each group of slots and the track it plays on
GROUPS: dict[str, tuple[str, ...]] = {
    "Kick": ("kick", "kick2"), "Snare": ("snare", "snare2", "rim"), "Clap": ("clap",), "Hat": ("hat",), "Toms": ("tom",),
    "Cymbals": ("crash", "crash2", "ride", "splash", "china"), "Perc": tuple(k for k, v in SLOTS.items() if v[2] == "perc")}

DIALS = {**{k: v for k, v in drumsynth.DIALS.items()}, "level": (-40.0, 12.0, 0.0, "loudness, dB"), "pan": (-1.0, 1.0, 0.0, "left to right")}

# velocity layers as (highest velocity, how hard), and takes (played in turn, so a repeated hit is not a machine gun)
FOUR = ((52, .34), (88, .6), (113, .84), (127, 1.0))
THREE = ((60, .4), (102, .72), (127, 1.0))
TWO = ((80, .5), (127, 1.0))
LAYERS = {"kick": (FOUR, 2), "snare": (FOUR, 3), "clap": (TWO, 3), "hat": (THREE, 3), "cymbal": (TWO, 1), "tom": (THREE, 2), "perc": (TWO, 2)}


def _dir(*parts: str) -> Path:
    return Path(config.HOME, "drums", *parts)


# ---- names -------------------------------------------------------------------------------------------------------

def _mine() -> dict:
    try:
        return json.loads(_dir("my_kits.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")


def _near(word: str, known) -> str:
    import difflib
    hits = difflib.get_close_matches(word, known, 4, 0.4) or [k for k in known if any(w in k for w in word.split("-") if len(w) > 2)][:6]
    return f" Close: {', '.join(hits)}." if hits else ""


def kit_id(name: str) -> str:
    """The id of a kit from its id or name (yours included)."""
    s, mine = _slug(name), _mine()
    for table in (mine, KITS):
        for k, v in table.items():
            if s in (k, _slug(v["name"])):
                return k
    raise KeyError(f"No drum kit called {name!r}.{_near(s, [*KITS, *mine])} drum_kits() lists them all.")


def sound_id(name: str) -> str:
    s = _slug(name)
    if s in SOUNDS:
        return s
    raise KeyError(f"No drum sound called {name!r}.{_near(s, SOUNDS)} drum_kits(piece=\"kick\") lists a piece's sounds.")


# ---- settings ----------------------------------------------------------------------------------------------------

def check_params(params: dict | None, keyboard: bool = False) -> dict:
    """A kit's settings as they are stored: names checked, numbers in range, empty ones dropped. keyboard: the settings
    of drum:<sound>, which are the dials alone."""
    out: dict = {}
    params = params or {}
    for key, v in params.items():
        key = str(key).strip().lower()
        slot, _, dial = key.partition(".")
        if keyboard:
            slot, dial = "all", key
        if not keyboard and key == "title":
            if v:
                out[key] = str(v)
            continue
        if slot != "all" and slot not in SLOTS:
            raise ValueError(f"No drum slot {slot!r}. Slots: {', '.join(SLOTS)} (or all.<dial>)")
        if not dial:
            if slot == "all":
                raise ValueError(f"all needs a dial: all.{', all.'.join(DIALS)}")
            if v in (None, ""):
                continue
            s = str(v).strip()
            if s.lower() == "off":
                s = "off"
            elif s.lower().startswith("kit:"):
                s = "kit:" + kit_id(s[4:])
                if (own := _mine().get(s[4:])) is not None:  # one of yours is written out: it may change or go
                    s = own["params"].get(slot) or f"kit:{own['base']}"
                    out.update({k: x for k, x in own["params"].items() if k.startswith(slot + ".") and k not in params})
            else:
                s = sound_id(s.removeprefix("drum:"))
            out[key] = s
            continue
        if dial not in DIALS:
            raise ValueError(f"No drum dial {dial!r}. Dials: {', '.join(DIALS)}")
        if v in (None, ""):
            continue
        lo, hi, default, _about = DIALS[dial]
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{key} takes a number, {lo:g} to {hi:g}") from None
        if not lo <= v <= hi:
            raise ValueError(f"{key} goes from {lo:g} to {hi:g}, not {v:g}")
        if v != default:
            out[key] = round(v, 4)
    return out


def _add(a: dict, b: dict) -> dict:
    """Two sets of dials on one sound: they add up (decay multiplies), within what a dial can do."""
    out = dict(a)
    for k, v in b.items():
        if k == "as":
            out[k] = v
        else:
            lo, hi, default, _about = DIALS[k]
            out[k] = min(hi, max(lo, out.get(k, default) * v if k == "decay" else out.get(k, default) + v))
    return out


def _designed(kit: str, slot: str, depth: int = 0) -> tuple[str | None, dict]:
    """(sound, dials) of a slot as a kit was made."""
    mine = _mine()
    if kit in mine:
        k = mine[kit]
        return _slot(k["base"], k["params"], slot, depth + 1)
    v = KITS[kit]["slots"].get(slot)
    if v is None and slot in FOLLOWS:
        lead, dials = FOLLOWS[slot]
        s, d = _designed(kit, lead, depth)
        return s, _add(d, dials)
    if v is None:
        return None, {}
    s, d = (v, {}) if isinstance(v, str) else v
    return s, _add(d, KITS[kit]["all"])


def _slot(kit: str, params: dict, slot: str, depth: int = 0) -> tuple[str | None, dict]:
    """(sound, dials) of a slot with a track's settings over the kit's."""
    if depth > 8:
        raise ValueError(f"The kit {kit!r} borrows from itself")
    pick = params.get(slot)
    if pick == "off":
        s, d = None, {}
    elif pick and pick.startswith("kit:"):
        s, d = _designed(kit_id(pick[4:]), slot, depth + 1)
    elif pick:
        s, d = sound_id(pick), dict(KITS[kit]["all"]) if kit in KITS else {}
    elif slot in FOLLOWS and FOLLOWS[slot][0] in params and slot not in (KITS.get(kit) or {"slots": ()})["slots"]:
        lead, dials = FOLLOWS[slot]  # it follows the piece that was swapped
        s, d = _slot(kit, {k: v for k, v in params.items() if k == lead}, lead, depth + 1)
        d = _add(d, dials)
    else:
        s, d = _designed(kit, slot, depth)
    mine = {k: params[f"{slot}.{k}"] for k in DIALS if f"{slot}.{k}" in params}
    every = {k: params[f"all.{k}"] for k in DIALS if f"all.{k}" in params}
    return s, _add(_add(d, mine), every)


def expand(name: str) -> tuple[str, dict]:
    """(built-in kit, settings) for a kit's name. One of yours is written out in full, so a song keeps the kit it was
    made with whatever happens to the saved one."""
    k = kit_id(name)
    mine = _mine()
    if k in mine:
        return mine[k]["base"], {**mine[k]["params"], "title": mine[k]["name"]}
    return k, {}


def _opened(kit: str, params: dict | None) -> tuple[str, dict]:
    base, own = expand(kit)
    return base, check_params({**own, **(params or {})})


# ---- the files ---------------------------------------------------------------------------------------------------

def _key(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=list).encode()).hexdigest()[:14]


def _still(kind: str, recipe: dict) -> bool:
    """True for a sound with nothing random in it worth a second take."""
    r = {**drumsynth.VOICES[kind][1], **recipe}
    return kind in ("kick", "tom") and not r["head"] and not r["noise"] and r["strike"] in ("tick", "blip") or \
        kind == "perc" and not r["noise"] and not r["grains"] and r["strike"] == "tick"


def _hits(sound: str, dials: dict) -> tuple[str, list[tuple]]:
    """(folder, [(file, highest velocity, take, takes, kind, recipe, strength, dials)]) of one sound with its dials."""
    s = SOUNDS[sound]
    recipe = {**s.recipe, **s.variants.get(dials.get("as", ""), {})}
    shape = {k: round(v, 3) for k, v in dials.items() if k in drumsynth.DIALS and v != drumsynth.DIALS[k][2]}
    layers, takes = LAYERS[s.kind]
    takes = 1 if _still(s.kind, recipe) else takes
    folder = _key(drumsynth.VERSION, s.kind, recipe, shape, layers, takes)
    return folder, [(f"{i}{'abc'[t]}.wav", top, t, takes, s.kind, recipe, v, shape) for i, (top, v) in enumerate(layers) for t in range(takes)]


def _write(folder: Path, hit: tuple) -> None:
    name, _top, take, _takes, kind, recipe, v, shape = hit
    out = folder / name
    if out.exists():
        return
    x = drumsynth.render(kind, recipe, v, take, shape)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{name}.{os.getpid()}-{threading.get_ident()}.tmp"
    sf.write(str(tmp), x.T, drumsynth.SR, subtype="PCM_16", format="WAV")
    try:
        os.replace(tmp, out)
    except OSError:  # another process finished the same hit first and is reading it
        tmp.unlink(missing_ok=True)


_POOL = ThreadPoolExecutor(max_workers=max(2, min(8, (os.cpu_count() or 4) - 1)), thread_name_prefix="drums")
_touched: dict[str, float] = {}


def _render(wanted: dict[str, list[tuple]]) -> None:
    """Every hit in {folder: hits} that is not there yet; folders in use are marked as used once a day."""
    base, now = _dir("samples"), time.time()
    todo = []
    for folder, hits in wanted.items():
        d = base / folder
        have = set(os.listdir(d)) if d.is_dir() else set()
        todo += [(d, h) for h in hits if h[0] not in have]
        if have and now - _touched.get(folder, 0) > 86400:
            os.utime(d)
            _touched[folder] = now
    if todo:
        todo.sort(key=lambda dh: dh[1][4] != "cymbal")  # the slow ones first
        list(_POOL.map(lambda dh: _write(*dh), todo))
        _prune()


def _prune() -> None:
    """Clears what has not been used for KEEP_DAYS once the folder is over KEEP_MB, oldest first."""
    base = _dir("samples")
    if time.time() - _touched.get("", 0) < 3600 or not base.is_dir():
        return
    _touched[""] = time.time()
    rows = []
    for d in base.iterdir():
        if d.is_dir():
            rows.append((d.stat().st_mtime, sum(f.stat().st_size for f in d.iterdir()), d))
    total, old = sum(r[1] for r in rows), time.time() - KEEP_DAYS * 86400
    for used, size, d in sorted(rows, key=lambda r: r[0]):
        if total < KEEP_MB * 1e6 or used > old:
            break
        shutil.rmtree(d, ignore_errors=True)
        total -= size
    for f in _dir("kits").glob("*.sfz"):
        if f.stat().st_mtime < old and any(not (base / m).is_dir() for m in set(re.findall(r"samples/(\w+)/", f.read_text(encoding="utf-8")))):
            f.unlink(missing_ok=True)


def _regions(folder: str, hits: list[tuple], group: str) -> list[str]:
    out, low = [f"<group> {group}"], 1
    for name, top, take, takes, *_ in hits:
        turn = f" seq_length={takes} seq_position={take + 1}" if takes > 1 else ""
        out.append(f"<region> sample=../samples/{folder}/{name} lovel={low} hivel={top}{turn}")
        if take == takes - 1:
            low = top + 1
    return out


def _sfz(name: str, head: str, body: list[str]) -> Path:
    text = "\n".join([f"// {head}. Written by TuneTrack (drumkits.py); any change is overwritten.", *body, ""])
    path = _dir("kits") / f"{name}-{_key(FORMAT, text)}.sfz"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        try:
            os.replace(tmp, path)
        except OSError:
            tmp.unlink(missing_ok=True)
    return path


def _place(d: dict) -> str:
    """Level and pan, which the player does: turning them renders nothing."""
    return f"volume={d.get('level', 0.0):.2f} pan={100 * d.get('pan', 0.0):.0f}"


def group_notes(groups) -> set[int]:
    """The notes that play the slots of these GROUPS."""
    return {n for g in groups for slot in GROUPS[g] for n in SLOTS[slot][1]}


def build_kit(kit: str, params: dict | None = None, groups=None) -> Path:
    """The .sfz a kit plays from, with every hit it needs. groups: only the slots of these GROUPS."""
    only = None if groups is None else {slot for g in groups for slot in GROUPS[g]}
    kit, params = _opened(kit, params)
    wanted, body = {}, ["<global> loop_mode=one_shot amp_veltrack=88"]
    for slot, (label, notes, _piece) in SLOTS.items():
        if only is not None and slot not in only:
            continue
        sound, dials = _slot(kit, params, slot)
        if not sound:
            continue
        for note, own in notes.items():
            if own.get("as") and own["as"] not in SOUNDS[sound].variants:  # any sound may sit in any slot
                own = {k: v for k, v in own.items() if k != "as"}
            d = _add(dials, own)
            folder, hits = _hits(sound, d)
            wanted[folder] = hits
            choke = f" group={CHOKE[note]} off_by={CHOKE[note]}" if note in CHOKE else ""
            body += [f"// {label}: {sound}", *_regions(folder, hits, f"key={note} {_place(d)}{choke}")]
    _render(wanted)
    return _sfz(kit, f"The drum kit {params.get('title') or KITS[kit]['name']}", body)


ROOT_STEP = 3


def home_note(sound: str) -> float:
    """The key (MIDI, with its fraction) at which a sound is as it was designed: its own pitch, or middle C."""
    s = SOUNDS[sound_id(sound)]
    f = {**drumsynth.VOICES[s.kind][1], **s.recipe}.get("f") if s.kind in ("kick", "snare", "tom", "perc") else 0
    return 69 + 12 * math.log2(f / 440) if f else 60.0


def build_keys(sound: str, params: dict | None = None) -> Path:
    """The .sfz one sound is played from over the keyboard: worked out again every few keys, so a low note is not a
    slowed-down one. Kicks cut themselves off, as a bass line needs."""
    sound, params = sound_id(sound), check_params(params, keyboard=True)
    s, home = SOUNDS[sound], home_note(sound)
    mid = round(home)
    roots = [n for n in range(mid - 24, mid + 25, ROOT_STEP) if 12 <= n <= 108]
    wanted, body = {}, ["<global> loop_mode=no_loop ampeg_release=0.07 amp_veltrack=80" + (" group=1 off_by=1" if s.kind == "kick" else "")]
    for i, n in enumerate(roots):
        folder, hits = _hits(sound, {**params, "tune": n - home + params.get("tune", 0.0)})
        wanted[folder] = hits = [h for h in hits if h[2] == 0 and h[1] in (FOUR[1][0], FOUR[3][0], THREE[1][0], TWO[0][0], 127)]
        hits = [(name, top, 0, 1, *rest) for name, top, _t, _n, *rest in hits]
        lo, hi = 0 if i == 0 else n - 1, 127 if i == len(roots) - 1 else n + 1
        body += _regions(folder, hits, f"lokey={lo} hikey={hi} pitch_keycenter={n} {_place(params)}")
    _render(wanted)
    return _sfz(f"keys-{sound}", f"The drum sound {s.name} ({s.piece}) over the keyboard", body)


def hit_file(sound: str, params: dict | None = None, variant: str = "") -> Path:
    """One hard hit of a sound with dials, as a WAV: what the picker plays."""
    sound = sound_id(sound)
    d = check_params(params, keyboard=True)
    if variant and variant in SOUNDS[sound].variants:
        d["as"] = variant
    folder, hits = _hits(sound, d)
    _render({folder: hits[-1:]})
    return _dir("samples") / folder / hits[-1][0]


def slot_file(kit: str, params: dict | None, slot: str, note: int = 0) -> tuple[Path | None, dict]:
    """(WAV, dials) of one hard hit of a slot as the kit plays it; no file when the slot is off."""
    if slot not in SLOTS:
        raise KeyError(f"No drum slot {slot!r}")
    kit, params = _opened(kit, params)
    sound, dials = _slot(kit, params, slot)
    if not sound:
        return None, dials
    notes = SLOTS[slot][1]
    d = _add(dials, notes.get(note) or next(iter(notes.values())))
    variant = d.pop("as", "")
    return hit_file(sound, d, variant), d


# ---- lists, and kits of your own ---------------------------------------------------------------------------------

def kits() -> list[dict]:
    """Every kit, yours first."""
    mine = [{"id": k, "name": v["name"], "style": "Yours", "about": f"From {KITS[v['base']]['name']}", "base": v["base"], "yours": True}
            for k, v in sorted(_mine().items(), key=lambda kv: kv[1]["name"].lower()) if v.get("base") in KITS]
    return mine + [{"id": k, "name": v["name"], "style": v["style"], "about": v["about"]} for k, v in KITS.items()]


def sounds(piece: str = "") -> list[dict]:
    """The sounds of a piece (kick, snare, ... or perc for the small things), or all of them."""
    if piece:
        piece = SLOTS[piece][2] if piece in SLOTS else {"kicks": "kick", "snares": "snare", "hats": "hat", "toms": "tom", "claps": "clap"}.get(piece, piece)
    big = {v[2] for v in SLOTS.values()} - {"perc"}
    rows = [s for s in SOUNDS.values() if not piece or s.piece == piece or (piece == "perc" and s.piece not in big)]
    if not rows:
        raise KeyError(f"No drum piece {piece!r}. Pieces: {', '.join(sorted(big))}, perc")
    return [{"id": s.id, "name": s.name, "piece": s.piece if s.piece in big else "perc", "family": s.family, "about": s.about, "tags": list(s.tags)} for s in rows]


def layout(kit: str, params: dict | None = None) -> list[dict]:
    """What each slot of a kit plays: [{slot, label, piece, notes, sound, name, family, dials (the track's own), changed}]."""
    kit, params = _opened(kit, params)
    out = []
    for slot, (label, notes, piece) in SLOTS.items():
        sound, _d = _slot(kit, params, slot)
        s = SOUNDS.get(sound or "")
        out.append({"slot": slot, "label": label, "piece": piece, "notes": list(notes), "sound": sound, "name": s.name if s else "Off",
                    "family": s.family if s else "", "pick": params.get(slot, ""),
                    "dials": {k: params[f"{slot}.{k}"] for k in DIALS if f"{slot}.{k}" in params},
                    "changed": slot in params or any(f"{slot}.{k}" in params for k in DIALS)})
    return out


def save(name: str, base: str, params: dict | None = None) -> dict:
    """Keep a mixed kit under a name of your own (the same name replaces it)."""
    title, k = str(name).strip(), _slug(name)
    if not k:
        raise ValueError("Give the kit a name")
    if k in KITS or any(k == _slug(v["name"]) for v in KITS.values()):
        raise ValueError(f"{title!r} is a built-in kit; pick another name")
    base, own = expand(base)
    own.pop("title", None)
    p = check_params({**own, **{a: b for a, b in (params or {}).items() if a != "title"}})
    with file_lock(_dir("my_kits.lock")):
        mine = _mine()
        mine[k] = {"name": title, "base": base, "params": p}
        _store(mine)
    return {"id": k, "name": title, "base": base, "params": p}


def _store(mine: dict) -> None:
    f = _dir("my_kits.json")
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(mine, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def delete(name: str) -> dict:
    """Forget a kit of yours. Songs that use it keep their own copy."""
    k = kit_id(name)
    with file_lock(_dir("my_kits.lock")):
        mine = _mine()
        if k not in mine:
            raise ValueError(f"{KITS[k]['name']} is a built-in kit and stays")
        gone = mine.pop(k)
        _store(mine)
    return {"deleted": gone["name"]}
