"""The editor server's live engine: one `live.Player`, started on the first play, that follows whatever the Desk
shows (the session or one of its takes) and reloads when that project file changes.

It holds the audio interface only while LIVE is on. Loading a session's plugins takes seconds, so the engine is
kept warm: `warm()` starts it with no audio device and loads the project ahead of the first play (the app does that
at start-up and whenever another project opens), and `off(keep=True)` closes the device but leaves every plugin
loaded, so turning LIVE on again only reopens the interface. With the device closed Cubase can have the ASIO driver.
`off()` (and the app quitting) shuts the engine down. The config's `live_keep_warm: false` turns warming off.

Tracking lives here too: which tracks are armed and monitored (`arm`; kept by this process, not in the project),
the metronome, and `record` / `record_stop`, which writes what was recorded into the project the Desk shows
(tracking.py).
"""
from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path

from . import api, config, gear, live, synths, tracking
from . import engine as engine_mod
from .model import Project

NO_DEVICE = False  # tests: run the engine without opening an audio output
SETTLE_CAP_S = 15.0  # longest the first play waits for instruments to load their sounds
POST_ROLL_S = 0.5    # how long the transport plays on after a punch out (what was played there is still arriving)
WINDOW_QUIET_S = 1.0  # how long a plugin window's knobs rest before what was set there is saved into the project

_lock = threading.RLock()
_player: live.Player | None = None
_view: Path | None = None
_status: dict = {"loading": False, "error": None, "warnings": []}
_watching = False
_armed: dict[str, dict] = {}  # {track id: {"arm": bool, "monitor": bool}} for the project in view
_inputs: dict = {}            # what the engine last said can be recorded: {"audio": [names], "midi": [names]}
_rec: dict | None = None      # the recording in progress
_done: dict = {"n": 0}        # the last recording that ended by itself (a punch out): {"n", "recorded" | "record_error"}
_click = False
_guide: float | None = None   # dB of the picture's own sound under the music (None: off); kept across takes
_monitor: dict = {"dim": False, "mono": False, "db": 0.0}  # the control room: what the speakers get, never the mix
_note: str | None = None      # said once the engine is up: the chosen device was not there
_open = False                 # the engine has the audio device (LIVE is on); False with an engine = kept warm
_settle_until = 0.0           # monotonic time a fresh engine's instruments have their sounds loaded by


def _pref(key: str, value=...):
    """A setting of this computer kept in the library's config (which device, which input device)."""
    cfg = config.load_config()
    if value is ...:
        return cfg.get(key) or None
    if value:
        cfg[key] = value
    else:
        cfg.pop(key, None)
    config.save_config(cfg)
    return value


def available() -> bool:
    return live.engine_exe() is not None


def _watch() -> None:
    """Keep the engine in step with the project file it plays, for as long as the engine lives."""
    global _watching
    try:
        while True:
            time.sleep(0.3)
            with _lock:
                p = _player
                if p is None or not p.engine.alive():
                    return
                tk = p.engine.tick
                if _rec is not None and tk.get("recording") and not tk.get("playing"):
                    # the transport stopped by itself after the punch out
                    out = record_stop()
                    _done.update(n=_done["n"] + 1, recorded=out.get("recorded"), record_error=out.get("record_error"))
                    continue
                try:
                    res = p.sync()
                    if res is not None:
                        _status.update(warnings=list(res.get("warnings", [])), error=None)
                    if _view is not None and tk.get("edits"):
                        _keep_window_edits(p)
                except (OSError, ValueError, KeyError):
                    pass  # the file is mid-write or briefly unreadable: look again
                except live.EngineError as e:
                    _status["error"] = str(e)
    finally:
        _watching = False


def keep_warm() -> bool:
    """Whether the engine stays loaded between LIVE sessions (config `live_keep_warm`, on unless set false)."""
    return config.load_config().get("live_keep_warm", True) is not False


