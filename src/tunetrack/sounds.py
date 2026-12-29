"""Finding a sound by what it sounds like. Every pitched sound on this computer (saved patches, SFZ instruments, built-in
synths, and presets lying in a plugin's own folders that nobody has imported) is played the same test once and measured
(soundmeter.py); `find` then answers "dark, wide, slowly moving, long tail" or "like this one, but airier".

The scan is its own process (`tunetrack sounds scan`), at low priority: it goes on when the app or an agent's tools
close, and keeps what it has done, so it can be stopped and started again. Its figures are in
`<library>/sounds.sqlite3` (made again by scanning); the user's favourites are in `<library>/favourites.json`.

A preset is "preset:<plugin>/<path under its preset folder>". Putting it on a track saves it as a patch first."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from pathlib import Path

import numpy as np

from . import config, plugins, soundmeter, synths, theory
from .model import Clip, Device, Note, Project, Track

SR = 48000
BATCH = {"preset": 16, "patch": 16, "sfz": 8, "synth": 12}
BATCH_BIG = 4             # sampled plugins (HALion, BBC): each sound takes a lot of memory
ALIVE_S = 30.0            # a scan that has not been heard of for this long is over
_FOLDERS_OUT = {"tutorials", "templates", "vocoder"}  # preset folders with nothing to play from a key


# ---- what there is ----------------------------------------------------------------------------------------------

def preset_roots() -> dict[str, list[Path]]:
    """{plugin: the folders of .fxp presets installed with it}. Surge XT keeps its own beside the plugin or in
    ProgramData; config `preset_dirs` ({plugin: [folders]}) adds others."""
    cfg = config.load_config()
    names = {p["name"] for p in plugins.load_registry()["plugins"] if p["kind"] == "instrument"}
    out: dict[str, list[Path]] = {}
    if "Surge XT" in names:
        homes = [Path(d) / "Surge Synth Team" / "SurgeXTData" for d in cfg.get("vst3_dirs", [])]
        homes.append(Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Surge XT")
        out["Surge XT"] = [h / f for h in homes for f in ("patches_factory", "patches_3rdparty") if (h / f).is_dir()]
    for name, dirs in (cfg.get("preset_dirs") or {}).items():
        if name in names:
            out.setdefault(name, []).extend(Path(d) for d in dirs if Path(d).is_dir())
    return {k: v for k, v in out.items() if v}


def _presets() -> list[dict]:
    kept = {str(m.get("source", "")).lower() for m in plugins.list_patches()}
    out, seen = [], set()
    for plugin, roots in preset_roots().items():
        for root in roots:
            for d, dirs, files in os.walk(root):
                dirs[:] = sorted(x for x in dirs if x.lower() not in _FOLDERS_OUT)
                rel = os.path.relpath(d, root.parent).replace(os.sep, "/")
                groups = [g.lower() for g in rel.split("/")[1:]]
                for f in sorted(files):
                    name, ext = os.path.splitext(f)
                    sid, path = f"preset:{plugin}/{rel}/{name}", os.path.join(d, f)
                    if ext.lower() == ".fxp" and sid not in seen and path.lower() not in kept:
                        seen.add(sid)
                        out.append({"id": sid, "source": "preset", "name": name, "by": plugin, "tags": groups, "file": path})
    return out


def _is_drums(m: dict) -> bool:
    return bool(m.get("drum_map") or m.get("role") in ("drums", "percussion")
                or {"drums", "kit", "percussion"} & {str(t).lower() for t in m.get("tags", [])})


def items() -> list[dict]:
    """Every sound the scan covers: id, source, name, by, tags, and the file it depends on. Drums are left out
    (drum_kits has them)."""
    from . import gear
    out = [{"id": f"patch:{m['id']}", "source": "patch", "name": m["name"], "by": m["plugin"], "meta": m,
            "tags": [*m.get("tags", []), *([m["role"]] if m.get("role") else [])], "file": plugins.state_file(m)}
           for m in plugins.list_patches(kind="instrument") if not _is_drums(m)]
    for name, (_t, about, params) in synths.SYNTHS.items():
        if name != "drums":
            out.append({"id": f"synth:{name}", "source": "synth", "name": name, "by": "built-in", "tags": [],
                        "about": about, "key": json.dumps(params, sort_keys=True, default=str)})
    for f in gear._sfz_files():
        it = gear._sfz_item(f)
        if it["type"] != "Drums / Percussion":
            out.append({"id": it["id"], "source": "sfz", "name": it["name"], "by": it["by"], "tags": [], "file": f})
    return out + _presets()


LISTED_S = 30.0           # searches this close together share one look through the folders
_listed: dict = {}


def _all(fresh: bool = False) -> list[dict]:
    """items(), as they were at most LISTED_S ago."""
    if fresh or time.time() - _listed.get("at", 0) > LISTED_S:
        _listed.update(items=items(), at=time.time())
    return _listed["items"]


def _stamp(it: dict) -> str:
    """Changes when the sound may have: what was measured before no longer counts."""
    parts = [soundmeter.VERSION, it.get("key", "")]
    if it.get("file"):
        try:
            st = Path(it["file"]).stat()
            parts += [st.st_size, int(st.st_mtime)]
        except OSError:
            parts.append("gone")
    m = it.get("meta") or {}
    parts += [m.get("channel"), m.get("dynamics_cc"), m.get("range")]
    return hashlib.sha1(json.dumps(parts).encode()).hexdigest()[:12]


# ---- what is kept -----------------------------------------------------------------------------------------------

def _db() -> sqlite3.Connection:
    config.HOME.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(config.HOME / "sounds.sqlite3", timeout=20)
    db.execute("CREATE TABLE IF NOT EXISTS sounds (id TEXT PRIMARY KEY, stamp TEXT, found TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS scan (one INTEGER PRIMARY KEY CHECK (one = 1), state TEXT, stop INTEGER)")
    return db


def _measured() -> dict[str, tuple[str, dict]]:
    with closing(_db()) as db:
        return {i: (s, json.loads(f)) for i, s, f in db.execute("SELECT id, stamp, found FROM sounds")}


def _keep(rows: list[tuple[str, str, dict]]) -> None:
    with closing(_db()) as db, db:
        db.executemany("INSERT OR REPLACE INTO sounds VALUES (?, ?, ?)", [(i, s, json.dumps(f)) for i, s, f in rows])


_fav_lock = threading.Lock()


def favourites() -> list[str]:
    try:
        return list(json.loads((config.HOME / "favourites.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []


def favourite(sound: str, on: bool = True) -> dict:
    """Mark a sound as one of the user's favourites, or take the mark off."""
    with _fav_lock:
        have = [f for f in favourites() if f != sound]
        if on:
            _item(sound)  # an id that is no sound is refused
            have.append(sound)
        config.HOME.mkdir(parents=True, exist_ok=True)
        tmp = config.HOME / "favourites.json.tmp"
        tmp.write_text(json.dumps(have, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(config.HOME / "favourites.json")
    return {"favourites": have}


def _item(sound: str) -> dict:
    it = next((i for i in _all() if i["id"].lower() == sound.lower()), None)
    if it is None and sound.startswith(("kit:", "drum:", "vst3:")):
        return {"id": sound, "source": sound.split(":")[0], "name": sound.split(":", 1)[1], "by": "", "tags": []}
    if it is None and sound.startswith("patch:"):
        m = plugins.get_patch(sound[6:])  # drums and effects: no figures, but a sound all the same
        return {"id": sound, "source": "patch", "name": m["name"], "by": m["plugin"], "tags": m.get("tags", [])}
    if it is None:
        raise KeyError(f"No sound {sound!r}. Use an id as sounds() gives it.")
    return it


# ---- presets on tracks --------------------------------------------------------------------------------------------

def _preset_file(sid: str) -> tuple[str, Path]:
    """(plugin, file) of a preset id."""
    plugin, _, rel = sid.removeprefix("preset:").partition("/")
    for root in preset_roots().get(plugin, []):
        f = root.parent / f"{rel}.fxp"
        if rel.startswith(root.name + "/") and f.is_file() and root.resolve() in f.resolve().parents:
            return plugin, f
    raise KeyError(f"No preset {sid!r}. Use an id as sounds() gives it.")


def _write_state(f: Path, out: Path) -> Path:
    from .worker import fxp_chunk, vst3_state_from_chunk
    chunk = fxp_chunk(str(f))
    if chunk is None:
        raise ValueError(f"{f.name} is not a preset TuneTrack can read")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(vst3_state_from_chunk(chunk))
    return out


def keep_preset(sid: str) -> dict:
    """A preset saved as a patch (the same one each time): its metadata."""
    plugin, f = _preset_file(sid)
    for m in plugins.list_patches():
        if str(m.get("source", "")).lower() == str(f).lower():
            return m
    groups = sid.partition("/")[2].split("/")[1:-1]
    pid = plugins.slug(" ".join([plugin, *groups, f.stem]))
    if plugins.patch_path(pid).exists():  # cut short, or another preset of that name
        pid = f"{pid[:52]}-{hashlib.sha1(sid.encode()).hexdigest()[:6]}"
    state = _write_state(f, config.PATCH_DIR / f"{pid}.state")
    old = _measured().get(sid)
    meta = plugins.save_patch({
        "id": pid, "name": f.stem, "plugin": plugin, "kind": "instrument", "tags": [g.lower() for g in groups],
        "description": f"{plugin} preset {'/'.join([*groups, f.stem])}", "state": state.name, "source": str(f),
        "created": time.strftime("%Y-%m-%d %H:%M")})
    new = f"patch:{pid}"
    _listed.clear()
    if old:  # it is the same sound: what was measured holds
        _keep([(new, _stamp({"file": state, "meta": meta}), old[1])])
    if sid in favourites():
        favourite(new)
        favourite(sid, False)
    return meta


def preset_device(sid: str, folder: Path | None = None) -> Device:
    """A preset to listen to, without saving a patch."""
    plugin, f = _preset_file(sid)
    out = (folder or config.HOME / "auditions") / "presets" / f"{hashlib.sha1(sid.encode()).hexdigest()[:16]}.state"
    return Device("vst3", plugin, state=str(_write_state(f, out)))


# ---- the scan -----------------------------------------------------------------------------------------------------

def _test_of(it: dict, folder: Path) -> tuple[Track, list[tuple]]:
    """The track that plays a sound its test, and the notes of it. it["root"]: hold this note, not the usual one."""
    meta, lo, hi, avoid = it.get("meta") or {}, 0, 127, ()
    if it["source"] == "sfz":
        from . import sfz
        d = sfz.describe(Path(it["file"]))
        (lo, hi), avoid = d["range"], tuple(d["keyswitches"])
    elif meta.get("range"):
        lo, hi = int(meta["range"][0]), int(meta["range"][1])
    words = " ".join([it["name"], *it["tags"]]).lower()
    root = 36 if re.search(r"\bbass(es)?\b", words) else 60
    if not lo <= root <= hi:
        near = [k for k in soundmeter.RANGE_KEYS if lo <= k <= hi]
        root = min(near, key=lambda k: abs(k - root)) if near else (lo + hi) // 2
    root = it.get("root", root)
    notes, length = soundmeter.plan(root, lo, hi, avoid)
    if it["source"] == "preset":
        dev = preset_device(it["id"], folder)
    elif it["source"] == "patch":
        dev = Device("vst3", meta["plugin"], patch=meta["id"])
    else:
        dev = Device(it["source"], it["id"].partition(":")[2])
    cc = {str(meta["dynamics_cc"]): [[0.0, 100.0]]} if meta.get("dynamics_cc") else {}
    clip = Clip(id="c", start=0, length=length, notes=[Note(k, s, d, soundmeter.VEL) for k, s, d in notes], cc=cc)
    return Track(id="t", name=it["name"], instrument=dev, clips=[clip]), notes


def _to_file_limits(f: dict, file: Path) -> dict:
    """The test plays one note an octave; an SFZ file says where its keys really end. A range that reached the outermost
    note tried goes on to there, and one too slow for the test's short notes has the file's word for all of it."""
    from . import sfz
    if "range" in f:
        d = sfz.describe(file)
        lo, hi = d["range"]
        tried = [k for k in soundmeter.RANGE_KEYS if lo <= k <= hi and k not in d["keyswitches"]] + [f["root"]]
        a, z = f["range"]
        slow = f.get("attack_s", 0) > soundmeter.RANGE_DUR
        f["range"] = [lo if slow or a <= min(tried) else a, hi if slow or z >= max(tried) else z]
        f["range_known"] = True
    return f


class _Scanner:
    def __init__(self, threads: int | None = None):
        self.dir = config.HOME / "sound-scan"
        self.threads = threads or max(2, (os.cpu_count() or 4) // 2)
        self.eng = None

    def engine(self):
        from . import live
        if self.eng is None or not self.eng.alive():
            self.eng = live.Engine(no_device=True, threads=self.threads)
            lower_priority(self.eng.proc.pid)
        return self.eng

    def close(self) -> None:
        if self.eng is not None:
            self.eng.close()
            self.eng = None

    def play(self, batch: list[dict]) -> list[dict]:
        """What each sound of a batch measured. One that breaks the batch is found by playing them one by one."""
        import soundfile as sf
        p = Project(name="sound scan", tempo=60.0, sample_rate=SR, tail=0.0, path=self.dir)
        found: list[dict | None] = [None] * len(batch)
        plans: dict[str, tuple[int, list]] = {}
        for i, it in enumerate(batch):
            try:
                t, notes = _test_of(it, self.dir)
            except Exception as e:  # noqa: BLE001 - a broken file is a result, not the end of the scan
                found[i] = {"error": str(e)[:200]}
                continue
            t.id = f"{hashlib.sha1(it['id'].encode()).hexdigest()[:12]}"  # a new strip: its plugin starts afresh
            plans[t.id] = (i, notes)
            p.tracks.append(t)
        if not p.tracks:
            return found
        n = int(soundmeter.plan()[1] * SR)
        taps = {t.id: str(self.dir / f"{t.id}.wav") for t in p.tracks}
        try:
            eng = self.engine()
            warned = eng.load(p).get("warnings", [])
            eng.call("render", timeout=120 + 15 * len(p.tracks), out="", length=n, taps=taps)
            for tid, (i, notes) in plans.items():
                x = sf.read(taps[tid], dtype="float32", always_2d=True)[0].T
                found[i] = soundmeter.measure(x, SR, notes)
                if batch[i]["source"] == "sfz":
                    _to_file_limits(found[i], Path(batch[i]["file"]))
                if found[i].get("silent") and (why := [w for w in warned if f"'{batch[i]['name']}'" in w]):
                    found[i] = {"error": why[0][:200]}
        except Exception as e:  # noqa: BLE001 - a plugin crashed or hung: start again without it
            if self.eng is not None:
                if self.eng.alive():
                    self.eng.proc.kill()
                self.eng = None
            if len(p.tracks) == 1:
                found[next(iter(plans.values()))[0]] = {"error": str(e)[:200]}
            else:
                for i, _notes in plans.values():
                    found[i] = self.play([batch[i]])[0]
        finally:
            for f in taps.values():
                Path(f).unlink(missing_ok=True)
        again = [i for i, f in enumerate(found) if f.get("try") and "root" not in batch[i]]
        if again:  # silent at the usual note but not at another (a piccolo)
            for i, f in zip(again, self.play([{**batch[i], "root": found[i]["try"]} for i in again])):
                found[i] = f
        return found


def lower_priority(pid: int | None = None) -> None:
    """Let everything else on the computer go first."""
    if os.name != "nt":
        return
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x0200, False, pid or os.getpid())  # PROCESS_SET_INFORMATION
    if h:
        k.SetPriorityClass(ctypes.c_void_p(h), 0x4000)  # BELOW_NORMAL
        k.CloseHandle(ctypes.c_void_p(h))


def _todo(only: str | None = None) -> tuple[list[dict], int, dict]:
    """(sounds not measured as they are now, how many there are, what is measured by id)."""
    have, every = _measured(), _all()
    todo = [i for i in every if (not only or i["source"] == only) and have.get(i["id"], ("",))[0] != _stamp(i)]
    return todo, len(every), have


def _big(it: dict) -> bool:
    """A plugin that loads samples: slow, and heavy on memory."""
    return it["source"] == "patch" and it["by"] not in preset_roots()


def _work(its: list[dict]) -> int:
    """How long sounds take to measure, against each other."""
    big = sum(map(_big, its))
    return len(its) + 2 * big


def _batches(todo: list[dict]):
    order = {"patch": 0, "synth": 1, "sfz": 2, "preset": 3}
    groups: dict[tuple, list[dict]] = {}
    for it in todo:
        groups.setdefault((order[it["source"]], it["by"] if it["source"] in ("patch", "preset") else ""), []).append(it)
    for _k, its in sorted(groups.items(), key=lambda g: g[0]):
        size = BATCH_BIG if _big(its[0]) else BATCH[its[0]["source"]]
        for i in range(0, len(its), size):
            yield its[i:i + size]


def _scan_row() -> tuple[dict, bool]:
    with closing(_db()) as db:
        row = db.execute("SELECT state, stop FROM scan").fetchone()
    return (json.loads(row[0]), bool(row[1])) if row else ({}, False)


def _running(st: dict) -> bool:
    return bool(st.get("on")) and time.time() - st.get("at", 0) < ALIVE_S


def scan(only: str | None = None, limit: int | None = None, threads: int | None = None, progress=None) -> dict:
    """Measure every sound that has not been, here and now (scan_start does it in the background). only: patch, sfz,
    synth or preset."""
    from .live import engine_exe
    if engine_exe() is None:
        raise RuntimeError("scanning sounds needs the live engine: see engine/README.md")
    with closing(_db()) as db:  # one scan at a time, whoever starts it
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT state FROM scan").fetchone()
        if row and _running(json.loads(row[0])):
            db.rollback()
            return scan_state()
        st = {"on": True, "at": time.time(), "pid": os.getpid(), "started": time.time(), "done": 0, "total": 0, "errors": 0}
        db.execute("INSERT OR REPLACE INTO scan VALUES (1, ?, 0)", (json.dumps(st),))
        db.commit()
    lock, over = threading.Lock(), threading.Event()

    def tell(**kw) -> None:
        with lock:
            st.update(kw, at=time.time())
            with closing(_db()) as db, db:
                db.execute("UPDATE scan SET state = ?", (json.dumps(st),))

    def beat() -> None:
        while not over.wait(5):
            tell()

    threading.Thread(target=beat, daemon=True).start()
    lab = _Scanner(threads)
    try:
        _all(fresh=True)
        todo, _every, _have = _todo(only)
        todo = todo[:limit] if limit else todo
        tell(total=len(todo), work=_work(todo), worked=0)
        for batch in _batches(todo):
            if _scan_row()[1]:
                break
            tell(now=batch[0]["name"])
            found = lab.play(batch)
            _keep([(it["id"], _stamp(it), f) for it, f in zip(batch, found)])
            tell(done=st["done"] + len(batch), worked=st["worked"] + _work(batch), errors=st["errors"] + sum("error" in f for f in found))
            if progress:
                progress(f"{st['done']}/{st['total']} {batch[-1]['name']}")
    finally:
        over.set()
        lab.close()
        import shutil
        shutil.rmtree(lab.dir, ignore_errors=True)
        tell(on=False, now=None)
    return scan_state()


def scan_start() -> dict:
    """Measure what is not measured yet, in a process of its own that outlives this one."""
    st = scan_state()
    if st["scanning"] or not st["to_scan"]:
        return st
    flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    subprocess.Popen([config.python_exe(), "-m", "tunetrack.cli", "sounds", "scan"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, cwd=str(config.ROOT))
    for _ in range(40):  # until it says it is there
        time.sleep(0.25)
        if _running(_scan_row()[0]):
            break
    return scan_state()


def scan_stop() -> dict:
    """Ask the scan to stop after the sounds it is playing now. What it has measured is kept."""
    with closing(_db()) as db, db:
        db.execute("UPDATE scan SET stop = 1")
    return scan_state()


def scan_state() -> dict:
    """How far the scan is: sounds in all, still to scan, and while it runs how many of this run are done."""
    st, stop = _scan_row()
    on = _running(st)
    todo, every, _have = _todo()
    out = {"sounds": every, "to_scan": len(todo), "scanning": on}
    if on:
        out.update(done=st["done"], total=st["total"], now=st.get("now"), stopping=stop)
        if st.get("worked"):
            out["minutes_left"] = math.ceil((time.time() - st["started"]) / st["worked"] * (st["work"] - st["worked"]) / 60)
    return out


# ---- the words --------------------------------------------------------------------------------------------------

# What a word asks of which figure: 1 the most there is, 0 the least. The first that matches takes its words.
_W = [(re.compile(rf"\b(?:{p})\b"), want) for p, want in (
    (r"(?:leav\w+ |with )?(?:lots of )?(?:room|space) for (?:the |a )?bass|(?:no|little|without|less) (?:low end|lows?|bass)|"
     r"thin|light(?:er)?", {"low": 0}),
    (r"low end|deep(?:er)?|sub(?:by)?|heav(?:y|ier)|fat(?:ter)?|full(?:er)?", {"low": 1}),
    (r"slow(?:ly)?[ -](?:mov\w+|evolv\w+|drift\w+|chang\w+|shift\w+|movement|motion)|evolv\w+|drift\w+|morph\w+|"
     r"mov(?:es|ing)|movement|motion|alive|restless", {"slow": 1}),
    (r"still(?:er)?|static|stead(?:y|ier)|motionless|unmoving", {"move": 0}),
    (r"puls\w+|rhythmic|throb\w*|wobbl\w+|chopp\w+", {"pulse": 1}),
    (r"shimmer\w*|flutter\w*|trembl\w*|tremolo|vibrat\w+|flicker\w*", {"fast": 1}),
    (r"(?:slow|soft|gentle)(?:er)?[ -]attack|swell\w*|fad(?:es|ing) in|fades? in|blooms?|blooming", {"attack": 1}),
    (r"(?:fast|sharp|hard|quick)(?:er)?[ -]attack|punch\w*|snapp\w+|percussive|immediate", {"attack": 0}),
    (r"plucky|plucked", {"attack": 0, "lasts": 0}),
    (r"long(?:er)?[ -](?:tails?|releases?|ring|reverb)|ring(?:s|ing)(?: out| on)?|linger\w*|wash\w*|long(?:er)?|"
     r"reverb\w*|spacey|spacy", {"ring": 1}),
    (r"short(?:er)?(?:[ -](?:tails?|releases?))?|dr(?:y|ier)|tight(?:er)?|no tail", {"ring": 0}),
    (r"sustain\w*|held|drones?|endless|holds?", {"lasts": 1}),
    (r"decay\w*|dies away|dying", {"lasts": 0}),
    (r"warm(?:er)?", {"bright": 0.25, "air": 0.3}),
    (r"dark(?:er)?|dull(?:er)?|muffled|mellow(?:er)?|murky", {"bright": 0}),
    (r"bright(?:er)?|brilliant|sparkl\w+|glass\w+|crisp(?:er)?|shiny", {"bright": 1}),
    (r"air(?:y|ier)|breath\w+|nois(?:y|ier)|wind(?:y|ier)|hiss\w*|dust(?:y|ier)|grain\w*|textur\w+", {"air": 1}),
    (r"solid|pur(?:e|er)|clean(?:er)?|clear(?:er)?|tonal|smooth(?:er)?", {"air": 0}),
    (r"wid(?:e|er)|spacious|stereo|huge", {"width": 1}),
    (r"narrow(?:er)?|mono|cent(?:er|re)d", {"width": 0}),
    (r"loud(?:er)?", {"level": 1}), (r"quiet(?:er)?", {"level": 0}),
    (r"arps?|arpeggi\w+|sequence[rds]*|plays (?:by )?itself|self[- ]playing", {"notes": 1}),
)]
_MORE = re.compile(r"\b(very|really|extremely|super|much)\s*$")
_LESS = re.compile(r"\b(slightly|fairly|a bit|a little|somewhat|quite)\s*$")
_NOT = re.compile(r"\b(not|no|without|less|never|non)(?: (?:too|very|so|a|any))?\s*$")
_FILLER = set("a an the and or with that but some something sound sounds sounding of in for to is it its which very really "
              "not no without less more bit little slightly fairly quite too so tone tones kind like this one patch patches "
              "extremely super much somewhat any has have nice good i want need under over".split())
AXES = ("bright", "air", "width", "low", "slow", "pulse", "fast", "move", "attack", "lasts", "ring", "level", "notes")


def words(text: str) -> tuple[list[tuple[str, float, float]], list[str]]:
    """([(figure, what is wanted of it 0-1, how much it counts)], the words left over: names and tags to look for)."""
    left = re.sub(r"[^\w\s-]", " , ", (text or "").lower())
    out = []
    for rx, want in _W:
        while m := rx.search(left):
            before = left[:m.start()]
            weight, near, flip = 1.0, 0.0, False
            if q := _MORE.search(before):
                weight = 1.6
            elif q := _LESS.search(before):
                near = 0.5
            elif q := _NOT.search(before):
                flip = True
            for a, v in want.items():
                v = 1 - v if flip else v
                out.append((a, v + near * (0.5 - v), weight))
            left = (before[:q.start()] if q else before) + " , " + left[m.end():]
    names = [w for w in re.findall(r"[\w-]+", left) if w not in _FILLER and len(w) > 1]
    return out, names


def _figures(f: dict) -> dict[str, float]:
    held = min(1.0, f["lasts_s"] / 8)  # what dies away does not go on moving
    return {"bright": f["bright_hz"], "air": f["air"], "width": f["width"], "low": f["low_pct"], "slow": f["slow"] * held,
            "pulse": f["pulse"], "fast": f["fast"], "move": f["slow"] + f["pulse"] + f["fast"], "attack": f["attack_s"],
            "lasts": f["lasts_s"], "ring": f["ring_s"], "level": f["level_db"],
            "notes": max(f["notes"], min(0.3, (max(f["pulse"], f["fast"]) - 8) / 30))}  # chopped up counts too


def describe(f: dict) -> str:
    """A sound's figures in a line."""
    if f.get("error"):
        return f"could not be played: {f['error']}"
    if f.get("silent"):
        return "silent"
    hz, out = f["bright_hz"], []
    out.append(("very dark" if hz < 350 else "dark" if hz < 600 else "mid" if hz < 1100 else "bright" if hz < 2000
                else "very bright") + f" {hz} Hz")
    if f["air"] >= 0.35:
        out.append("noise" if f["air"] >= 0.75 else "airy")
    out.append("mono" if f["width"] < 0.03 else "narrow" if f["width"] < 0.15 else "stereo" if f["width"] < 0.3 else "wide")
    if f["low_pct"] >= 35:
        out.append(f"{f['low_pct']}% low end")
    if f["notes"] >= 0.2:
        out.append("plays its own notes")
    moves = max(("slow", "pulse", "fast"), key=lambda k: f[k])
    if f["lasts_s"] >= 3:
        if f[moves] < 1.2:
            out.append("still")
        elif moves != "slow" and f[moves] >= 8:
            out.append(f"rhythmic {f['rate_hz']:g} Hz")
        else:
            rate = f" {f['rate_hz']:g} Hz" if f["rate_hz"] else ""
            out.append(("gently " if f[moves] < 2.5 else "")
                       + {"slow": "drifts", "pulse": "pulses", "fast": "shimmers"}[moves] + rate)
    if f["attack_s"] >= 0.3:
        out.append(f"fades in {f['attack_s']:g} s")
    if f["lasts_s"] < soundmeter.HOLD:
        out.append(f"dies away in {f['lasts_s']:g} s")
    if f["ring_s"] >= 1:
        out.append(f"rings {f['ring_s']:g} s" + ("+" if f["ring_s"] >= soundmeter.TAIL - 0.2 else ""))
    if f["offset"]:
        out.append(f"sounds {f['offset']:+d} semitones")
    elif f["offset"] is None and f["air"] < 0.75:
        out.append("no clear pitch")
    return ", ".join(out)


# ---- finding ----------------------------------------------------------------------------------------------------

def _shape(f: dict) -> np.ndarray:
    """Where a sound's energy is, per octave, adding up to 1."""
    e = 10 ** (np.array(f["bands"], dtype=float) / 20)
    return e / e.sum()


def _overlap(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.minimum(a, b).sum())


def _reach(f: dict) -> list[int] | None:
    """The notes it plays; None for one that comes in slower than the test's short notes last: not known."""
    return f["range"] if f.get("range_known") or f["attack_s"] <= soundmeter.RANGE_DUR else None


def _known(sound: str, have: dict) -> dict:
    """The figures of one sound by its id."""
    key = next((k for k in have if k.lower() == sound.lower()), None)
    f = have[key][1] if key else None
    if f is None:
        raise KeyError(f"{sound!r} is not measured: use an id as sounds() gives it, or scan first")
    if "bands" not in f:
        raise ValueError(f"{sound} has no figures: {describe(f)}")
    return f


def find(want: str = "", like: str | None = None, beside: list[str] | None = None, together: int | None = None,
         plays: str | None = None, source: str | None = None, only_favourites: bool = False, count: int = 8) -> dict:
    """The sounds that fit best. want: words for the sound plus names or tags ("dark wide slowly moving pad"); like: an
    id, and want then says what should differ; beside: ids that will sound with it, whose bands it should keep out of;
    together: pick this many that keep out of each other's way; plays: "C2-G4", notes it has to reach."""
    have, faves = _measured(), set(favourites())
    every = _all()
    pool = [(i, have[i["id"]][1]) for i in every if i["id"] in have and "bands" in have[i["id"]][1]]
    if not pool:
        return {"sounds": [], "note": "nothing is measured yet: sounds(scan=\"start\") does it in the background"}
    count = max(1, min(int(count), 60))
    asked, names = words(want)
    fig = [_figures(f) for _i, f in pool]
    # each figure as a share of the sounds that have less of it: "dark" means dark for what there is here
    rank = {}
    for a in AXES:
        v = np.array([g[a] for g in fig], dtype=float)
        s = np.sort(v)
        rank[a] = np.searchsorted(s, v, side="left") / max(1, len(s) - 1)
        if a == "notes":
            rank[a] = np.minimum(v / 0.3, 1.0)
        elif a in ("lasts", "ring"):  # many share the top value: it is still the most there is
            rank[a] = np.where(v >= s[-1] - 0.05, 1.0, rank[a])
    miss = np.zeros(len(pool))
    keep = np.ones(len(pool), dtype=bool)
    ref = None
    if like:
        ref = _known(like, have)
        where = next((n for n, (i, _f) in enumerate(pool) if i["id"].lower() == like.lower()), None)
        if where is None:
            raise KeyError(f"{like!r} is not on this computer any more")
        base = {a: (rank[a][where], 0.7) for a in AXES if a not in ("level", "move")}
        for a, target, weight in asked:  # a step from where it is, towards what is asked
            at = rank[a][where]
            step = float(np.clip(target - at, -0.35 * weight, 0.35 * weight))
            base[a] = (at + step, 2.0 * weight)
            if abs(step) > 0.05:  # "brighter" is brighter, however alike the rest is
                keep &= (rank[a] - at) / step >= 0.4
        for a, (target, weight) in base.items():
            miss += weight * (rank[a] - target) ** 2
        total = sum(w for _t, w in base.values())
        if not any(a in ("bright", "low", "air") for a, _t, _w in asked):
            shape = _shape(ref)
            miss += 3.0 * np.array([(1 - _overlap(shape, _shape(f))) ** 2 for _i, f in pool])
            total += 3.0
        score = 1 - np.sqrt(miss / total)
    elif asked:
        for a, target, weight in asked:
            miss += weight * (rank[a] - target) ** 2
        score = 1 - np.sqrt(miss / sum(w for _a, _t, w in asked))
    else:
        score = np.full(len(pool), 0.5)
    if not like and not any(a == "notes" for a, _t, _w in asked):
        score = score - 0.25 * rank["notes"]  # a sequence is only wanted when asked for
    # the user's taste: a favourite goes first among equals, and what is near the favourites goes a little ahead
    liked = [n for n, (i, _f) in enumerate(pool) if i["id"] in faves]
    if liked:
        space = np.stack([rank[a] for a in AXES if a not in ("level", "move")], axis=1)
        near = np.min([np.sqrt(((space - space[n]) ** 2).mean(axis=1)) for n in liked], axis=0)
        score = score + 0.05 * np.clip(1 - near / 0.3, 0, 1)
        score[liked] += 0.05
    ignored = []
    hay = [" ".join([i["name"], i["by"], *i["tags"], i.get("about", ""), i["id"]]).lower() for i, _f in pool]
    for w in names:
        stem = re.sub(r"(?<=\w{3})s$", "", w)
        hit = np.array([stem in h for h in hay])
        if hit.any():
            keep &= hit
        else:
            ignored.append(w)
    if not re.search(r"drum|perc|hat|kick|snare|cymbal|clap|tom", " ".join(names)) \
            and not (like and _is_drums(pool[where][0])):  # only when asked for
        keep &= np.array([not _is_drums(i) for i, _f in pool])
    if source:
        keep &= np.array([i["source"] == source for i, _f in pool])
    if only_favourites:
        keep &= np.array([i["id"] in faves for i, _f in pool])
    if plays:
        ends = [theory.note_number(x) for x in re.findall(r"[A-Ga-g][#b]?-?\d", plays)]
        if not ends:
            raise ValueError("plays: notes, e.g. \"C2-G4\"")
        # the test plays one note an octave, so the ends are known to within one
        keep &= np.array([r is None or (r[0] - 6 <= min(ends) and max(ends) <= r[1] + 11)
                          for r in (_reach(f) for _i, f in pool)])
    if like:
        keep &= np.array([i["id"].lower() != like.lower() for i, _f in pool])
    order, same = [], set()
    for n in np.argsort(-score, kind="stable"):  # one sound saved under two names is one answer
        twin = (describe(pool[n][1]), round(pool[n][1]["level_db"]), tuple(pool[n][1]["bands"]))
        if keep[n] and twin not in same:
            same.add(twin)
            order.append(int(n))
    others = [_shape(_known(b, have)) for b in beside or []]
    if others or together:
        # among the best, one at a time: how well it fits, less how much it covers what is already there
        near = order[:max(60, len(order) // 20)]
        picked: list[int] = []
        shapes = {n: _shape(pool[n][1]) for n in near}
        while near and len(picked) < (together or count):
            against = others + ([shapes[n] for n in picked] if together else [])
            best = max(near, key=lambda n: score[n] - 0.6 * max((_overlap(shapes[n], o) for o in against), default=0.0))
            picked.append(best)
            near.remove(best)
        order = picked
    out: dict = {"sounds": []}
    for n in order[:together or count]:
        i, f = pool[n]
        row = {"id": i["id"], "fit": round(float(min(score[n], 1.0)), 2), "sound": describe(f),
               "level_db": f["level_db"]}
        if _reach(f):
            row["range"] = "-".join(theory.note_name(k) for k in f["range"])
        if i["tags"] and i["source"] != "sfz":
            row["tags"] = " ".join(dict.fromkeys(i["tags"]))
        if i["id"] in faves:
            row["favourite"] = True
        out["sounds"].append(row)
    if ignored:
        out["ignored"] = ignored
    if ref is not None:
        out["like"] = describe(ref)
    left = sum(i["id"] not in have for i in every)
    if left:
        out["note"] = f"{left} sounds are not measured yet"
    return out


def about(sound: str) -> dict:
    """What was measured of one sound, for the gear drawer."""
    got = _measured().get(sound)
    return {"id": sound, "sound": describe(got[1]) if got else None, "favourite": sound in favourites()}