def _start(path: Path) -> None:
    """Start the engine with no audio device and load `path` (caller holds _lock; _player is None)."""
    global _player, _view, _watching, _settle_until, _open
    _open = False
    try:
        _player = live.Player(path, no_device=NO_DEVICE, standby=not NO_DEVICE, guide=_guide)
        _view = Path(path)
        _player.engine.call("ticks", hz=20)
        if _click:
            _player.engine.call("click", on=True)
        _send_monitor(_player)
    except Exception:
        if _player is not None:
            _player.close()
        _player = None
        raise
    # a fresh engine: instruments are still loading their sounds, and would come in late
    _settle_until = time.monotonic() + min(SETTLE_CAP_S, _player.loaded.get("settle_ms", 0) / 1000)
    if not _watching:
        _watching = True
        threading.Thread(target=_watch, daemon=True).start()


def _point(path: Path) -> None:
    """Have the running engine play another project folder (caller holds _lock)."""
    global _view
    if _rec is not None:
        raise RuntimeError("Recording: stop it before opening something else")
    _armed.clear()
    _player.tracking = {}
    _player.point(path)  # the same engine: devices the two projects share keep playing
    _view = Path(path)


_DEVICE_KEYS = ("type", "name", "sr", "block", "rate", "converted", "ins", "out_latency", "in_latency",
                "input_problem", "device_problem")


def _open_device(p: live.Player) -> None:
    """Give the engine the audio interface: the chosen one, else whatever it picks (caller holds _lock)."""
    global _open, _note
    _note = None
    _open = True
    if NO_DEVICE:
        return
    want = _pref("live_device")
    try:
        p.engine.ready.update(p.engine.call("device", timeout=60, name=want or "", pick=not want, inputs=False),
                              device_problem=None)
        return
    except live.EngineError as e:
        p.engine.ready["device_problem"] = str(e)
    if want:
        # the chosen interface is not there today: whatever the engine picks by itself
        was = p.engine.ready["device_problem"]
        try:
            p.engine.ready.update(p.engine.call("device", timeout=60, pick=True, inputs=False), device_problem=None)
            _note = f"the chosen audio device could not be opened ({was.rstrip('; ')}): using another"
        except live.EngineError:
            pass  # none opens: the first problem stands


def _close_device(p: live.Player) -> None:
    global _open
    _open = False
    try:
        p.stop()
        p.engine.call("close_editors")
        if not NO_DEVICE:
            p.engine.call("device", timeout=30, close=True)
    except live.EngineError:
        pass
    for k in _DEVICE_KEYS:
        p.engine.ready.pop(k, None)


def warm(path: Path | None) -> dict:
    """Load `path` on the engine ahead of the first play, in the background and without taking the audio device.
    Does nothing while LIVE is on (it plays whatever the Desk shows), while recording, or with warming turned off."""
    if path is None or not available() or not keep_warm():
        return state()

    def run() -> None:
        global _player
        with _lock:
            if _open and _player is not None and _player.engine.alive():
                return
            if _rec is not None:
                return
            _status.update(loading=True, error=None)
            try:
                if _player is None or not _player.engine.alive():
                    _player = None
                    _start(Path(path))
                elif Path(path) != _view:
                    _point(Path(path))
                _status["warnings"] = list(_player.loaded.get("warnings", []))
            except Exception as e:  # noqa: BLE001 - said by the transport; the first play tries again
                _status["error"] = str(e)
            finally:
                _status["loading"] = False

    threading.Thread(target=run, daemon=True, name="live-warm").start()
    return state()


def _ensure(path: Path) -> live.Player:
    """The running player, pointed at `path`, with the audio device open. From cold, starting the engine and
    loading a big session takes seconds; from warm (see `warm`) only the device opens."""
    global _player
    with _lock:
        if _player is not None and not _player.engine.alive():
            _player = None
        if _player is not None and Path(path) != _view and _rec is not None:
            raise RuntimeError("Recording: stop it before opening something else")
        _status.update(loading=True)
        try:
            if _player is None:
                _status.update(error=None, warnings=[])
                _start(Path(path))
            elif Path(path) != _view:
                _point(Path(path))
            if not _open:
                _open_device(_player)
            wait = _settle_until - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        except Exception as e:
            _status["error"] = str(e)
            raise
        finally:
            _status["loading"] = False
        _status["warnings"] = list(_player.loaded.get("warnings", [])) + ([_note] if _note else [])
        if _player.loaded.get("device_problem"):
            _status["warnings"].append(_player.loaded["device_problem"])
        return _player


def state() -> dict:
    """What the transport shows. Cheap: read from the engine's last tick, no round trip."""
    p = _player
    alive = bool(p and p.engine.alive())
    out = {"available": available(), "on": alive and _open, "warm": alive and not _open, **_status,
           "view": str(_view) if _view and p else None, "playing": False, "monitor": dict(_monitor)}
    if out["on"]:
        tk, dev = p.engine.tick, p.engine.ready
        out.update(playing=bool(tk.get("playing")), beat=tk.get("beat", 0.0), looping=bool(tk.get("looping")),
                   peaks=tk.get("peaks", {}), gr=reductions(), stereo=tk.get("stereo"),
                   cpu=tk.get("cpu", 0.0), dropouts=tk.get("xruns", 0), rev=p.rev,
                   recording=_rec is not None, click=_click, guide=_guide, armed={k: dict(v) for k, v in _armed.items()},
                   ins=tk.get("ins", []), inputs=_inputs, done=dict(_done), edits=edits(),
                   punch=[_rec["punch"], _rec["until"]] if _rec else None,
                   audition={"armed": bool(_armed)} if gear.is_audition(_view) else None,
                   device={k: dev.get(k) for k in ("type", "name", "sr", "block", "rate", "converted")}
                   if dev.get("name") else None)
        if dev.get("device_problem") and not out["error"]:
            out["error"] = dev["device_problem"]
    return out


def play(path: Path, beat: float = 0.0, loop: bool | None = None) -> dict:
    p = _ensure(path)
    with _lock:
        p.sync()
        p.play(max(0.0, float(beat)), loop)
        p.engine.tick = {**p.engine.tick, "playing": True}  # the answer should not wait for the next tick
    return state()


def stop() -> dict:
    if _rec is not None:
        return record_stop()
    # Not behind _lock: the watcher holds it through a reload, which can take seconds, and a stop must be heard at
    # once (the engine takes it as soon as the line arrives, whatever it is busy with). Engine.call is thread-safe.
    p = _player
    if p is not None and p.engine.alive():
        try:
            p.stop()
        except live.EngineError:
            pass  # it went away: nothing is playing
        p.engine.tick = {**p.engine.tick, "playing": False}
    return state()


def seek(beat: float) -> dict:
    with _lock:
        if _player is not None and _player.engine.alive():
            _player.engine.call("seek", to=_player.sample(max(0.0, float(beat))))
    return state()


def loop(on: bool) -> dict:
    with _lock:
        if _player is not None and _player.engine.alive():
            _player.engine.call("loop", on=bool(on))
    return state()


def mix(path: Path, changes: list) -> dict:
    """A fader, pan or send being dragged: the engine plays the new value at once, without a reload. Changes:
    [{"id": track id or "master", "db"?, "pan"?}, {"id", "to": bus id, "db"}, {"id", "fx": place in the chain,
    "params": a built-in effect's settings}]. Only for the project the engine
    plays, and never starts it; the control saves the edit when it is let go (track_update), and the reload that
    follows sets the same values."""
    p = _player
    if p is None or not p.engine.alive() or _view is None or Path(path) != _view:
        return {"live": False}
    out = []
    for c in changes or []:
        ch = {"id": str(c["id"])}
        if c.get("fx") is not None:
            if ch := _fx_change(p.project, ch["id"], int(c["fx"]), c.get("params") or {}):
                out.append(ch)
            continue
        if c.get("to"):
            ch["to"] = str(c["to"])
        for k, lo, hi in (("db", -120.0, 24.0), ("pan", -1.0, 1.0)):
            if c.get(k) is not None:
                ch[k] = min(hi, max(lo, float(c[k])))
        out.append(ch)
    res = p.engine.call("mix", timeout=5, set=out)
    return {"live": True, **({"problems": res["problems"]} if res.get("problems") else {})}


def _fx_change(proj, track: str, place: int, params: dict) -> dict | None:
    """A built-in effect's knob on the move, as the engine takes it; None for what only a saved edit can change (a
    plugin's settings, an effect that is bypassed or not loaded yet)."""
    try:
        ref, dev = _ref(proj, track, place), _chain(proj, track)[1][place]
    except (KeyError, RuntimeError):
        return None
    if dev.type != "builtin" or (live._fx_spec(dev, proj) or {}).get("type") != "faust":
        return None
    known, ranges, out = synths.FX[dev.name][1], synths.FX_RANGES.get(dev.name, {}), {}
    for k, v in params.items():
        if k in known and isinstance(v, (int, float)) and k not in dev.automation:
            lo, hi = ranges[k][:2] if k in ranges else (v, v)
            out[k] = min(hi, max(lo, float(v)))
    if "time" in out and dev.name == "delay":
        out["delay_sec"] = out["time"] * 60.0 / proj.tempo
    return {"id": track, "ref": ref, "params": out} if out else None


DIM_DB = -20.0


def _send_monitor(p: live.Player) -> None:
    db = float(_monitor["db"]) + (DIM_DB if _monitor["dim"] else 0.0)
    try:
        p.engine.call("mix", timeout=5, set=[{"id": "monitor", "db": db, "mono": bool(_monitor["mono"])}])
    except live.EngineError:
        pass  # it is going away: the next engine is told when it starts


def monitor(dim: bool | None = None, mono: bool | None = None, db: float | None = None) -> dict:
    """The control room: dim (20 dB down), mono and the listening level. They change what the speakers get, never
    the mix, a render or the meters, and are kept by this process, not in the project."""
    if dim is not None:
        _monitor["dim"] = bool(dim)
    if mono is not None:
        _monitor["mono"] = bool(mono)
    if db is not None:
        _monitor["db"] = min(0.0, max(-60.0, float(db)))
    p = _player
    if p is not None and p.engine.alive():
        _send_monitor(p)
    return dict(_monitor)


def audible(path: Path) -> dict:
    """Mute or solo was just changed and saved: switch each strip on or off now, without waiting for the reload
    (which follows and sets the same flags). Only for the project the engine plays; never starts it."""
    p = _player
    if p is None or not p.engine.alive() or _view is None or Path(path) != _view:
        return {"live": False}
    proj = Project.load(Path(path))
    playing = engine_mod.soloed_sources(proj)
    changes = [{"id": t.id, "on": (not t.mute) and (t.kind == "bus" or t.id in playing)} for t in proj.tracks]
    res = p.engine.call("mix", timeout=5, set=changes)
    return {"live": True, **({"problems": res["problems"]} if res.get("problems") else {})}


def _chain(proj, track: str):
    """(owner id in the engine, the insert chain) of a track id or name, or "master"."""
    if str(track).lower() == "master":
        return "master", proj.master.get("fx", [])
    t = next((t for t in proj.tracks if t.id == track or t.name.lower() == str(track).lower()), None)
    if t is None:
        raise KeyError(f"No track {track!r}")
    return t.id, t.fx


def _ref(proj, track: str, slot: str | int = "inst") -> str:
    """The engine's name for a device: "<track id>/inst", "<track id>/fx/<n>" or "master/fx/<n>" (n counts the
    effects the engine loads, so a bypassed one before it does not count)."""
    tid, chain = _chain(proj, track)
    if str(slot) == "inst":
        return f"{tid}/inst"
    i = int(slot)
    if not 0 <= i < len(chain):
        raise KeyError(f"No effect {i} on {track}")
    if chain[i].bypass:
        raise RuntimeError("A bypassed effect is not loaded in the engine: enable it first")
    places = live.loaded_places(proj, chain)
    if i not in places:
        raise RuntimeError(f"Effect {i} on {track} could not be loaded in the engine")
    return f"{tid}/fx/{places.index(i)}"


def _place(proj, ref: str) -> tuple[str, str | int] | None:
    """The (track id or "master", "inst" or chain place) of an engine ref; None if the project has no such device."""
    owner, _, rest = ref.partition("/")
    try:
        _tid, chain = _chain(proj, owner)
    except KeyError:
        return None
    if rest == "inst":
        return owner, "inst"
    kind, _, n = rest.partition("/")
    if kind != "fx" or not n.isdigit():
        return None
    places = live.loaded_places(proj, chain)
    return (owner, places[int(n)]) if int(n) < len(places) else None


def window(path: Path, track: str, slot: str | int = "inst") -> dict:
    """Open a hosted plugin's own window. track: a track id or name, or "master"; slot: "inst" or the effect's
    place in the track's list (0 = first). Built-in devices have no window. What is set in the window is saved
    into the project once the knobs rest (_keep_window_edits)."""
    p = _ensure(path)
    ref = _ref(p.project, track, slot)
    with _lock:
        p.engine.call("editor", ref=ref)
    return {"opened": ref}


def params(path: Path, track: str, slot: str | int = "inst", query: str | None = None) -> dict | None:
    """A plugin's settings as the live engine plays them right now (window edits included): {params: [{index,
    name, value, text, steps?, label?}], total}. None when the engine does not play this project."""
    p = _player
    if p is None or not p.engine.alive() or _view is None or Path(path) != _view or p.project is None:
        return None
    with _lock:
        try:
            p.sync()  # an edit just saved: read the settings once the engine has it
            return p.engine.call("params", timeout=20, ref=_ref(p.project, track, slot), query=query or "")
        except (live.EngineError, RuntimeError):  # bypassed, or not loaded (yet)
            return None  # the caller asks a worker instead


def param_text(path: Path, track: str, slot: str | int, name: str, value: float | None = None,
               text: str | None = None) -> dict | None:
    """What a plugin setting would show at a 0..1 `value` ({text}), or the 0..1 value that shows `text`
    ({value, text, note}), asked of the live instance without moving it. None when the engine does not play it."""
    p = _player
    if p is None or not p.engine.alive() or _view is None or Path(path) != _view or p.project is None:
        return None
    ref = _ref(p.project, track, slot)
    args = {"text": str(text)} if text is not None else {"value": max(0.0, min(1.0, float(value or 0.0)))}
    with _lock:
        return p.engine.call("param_text", timeout=20, ref=ref, name=str(name), **args)


def edits() -> dict:
    """{"<track id or master>:<inst or chain place>": changes} for each plugin whose window is open (or has
    edits not saved yet), for the page to read the settings again when the number moves."""
    p = _player
    if p is None or p.project is None:
        return {}
    return _by_place(p, {ref: gen for ref, (gen, _saved, _open) in (p.engine.tick.get("edits") or {}).items()})


def reductions() -> dict:
    """{"<track id or master>:<chain place>": dB of gain reduction} for each built-in compressor, gate and limiter."""
    p = _player
    return _by_place(p, p.engine.tick.get("gr") or {}) if p is not None and p.project is not None else {}


def _by_place(p: live.Player, values: dict) -> dict:
    """{engine ref: value} as {"<track id or master>:<inst or chain place>": value}."""
    out = {}
    for ref, v in values.items():
        key = (id(p.project), ref)  # asked on every frame the page gets: worked out once per project load
        if key not in _places:
            if len(_places) > 512:
                _places.clear()
            try:
                _places[key] = _place(p.project, ref)
            except Exception:  # noqa: BLE001 - a project mid-change: next tick
                continue
        if where := _places[key]:
            out[f"{where[0]}:{where[1]}"] = v
    return out


_places: dict[tuple[int, str], tuple | None] = {}


_seen_edits: dict[str, tuple[int, float]] = {}  # ref -> (window edit count, when it last moved)


def _keep_window_edits(p: live.Player) -> None:
    """Save what was set in plugin windows into the project the engine plays, once the knobs have rested for
    WINDOW_QUIET_S: the plugin's state goes to a file of its own under the session folder (Device.state) and the
    engine keeps the same instance playing as that device (its `adopt`), so nothing reloads and the window stays
    open. Called by _watch with the lock held."""
    now = time.monotonic()
    pending = p.engine.tick.get("edits") or {}
    for ref in list(_seen_edits):
        if ref not in pending:
            _seen_edits.pop(ref)
    for ref, (gen, saved, _open) in pending.items():
        was = _seen_edits.get(ref)
        if was is None or was[0] != gen:
            _seen_edits[ref] = (gen, now)
            continue
        if gen == saved or now - was[1] < WINDOW_QUIET_S:
            continue
        proj = Project.load(_view)
        where = _place(proj, ref)
        if where is None:
            continue
        rel = f"states/{uuid.uuid4().hex[:12]}.state"
        file = engine_mod.device_state_path(proj, rel)
        try:
            # the file and the project first: should adopt fail, the next load plays the same settings from it
            p.engine.call("save_state", ref=ref, file=file)
            api.device_state(where[0], where[1], rel, project=str(_view))
            p.engine.call("adopt", ref=ref, file=file, state=file, params={})
        except Exception as e:  # noqa: BLE001 - said in the status; the window's settings still play
            _status["warnings"] = [f"could not keep what was set in {ref}'s window: {e}"] + _status.get("warnings", [])
            _seen_edits[ref] = (gen, now + 30)  # try again later, not every look


# ---- tracking ------------------------------------------------------------------------------------------------

def _open_inputs(p: live.Player) -> None:
    """Have the engine open the interface's inputs (it starts with outputs only) and the MIDI keyboards."""
    global _inputs
    if not NO_DEVICE and not p.engine.ready.get("ins"):
        p.engine.ready.update(p.engine.call("device", timeout=60, inputs=True, input=_pref("live_input") or ""))
    got = p.engine.call("inputs")
    # midi: the keyboards in the engine's order; a track that listens to one names it by its place here + 1
    _inputs = {"audio": list(got.get("audio") or []), "midi": list(got.get("midi") or []),
               "problem": got.get("input_problem") or None}


def _tracking() -> dict:
    """What is armed, as the engine's spec wants it: a keyboard by the engine's number for it (0 = any)."""
    names = _inputs.get("midi") or []
    return {tid: {"arm": v.get("arm"), "monitor": v.get("monitor"),
                  "key": names.index(v["keyboard"]) + 1 if v.get("keyboard") in names else 0}
            for tid, v in _armed.items()}


def devices(path: Path) -> dict:
    """The audio devices this computer has: {"devices": [{"type", "name"}], "inputs": [{"type", "name"}],
    "current": {...}, "chosen": {"device", "input"}} (chosen: what is kept for next time; None = pick for me)."""
    p = _ensure(path)
    with _lock:
        got = p.engine.call("devices", timeout=60)
    return {"devices": got.get("devices") or [], "inputs": got.get("inputs") or [], "current": got.get("current") or {},
            "chosen": {"device": _pref("live_device"), "input": _pref("live_input")}}


def device(path: Path, name: str | None = None, input: str | None = None) -> dict:  # noqa: A002
    """Play through another audio device and/or record from another input device, and keep the choice for next
    time. name: "type: name" as devices() lists it ("" = pick for me); input: an input device's name ("" = the
    device's own, or the system's). None leaves that one as it is."""
    p = _ensure(path)
    with _lock:
        if _rec is not None:
            raise RuntimeError("Recording: stop it before changing the audio device")
        if NO_DEVICE:
            raise RuntimeError("The engine is running without an audio device")
        if name is not None:
            _pref("live_device", str(name).strip())
        if input is not None:
            _pref("live_input", str(input).strip())
        p.stop()
        args = {"inputs": bool(_inputs) or bool(p.engine.ready.get("ins")), "input": _pref("live_input") or ""}
        if name is not None:
            args.update(name=str(name).strip(), pick=not str(name).strip())
        try:
            p.engine.ready.update(p.engine.call("device", timeout=60, **args), device_problem=None)
        except live.EngineError as e:
            p.engine.ready["device_problem"] = str(e)
            raise
        if _inputs:
            _open_inputs(p)
    return state()


def inputs(path: Path) -> dict:
    """What can be recorded: the interface's input channels by name and the MIDI keyboards plugged in."""
    p = _ensure(path)
    with _lock:
        _open_inputs(p)
    return state()


def arm(path: Path, track: str, arm: bool | None = None, monitor: bool | None = None,
        keyboard: str | None = None) -> dict:
    """Arm a track for recording and/or hear its input through its strip. An audio track records its `input`
    (track_update); an armed MIDI track is played by the MIDI keyboard: every one plugged in, or the one named by
    `keyboard` (a name from the state's inputs.midi; "" = any again). The first arm opens the inputs."""
    p = _ensure(path)
    with _lock:
        t = p.project.track(track)
        if t.kind == "bus":
            raise ValueError("A bus has nothing to record")
        if t.kind == "audio" and not t.input and (arm or monitor):
            raise ValueError(f"'{t.name}' has no input yet: choose which interface input it records")
        if _rec is not None and arm is not None:
            raise RuntimeError("Recording: stop it before arming or disarming a track")
        cur = dict(_armed.get(t.id, {"arm": False, "monitor": False}))
        if arm is not None:
            cur["arm"] = bool(arm)
        if monitor is not None:
            cur["monitor"] = bool(monitor)
        if keyboard is not None and t.kind == "midi":
            cur.pop("keyboard", None)
            if keyboard:
                cur["keyboard"] = str(keyboard)
        if monitor and t.kind == "audio" and p.engine.ready.get("converted"):
            raise RuntimeError("The audio device is not running at the project's sample rate, so the engine cannot "
                               "play its input back in time: use the interface's own direct monitoring")
        if cur["arm"] or cur["monitor"]:
            _armed[t.id] = cur
            if not _inputs:
                _open_inputs(p)
        else:
            _armed.pop(t.id, None)
        p.track(_tracking())
    return state()


def guide(path: Path, db: float | None) -> dict:
    """The picture's own sound under the music at `db` (None: off), played by the engine past the master: the
    browser cannot play it while the engine holds the audio driver. Does not start the engine; the level is kept
    for when it starts."""
    global _guide
    with _lock:
        _guide = None if db is None else round(max(-60.0, min(12.0, float(db))), 1)
        if _player is not None and _player.engine.alive():
            try:
                res = _player.set_guide(_guide)
                if res is not None:
                    _status.update(warnings=list(res.get("warnings", [])), error=None)
            except live.EngineError as e:
                _status["error"] = str(e)
    return state()


def click(on: bool) -> dict:
    """The metronome: live playback only, never in a file."""
    global _click
    with _lock:
        _click = bool(on)
        if _player is not None and _player.engine.alive():
            _player.engine.call("click", on=_click)
    return state()


def keys(msgs: list) -> dict:
    """Play the armed MIDI track as a keyboard would: [[status, data1, data2], ...] (the Desk's on-screen keys)."""
    with _lock:
        if _player is not None and _player.engine.alive():
            _player.engine.call("midi", msgs=[[int(x) & 0xFF for x in m[:3]] for m in msgs][:64])
    return {}


def record(path: Path, beat: float = 0.0, count_in: float = 1.0, loop: bool | None = None,
           until: float | None = None, quantise: float = 0.0) -> dict:
    """Record every armed track from a beat (the punch in), after `count_in` bars of click (0 = none); from
    anywhere but the song's start those bars play the music too, so they are the pre-roll. The transport plays;
    with the loop on, each time round is another pass. Stop with record_stop() (or stop()).
    until: a punch out, in beats: one pass from `beat` to there, then the transport stops by itself a moment later
    and the state's `done` says what was recorded. With the loop on and its region over the punch, each time round
    is a pass instead, kept only between the punch points, until record_stop(). While recording, what an armed audio
    track already holds is silent between the punch points. quantise: move each recorded note's start to the
    nearest multiple of this many beats (0 = as played)."""
    global _rec
    p = _ensure(path)
    with _lock:
        if _rec is not None:
            raise RuntimeError("Already recording")
        p.sync()
        proj = p.project
        armed = [proj.track(tid) for tid, v in _armed.items() if v.get("arm") and any(t.id == tid for t in proj.tracks)]
        if not armed:
            raise RuntimeError("No track is armed: arm the track to record on first")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        files, audio = {}, {}
        for t in armed:
            if t.kind != "audio":
                continue
            rel = f"audio/rec/{stamp}-{t.id}.wav"
            files[t.id] = rel
            audio[t.id] = {"file": str(proj.root / rel), "ch": [int(c) - 1 for c in (t.input or [1])[:2]]}
        beat = max(0.0, float(beat))
        tm, sr = proj.tempo_map(), proj.sample_rate
        punch = p.sample(beat)
        lead = int(round(max(0.0, float(count_in)) * proj.beats_per_bar * 60.0 / tm.bpm_at(beat) * sr))
        args = {"audio": audio, "from": punch - lead, "punch": [punch]}
        if lead:
            args["count_until"] = punch
        if until is not None:
            until = float(until)
            if until <= beat:
                raise ValueError("The punch out must come after the punch in")
            args["punch"].append(p.sample(until))
            # with the loop on over the punch, each time round is a pass kept between the punch points, until
            # stopped; otherwise one pass and the transport stops by itself after the punch out
            lp = proj.loop
            looping = bool(loop) if loop is not None else bool(p.engine.tick.get("looping"))
            if not (looping and lp and lp["start"] < until and lp["end"] > beat):
                loop = False
                args["stop_at"] = p.sample(until) + int(POST_ROLL_S * sr)
        if loop is not None:
            args["loop"] = bool(loop)
        p.engine.call("record", **args)
        keys = _tracking()
        _rec = {"path": Path(path), "punch": beat, "until": until, "quantise": max(0.0, float(quantise or 0)),
                "files": files, "stamp": stamp, "keys": {t.id: keys[t.id]["key"] for t in armed if t.kind == "midi"}}
        _done.pop("recorded", None)
        _done.pop("record_error", None)
        p.engine.tick = {**p.engine.tick, "playing": True}
    return state()


def record_stop() -> dict:
    """Stop recording and put what was recorded on the armed tracks: one clip per pass, the last full one heard.
    The state carries `recorded` ({"clips", "heard"}) or `record_error`."""
    global _rec
    with _lock:
        rec, _rec = _rec, None
        if rec is None or _player is None or not _player.engine.alive():
            return state()
        res = _player.engine.call("record_stop", timeout=60)
        _player.engine.tick = {**_player.engine.tick, "playing": False}
        out = state()
        try:
            out["recorded"] = tracking.commit(rec["path"], res, rec["files"], rec["keys"], rec["punch"],
                                              rec["until"], rec["quantise"], rec.get("stamp"))
            if out["recorded"].get("dropped"):
                _status["warnings"] = [*_status["warnings"], "the disk fell behind while recording: "
                                       f"{out['recorded']['dropped']} blocks are missing from the files"]
        except tracking.NothingRecorded as e:
            out["record_error"] = str(e)
            for rel in rec["files"].values():  # nothing kept: the files go too
                try:
                    (_player.project.root / rel).unlink()
                except OSError:
                    pass
        try:
            _player.sync()
        except (OSError, ValueError, KeyError, live.EngineError):
            pass  # the watcher tries again
    return out


def off(keep: bool = False) -> dict:
    """Give the audio interface back. keep: leave the engine running with every plugin loaded (only the device
    closes), so LIVE comes back in a moment; otherwise the engine shuts down."""
    global _player, _view, _rec, _inputs, _open
    if _rec is not None:
        try:
            record_stop()
        except Exception:  # noqa: BLE001 - the engine is going away either way
            _rec = None
    with _lock:
        if keep and _player is not None and _player.engine.alive():
            _close_device(_player)
            _armed.clear()
            _inputs = {}
            try:
                _player.track({})
            except (OSError, ValueError, KeyError, live.EngineError):
                pass  # the watcher reloads it later
        else:
            if _player is not None:
                _player.close()
            _player, _view, _open = None, None, False
            _armed.clear()
            _inputs = {}
        _status.update(loading=False, error=None, warnings=[])
    return state()
