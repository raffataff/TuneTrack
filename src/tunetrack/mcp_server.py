"""TuneTrack MCP server: exposes the composition/mixing/rendering API as tools for AI agents."""
from __future__ import annotations

import functools
import inspect
import json
import os
import threading
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import api, roles, studio, takes
from . import knowledge as _knowledge

INSTRUCTIONS = """TuneTrack is a multitrack music workstation for game soundtracks, driven by tools.

Workflow:
1. status() - see instruments: VST3 plugins, saved patches (plugin + sound), built-in synths, drum kits, SFZ libraries.
2. project_new(name, tempo, key, time_sig, brief={genre, mood, use, references, length, size}) - plan form first (sections,
   bars, loop region, where the hook lands) and record it with markers(). Then put the harmony on the chord track:
   harmony("i VI III VII", section="A") per section (roman numerals in the key, or symbols "Am7 F/A G").
3. track_add(name, instrument=..., role=...) per part. instrument: "patch:<id>" (real VST3 sound - preferred for
   acoustic/orchestral), "sfz:<path>", "synth:<preset>" (built-in Faust synths; great for electronic/chiptune),
   "kit:<name>" (53 built-in drum kits by genre, any piece swappable: drum_kits()), "drum:<sound>" (one drum over the keys: 808 bass),
   "vst3:<plugin>" (only if it makes sound without a patch, e.g. MODO DRUM). Drum kits come split: notes on
   the kit track, mixing on "<kit> Kick/Snare/Hat/Toms/Cymbals/Perc" (plus Clap for kit:, OH and Room for MODO). Add buses (kind="bus") for shared
   reverb and route with sends.
4. Write music: write() with TTN notation for melodies/counterlines, chords() for voice-led harmony, pattern()
   for arps/basslines/ostinatos, drums() for grooves, cc() for dynamics swells (CC1/CC11 on orchestral patches).
   chords()/pattern() without a progression follow the chord track (section="A" or at/end); to reharmonise, edit
   the chord track and re-run them for that range. Positions are beats or "bar:beat" ("9:1"). Reuse material with
   arrange(op="copy") and vary it with notes_edit.
5. Review: score() (bar by bar: the chord on each beat and every part in TTN, lined up, plus harmony warnings:
   clashes, parallel 5ths/8ves, crossings, parts off the chord track, unresolved tendency tones, wide leaps), notes_read() (TTN per clip), analyze()
   (key/range/overlap/mud/harmony checks + piano_roll_png - view it).
6. render() - returns loudness, band balance, per-track levels and warnings (silent tracks, mud, clipping, loop
   seam). Fix what it flags, re-render (unchanged tracks are cached). Game loops: project_set(loop="1:1-17:1")
   and render(loop="auto") folds reverb tails into the loop start for a seamless loop + .loop.json sidecar.
   Deliver into the game's audio folder with render(out="<game>/Audio/Music/menu_theme.ogg").
7. listen() - your ears: measures the rendered audio per section (level, brightness, who leads), which parts are
   buried or fight for one band, and probe-renders each instrument to catch silent/out-of-range pitches, transposed
   patches, slow attacks and drum notes that don't sound like their names. Fix what it flags and listen again.
   scope(target="mix" | track | file) - mixing meters: PSR (squash), stereo/mono safety per band, spectrum tilt and
   bumps, exact resonance frequencies. Run it on a track before EQing it.
   compare(before) - what changed against an earlier version, for "darker", "softer", "same tune".
   hear(question) (when a listening model is set up) answers what measuring cannot: brief fit, generic risk, A/B.

Music to picture: picture(file=<video>) reads a video (cuts, loud production sound), picture_frames(at="cuts")
shows every shot, hits(add=[...]) marks the moments the music must catch, tempo_fit() finds the tempo that puts them
on beats (do it before writing notes), render(out="cue.mp4") exports the video with the music on it.

Reference tracks: reference(file=<recording>, use=["mix", "form", "groove", "key"]) when the user names one.

TTN notation: D4:q!mf F4 A4:h | (D3 A3 F4):w | r:h C5:e. B4:s ...  durations w h q e s t (dotted '.', triplet '3',
beats '1.5'), sticky; velocity !p..!ff or !0-127; ' staccato, > accent, ~ tie, | bar check, @beat reposition.
C4 = middle C (MIDI 60).

Quality bar: real phrases with contour and rhythmic identity, functional bass, voice-led harmony, contrast
between sections, dynamics (velocity + CC), instruments in their ranges, headroom. No generic filler loops.
knowledge() is a library of theory/craft notes (cadences, modulation, voice leading, form, textures): read one
section when a decision needs it, not up front. lessons(seat="all") holds what earlier sessions taught the crew.
Never call patch_capture unless the user is at the computer - it opens a plugin window for them.

The studio: a project can be worked on by a crew - seats such as producer, composer, arranger, rhythm, sound,
mix and review, each filled by an agent or by the user. studio_status() shows the board: who sits where, open
tasks, takes waiting, and what needs the user. Without a seat you act for the user and edit the session directly;
seat_join("composer") makes you that seat. Seats work in takes: take_new() cuts a private copy of the project
that all your tools then edit, take_diff() shows what you changed, take_submit(summary) hands it in, and the
Producer or the user accepts it into the session (take_accept). Tasks carry the work (task_add / task_update),
message_send is talkback between seats, and ask_human() puts a real choice or blocker on the user's Needs You
list while you carry on with whatever doesn't depend on it.
"""

LAUNCHED = """TuneTrack: a multitrack music workstation driven by tools. Your brief says how your seat works.
Positions are beats or "bar:beat" ("9:1"); C4 = middle C (MIDI 60).
Quality bar: real phrases with contour and rhythmic identity, functional bass, voice-led harmony, contrast between
sections, dynamics, instruments in their ranges, headroom. No generic filler loops.
"""

SEATED = """You are the {title} of this studio session ({room}).
{purpose}

How a seat works:
1. inbox() - your tasks and messages. studio_status() - the whole board. project_info() and score() - the music.
2. take_new(task="<task id>") - cut your take. Every tool you call then edits your take, not the session.
   task_update(task, state="working").
3. Do the task. Stay inside it: its tracks, its bars, your department ({owns}). If the fix belongs to another
   seat, tell that seat (message_send) or the Producer instead of doing it yourself.
4. Check your own work the way a listener would: score() and analyze() for notes, render() and listen() for sound.
5. take_diff() - make sure the take holds what you meant and nothing else. take_submit(summary) - say what you
   made, where (tracks, bars), and what the listener should check. Then inbox() again.
A real choice only the user can make, or a blocker you cannot get past: ask_human(...), then carry on with the
rest. Anything you could not do or verify goes in the summary - never hand in a take described as finished when
part of it is not.

"""


def _launched() -> bool:
    """True in a crew agent the floor manager started (it sets TUNETRACK_SEAT). Such an agent has the studio's
    tools and nothing else: it cannot open a file. An outside app that took a seat with seat_join() can."""
    return bool(os.environ.get("TUNETRACK_SEAT"))


def _instructions() -> str:
    seat = studio.me()
    if seat not in roles.ROLES:
        return INSTRUCTIONS
    r = roles.ROLES[seat]
    if _launched():
        # Its brief (crew/briefs.py, crew/craft.py) says how its seat and the studio work, the notation if it
        # writes notes and what to check; each tool says what it does. Said twice it is paid for on every step,
        # and the general workflow names tools a seat does not have (project_new, status for a seat without it).
        return LAUNCHED
    rest = INSTRUCTIONS
    return SEATED.format(title=r.title, room=r.room.lower(), purpose=r.purpose,
                         owns=", ".join(sorted(r.owns)) or "you change nothing: you listen and report") + rest


mcp = MCPServer("tunetrack", instructions=_instructions(), version="0.1.0")
TOOLS: list[str] = []


# "", "none" mean something to these (loop off, a sidechain disconnected, length auto): passed as written
_EMPTY_MEANS = {"loop", "sidechain", "length", "replace", "result", "detail", "reason", "summary", "note", "text"}


def _unquote(v):
    """'"Pads"' -> 'Pads': agents sometimes quote a string argument twice (75 of 114 tool errors in The Drive)."""
    if isinstance(v, str) and len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    if isinstance(v, list):
        return [_unquote(x) for x in v]
    return v


def _tidy_args(fn, args: tuple, kwargs: dict) -> tuple[tuple, dict]:
    """String arguments as meant: one pair of surrounding quotes stripped, and "none"/"null" (or "" where "" means
    nothing) passed for an optional argument read as no value."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return args, kwargs
    names = list(params)
    bound = {**{names[i]: a for i, a in enumerate(args) if i < len(names)}, **kwargs}
    out = {}
    for k, v in bound.items():
        v = _unquote(v)
        p = params.get(k)
        if (isinstance(v, str) and p is not None and p.default is None
                and k not in _EMPTY_MEANS and v.strip().lower() in ("none", "null", "")):
            v = None
        out[k] = v
    return (), out


# Looking tools that use a working file or folder with one fixed name. A client may run looking tools side by side
# (Claude Code does) and the SDK answers each call in a thread: every plugin_params call got the last one's answer.
_ONE_AT_A_TIME = {"picture_frames", "plugin_params", "audition", "analyze", "listen"}
_working_files = threading.Lock()


def tool(fn, looks: bool = False):
    """Register a tool whose failures reach the model with their real message (the SDK hides other exceptions).
    What is registered answers in compact JSON (_wire); the name in this module still returns the dict.
    looks: see look()."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            args, kwargs = _tidy_args(fn, args, kwargs)
            return fn(*args, **kwargs)
        except ToolError:
            raise
        except Exception as e:  # noqa: BLE001 - every failure is reported to the agent
            raise ToolError(f"{type(e).__name__}: {e}") from e

    @functools.wraps(fn)
    def wire(*args, **kwargs):
        with _working_files if fn.__name__ in _ONE_AT_A_TIME else nullcontext():
            return _wire(wrapper(*args, **kwargs))

    TOOLS.append(fn.__name__)
    mcp.tool(annotations=ToolAnnotations(read_only_hint=True) if looks else None)(wire)
    _trim_schema(fn.__name__)
    return wrapper


def look(fn):
    """Register a tool that only looks. Clients are told so (readOnlyHint) and may call it without asking the user, so
    it has to hold for every argument: no project, take, board, library or setting changes, nothing opens or plays,
    nothing costs money. Working files TuneTrack makes again by itself (render cache, piano-roll picture, audition
    phrases) don't count. Plain @tool for one that reads or changes depending on its arguments (harmony, markers,
    lessons, cue_catalog), and for inbox(), which marks messages as read."""
    return tool(fn, looks=True)


def _wire(result):
    """A tool's answer as the model receives it: JSON on one line. The SDK writes a dict indented, one value per
    line, and only a model reads it: on a real session that was two fifths of every answer (a listen() report of
    25,000 characters is 15,000 like this), and an answer is paid for again on every later step of the run."""
    if isinstance(result, (dict, list)):
        return json.dumps(result, separators=(",", ":"), ensure_ascii=False, default=str)
    return result


def _no_titles(o):
    """A JSON schema without its "title" labels ("Volume Db" beside volume_db): a quarter of every tool's schema,
    sent with each step an agent takes, and it says nothing the parameter's name does not. A parameter that is
    itself called title is a schema, not a label, and stays."""
    if isinstance(o, dict):
        return {k: _no_titles(v) for k, v in o.items() if not (k == "title" and isinstance(v, str))}
    return [_no_titles(v) for v in o] if isinstance(o, list) else o


def _trim_schema(name: str) -> None:
    """Shorten the schema a tool is listed with. Arguments are still checked against the function's own signature."""
    try:
        t = mcp._tool_manager.get_tool(name)
        t.parameters = _no_titles(t.parameters)
    except Exception:  # noqa: BLE001 - a different SDK layout: the tool is listed as the SDK wrote it
        pass


def _clean(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


# ---- project -------------------------------------------------------------------------------------------------

@look
def status() -> dict:
    """Library overview (VST3 instruments/effects, patches, built-in synths/effects, SFZ count) + current project.
    One call is enough for a session: it does not change while you work."""
    out = api.library_status()
    if _launched():
        return _status_lean(out)
    try:
        out["current_project"] = api.project_info(clips=False)
    except Exception as e:  # noqa: BLE001
        out["current_project"] = str(e)
    return out


def _status_lean(out: dict) -> dict:
    """The library for a launched agent: patches as "id [tags]" under their plugin (124 patches were 16,000
    characters as objects, 7,000 like this), and no project summary - project_info() is that."""
    by_plugin: dict[str, list[str]] = {}
    for p in out.pop("patches", []):
        tags = " ".join(dict.fromkeys(p.get("tags") or []))
        by_plugin.setdefault(p["plugin"], []).append(p["id"] + (f" [{tags}]" if tags else ""))
    out.pop("library", None)
    return {**out, "patches": by_plugin,
            "patches_note": "Use as patch:<id>. patches_list(query) has names and descriptions."}


@tool
def project_new(name: str, tempo: float = 120, key: str = "C major", time_sig: str = "4/4",
                brief: dict | None = None, folder: str | None = None, overwrite: bool = False,
                eq_engine: str | None = None) -> dict:
    """Create a project and make it current. brief: free-form intent, e.g. {"genre": "orchestral fantasy",
    "mood": "hopeful, nostalgic", "use": "main menu", "form": "loop", "game": "...", "length": "2:30",
    "size": "full"} (form: "loop" or a full track that plays once with an ending; length: seconds, m:ss or
    "about 4 minutes"; size: small, medium, full or symphonic, how big the cast is - starting points the form and
    track list are planned from, never caps; style, style2: the main and second genre style sheet, else the genre's
    words pick them). Any genre is fine. folder defaults to one in the user's songs folder.
    eq_engine: what builtin:eq inserts run on - "builtin", "ssl" (SSL Native Channel Strip 2) or "nova" (TDR Nova);
    default from the library config (builtin unless set)."""
    return api.project_new(name, folder, tempo, key, time_sig, brief, overwrite, eq_engine)


@tool
def project_open(path: str) -> dict:
    """Open a project folder (or the name of one in the user's songs folder) and make it current."""
    return api.project_open(path)


@look
def project_list() -> dict:
    """Current, recent and known projects."""
    return api.project_list()


@look
def project_info(project: str | None = None, clips: bool = True) -> dict:
    """Project summary: tempo, key, loop, markers, master, tracks (instrument, mix, fx, clips)."""
    return api.project_info(project, clips)


@tool
def project_set(name: str | None = None, tempo: float | None = None, key: str | None = None,
                time_sig: str | None = None, brief: dict | None = None, loop: str | None = None,
                length: str | None = None, tail: float | None = None, target_lufs: float | None = None,
                ceiling_db: float | None = None, master_volume_db: float | None = None,
                tempo_changes: list | None = None, eq_engine: str | None = None, project: str | None = None) -> dict:
    """Change project settings. loop: "1:1-17:1" (bar:beat range) or "off". length: end position "33:1",
    a length "32 bars", or "auto". tail: the most seconds a one-shot render may run past the end while releases and
    reverb die away (default 30); it stops 1 s after everything is 80 dB under the peak and fades (to hold silence after the end, extend length instead).
    Recordings to borrow from: reference().
    target_lufs: loudness the render is normalised to (default -16; -14..-18 typical for game music). ceiling_db: true-peak-ish limiter ceiling. tempo_changes: [["17:1", 90], ...].
    eq_engine: what every builtin:eq insert runs on, same settings - "builtin", "ssl" (SSL Native Channel Strip 2:
    console colour) or "nova" (TDR Nova: clean, wide ranges). Inserts added as "eq:ssl"/"eq:nova" keep theirs."""
    return api.project_set(project, name, tempo, key, time_sig, brief, loop, length, tail, target_lufs, ceiling_db,
                           master_volume_db, tempo_changes, eq_engine)


@tool
def markers(add: list[dict] | None = None, remove: list[str] | None = None, clear: bool = False,
            project: str | None = None) -> dict:
    """Section markers. add: [{"at": "1:1", "name": "Intro"}, {"at": "9:1", "name": "A"}]."""
    return api.markers(project, add, remove, clear)


@tool
def picture(file: str | None = None, start: float | None = None, clear: bool = False, note: str | None = None,
            threshold: float = 0.3, drop_frame: bool | None = None, remove_still: str | None = None,
            project: str | None = None) -> dict:
    """The video the music is written to. No arguments: what is there - duration, frame rate, cuts as
    [picture seconds, bar:beat], sound.loud ([from, to, dB]: dialogue or effects the music must leave room for),
    sound.peaks ([seconds, dB]: sudden loud moments, likely hit points), screenshots, hits.
    file: a video becomes the picture (copied into the session); an image is kept as a screenshot with `note`.
    start: song time in seconds at which the video's first frame plays (negative: the music enters later).
    threshold: how big a change counts as a cut (lower finds more). drop_frame: timecode counted drop-frame
    (29.97/59.94). remove_still: a screenshot's number or file. Look at it with picture_frames()."""
    return api.picture(file, start, clear, note, threshold, drop_frame, remove_still, project)


@tool
def reference(file: str | None = None, use: Any = None, note: str | None = None, remove: str | None = None,
              project: str | None = None) -> dict:
    """Recordings the user wants the piece to take something from (any genre, several at once). file: a path to add
    one (copied into the session), or the number or name of one that is here, to change it. use: what to borrow, any
    of "mix" (every listen() compares with it), "form" (sections: start, length, level under the loudest, attacks a
    second, brightness), "groove" (tempo; `also` = other readings of the same pulse), "key" (likeliest first; a key
    and its relative are hard to tell apart), "chords" (by section, one a bar; ? = doubtful). note: what the user likes in it. remove: number or name. No arguments:
    all of them, measured. These are estimates: check `sure`. No melody, bass or instruments are read."""
    out = api.reference(file, use, note, remove, project)
    for r in out["references"]:  # what is borrowed; the rest is for the Brief tab
        for k in {*api.refs.USES, "curve"} - set(r["use"]):
            r.pop(k, None)
    return out


@look
def picture_frames(at: Any = None, start: Any = None, end: Any = None, count: int = 12,
                   project: str | None = None) -> Any:
    """Look at the picture: frames on one image, each labelled with its number, timecode and bar:beat.
    at="cuts": the first frame of every shot (the quickest way to read a scene). at="hits": the frame at each hit
    point. at="stills": the screenshots. at=[12.4, "1:02.5"]: those moments. Without at: `count` frames spread
    evenly between start and end (picture seconds). At most 24 frames a call."""
    from mcp.server.mcpserver.utilities.types import Image
    rep = api.picture_frames(at, start, end, count, project)
    sheet = Path(rep["file"]).read_bytes()  # now: the next call writes its frames to the same file
    if _launched():
        rep.pop("file")  # a launched agent cannot open a path
    return (_wire(rep), Image(data=sheet, format="jpeg"))


@tool
def hits(add: list[dict] | None = None, remove: list[str] | None = None, clear: bool = False,
         project: str | None = None) -> dict:
    """Hit points: moments of the picture the music should mark (a cut, an impact, a reveal). They belong to the
    picture, so they keep their time when the tempo changes. add: [{"t": 12.4, "name": "door slams"}]; t is
    picture time in seconds, "m:ss.s" or timecode "HH:MM:SS:FF". "soft": true for one that only needs to be near a
    beat. remove: names or times. Returns each hit with at (bar:beat), off_ms (distance from the nearest beat;
    + = the hit is late) and on ("bar" or "beat" when it lands within half a frame)."""
    return api.hits(add, remove, clear, project)


@tool
def tempo_fit(mode: str = "steady", low: float | None = None, high: float | None = None, tempo: float | None = None,
              bend: float = 8.0, on: str = "beat", grid: float = 1.0, apply: bool = False,
              free_start: bool = False, project: str | None = None) -> dict:
    """Choose the tempo so the hit points land on beats.
    mode="steady": the five constant tempos between low and high bpm that catch the hits best, each with rms_ms and
    the miss per hit in ms (grid: 1 = beats, 0.5 = eighths). Under about 40 ms a hit reads as on the beat.
    free_start=True: the picture may also move by under a beat against the music (where the music enters); each
    candidate gives the start it needs, and apply writes it.
    mode="map": a tempo map around `tempo` that puts every hard hit exactly on a beat (on="bar": on a bar line) by
    nudging the tempo between hits by at most `bend` percent; hits it cannot reach are listed in missed.
    Nothing is written without apply=True (steady: writes `tempo`, or the best candidate). Notes already written
    keep their bars, so fit the tempo before the parts are written."""
    return api.tempo_fit(mode, low, high, tempo, bend, on, grid, apply, free_start, project)


@tool
def harmony(progression: str | None = None, at: Any = None, end: Any = None, section: str | None = None,
            chord_length: Any = None, key: str | None = None, clear: bool = False, project: str | None = None) -> dict:
    """The chord track: one harmonic timeline for the song. chords() and pattern() follow it when called without a
    progression, and score() checks every part against it. Set it before writing parts.
    Set: progression = roman numerals in the key ("i VI III VII", "ii7 V7 Imaj7", "V/V") or symbols ("Am7 F/A G"),
    one chord per bar (chord_length) or ":beats" per chord ("i:2 iv:2 V7:4"); "%" repeats the previous chord,
    "N.C." leaves a gap. It replaces the range starting at `at` (or the marker `section`); with `end` or `section` it
    repeats to fill that range. key: a different key for this range (a modulation); roman numerals otherwise follow
    the project key. clear=True removes the range (or everything). No progression and no clear: read it."""
    return api.harmony(progression, at, end, section, chord_length, key, clear, project)


@tool
def undo(project: str | None = None) -> dict:
    """Undo the last edit."""
    return api.undo(project)


@tool
def redo(project: str | None = None) -> dict:
    """Redo the last undone edit."""
    return api.redo(project)


# ---- tracks & mixing -----------------------------------------------------------------------------------------

@tool
def track_add(name: str, instrument: Any = None, kind: str = "midi", volume_db: float = 0.0, pan: float = 0.0,
              role: str | None = None, layer: str | None = None, output: str = "master", fx: list | None = None,
              split: bool = True, project: str | None = None) -> dict:
    """Add a track. kind: midi | audio | bus. instrument (midi): "patch:<id>", "synth:<preset>", "kit:<drum kit>", "sfz:<path>",
    "vst3:<plugin>" or {"type","name","patch","params"}. role: instrument family used for range checks
    (violin, cello, horn, bass, pad, drums ...). layer: adaptive-music layer name for render(layers=True).
    fx: ["builtin:eq", "eq:ssl", "vst3:TDR Nova", "patch:<fx patch id>"]. output: "master" or a bus track.
    pan: -1 (left) .. 1 (right). Leave it at 0 for BBC Symphony Orchestra: its instruments are already seated.
    A drum kit (kit: or MODO DRUM) is split unless split=False: output tracks "<name> Kick", Snare, Hat, Toms,
    Cymbals, Perc, plus Clap (kit:) or OH, Room (MODO), each with its own fader, inserts and sends, into a bus "<name> Bus". Write the notes
    on the kit track; mix on the output tracks."""
    return api.track_add(name, instrument, kind, project, volume_db, pan, role, layer, output, None, fx, split)


@tool
def track_update(track: str, name: str | None = None, instrument: Any = None, instrument_params: dict | None = None,
                 volume_db: float | None = None, pan: float | None = None, mute: bool | None = None,
                 solo: bool | None = None, output: str | None = None, sends: list[dict] | None = None,
                 role: str | None = None, layer: str | None = None, input: Any = None, split: bool | None = None,
                 project: str | None = None) -> dict:
    """Change a track. sends: [{"to": "Reverb", "db": -10}] (replaces sends; "pre": true sends from before the
    fader). instrument_params merge into the
    instrument (built-in synth params like {"cutoff": 900, "release": 1.2}, or VST3 params by name). Effects are
    not set here: fx_add, then fx_update. input (audio tracks): the interface input it records, from 1
    ([1, 2] = a stereo pair, 0 = none). pan: -1 (left) .. 1 (right). On a track with volume_db or pan automation, a
    new value moves the whole curve by the change. split (drum kit tracks): True puts each piece on an output
    track of its own, False removes them (the whole kit on the kit track again)."""
    return api.track_update(track, project, name, instrument, volume_db, pan, mute, solo, output, sends, role,
                            layer, None, instrument_params, input, split)


@tool
def track_remove(track: str, project: str | None = None) -> dict:
    """Delete a track."""
    return api.track_remove(track, project)


@tool
def track_duplicate(track: str, new_name: str | None = None, with_clips: bool = True, project: str | None = None) -> dict:
    """Duplicate a track (e.g. to layer/double a part with another instrument)."""
    return api.track_duplicate(track, new_name, with_clips, project)


@tool
def fx_add(track: str, device: Any, index: int | None = None, sidechain: str | None = None,
           project: str | None = None) -> dict:
    """Insert an effect on a track, bus, or "master". device: "builtin:<eq|compressor|reverb|delay|chorus|
    saturator|width|filter|bitcrush|gain|input|gate|limiter>", "vst3:<plugin>", "patch:<id>" or
    {"type","name","params"}. Beat-locked and physical ones (synths_list has their settings): sweep riser penrose |
    orbit strange euclid glitch spiral | throat origami shock prism matter imprint | tarab fractal amber. builtin:input is the channel's input stage (trim, phase, hpf, lpf): place it at index 0.
    EQ: builtin:eq runs on the project's eq_engine; "eq:ssl", "eq:nova" or "eq:builtin" (or {"type": "eq",
    "engine": "ssl", "params": {...}}) choose for this insert. Same params on every engine (hpf, low_freq/low_gain,
    mid_freq/mid_gain/mid_q, high_freq/high_gain, lpf); values a plugin can't reach are clamped and listed in "notes".
    sidechain: a MIDI/audio track whose own sound (pre-fader, ignoring its mute/solo) drives the effect's detector,
    e.g. a compressor on the bass keyed by "Kick" for ducking/pumping. Works with builtin:compressor, gate, imprint (the key speaks through this track) and VST3s with a
    sidechain input (SSL Bus Compressor 2, Channel Strip 2, G3, LMC+); their external sidechain switch is turned on
    for you (see "notes"). A muted ghost-kick track makes a clean key. Built-in units: reverb decay s, predelay ms;
    delay time beats; mix 0..1."""
    return api.fx_add(track, device, project, index, sidechain)


@tool
def fx_update(track: str, index: int, params: dict | None = None, bypass: bool | None = None,
              replace: Any = None, sidechain: str | None = None, project: str | None = None) -> dict:
    """Change an effect's params (built-in: names from synths_list; VST3: param name -> 0..1 or display text like
    "-6 dB"), bypass it, replace the device, or set its sidechain key (a track name; "" disconnects it and turns
    the plugin's external sidechain switch off). Built-in units: reverb decay s, predelay ms; delay time beats; mix 0..1."""
    return api.fx_update(track, index, project, params, bypass, replace, sidechain)


@tool
def fx_move(track: str, index: int, to_index: int | None = None, to_track: str | None = None, copy: bool = False,
            project: str | None = None) -> dict:
    """Change the order of a chain, or move an effect to another track, bus or "master", keeping its settings,
    state, automation and sidechain key. The signal runs from place 0 up. to_index: where it ends up (None = last).
    copy=True leaves the original in place."""
    return api.fx_move(track, index, to_index, to_track, copy, project)


@tool
def mix_scene(op: str = "list", slot: str | None = None, name: str | None = None, what: list[str] | None = None,
              project: str | None = None) -> dict:
    """Stored mixes, slots "A".."H", kept with the project. op: save | recall | name | delete | list. A scene holds
    every strip's level, pan, mute, solo, inserts, sends and routing and the master's; not notes, instruments or
    fader automation. what (recall): only some of levels, pans, mutes, inserts, sends, routing, master. Save one
    before trying another direction; undo takes a recall back."""
    return api.mix_scene(op, slot, name, what, project)


@tool
def balance(levels: dict | None = None, rest: str = "roles", start: Any = None, end: Any = None,
            section: str | None = None, apply: bool = True, project: str | None = None) -> dict:
    """A rough mix in one call, before EQ and space: measures each part where it plays and sets its fader.
    levels: {"Bass": -5, "Bell": "far"}: dB against the lead (0), or front (0), near (-3), mid (-6), behind (-9),
    far (-14); tracks, a whole kit by its track, one piece ("Drums Snare") or a bus. rest: "roles" gives every other
    part the usual place for its role, "keep" leaves them alone. start/end/section: measure there. Volume automation
    keeps its shape. The old mix is stored first (old_mix says how to go back). apply=False: only report."""
    return api.balance(levels, rest, start, end, section, apply, project)


@tool
def fx_remove(track: str, index: int, project: str | None = None) -> dict:
    """Remove an effect by index."""
    return api.fx_remove(track, index, project)


@tool
def automation(track: str, param: str = "volume_db", points: list | None = None, clear: bool = False,
               project: str | None = None, device: Any = None) -> dict:
    """Automation: points [["1:1", -20], ["5:1", -6]] (linear ramps). clear=True resets. Without device: the
    fader's volume_db or pan. device=<effect index> (track="master" for master effects) or "instrument": param is
    that device's setting, e.g. cutoff on builtin:filter, mix on a reverb; a VST3 takes 0..1 or its shown text
    ("2 kHz"). An automated setting ignores its static value."""
    return api.automation(track, param, points, clear, project, device)


# ---- notes -----------------------------------------------------------------------------------------------------

@tool
def write(track: str, notes: str, at: Any = 0, mode: str = "replace", vel: int | None = None, transpose: int = 0,
          clip_name: str | None = None, project: str | None = None) -> dict:
    """Write notes in TTN notation starting at `at` ("bar:beat" or beats). mode replace clears notes starting in
    the written span; merge layers on top (add a second voice). Clips are created/extended automatically.
    Bar lines '|' are checked against the time signature and mismatches are reported as warnings."""
    return api.write(track, notes, at, project, mode, vel, transpose, clip_name)


@tool
def add_notes(track: str, notes: list, mode: str = "merge", project: str | None = None) -> dict:
    """Add notes as [[pitch ("C4" or 60), position ("5:1" or beats), duration_beats, velocity], ...]."""
    return api.add_notes(track, notes, project, mode)


@tool
def chords(track: str, progression: str | None = None, at: Any = None, end: Any = None, section: str | None = None,
           chord_length: Any = None, rhythm: str | None = None, voices: int = 4, low: str = "C3", high: str = "G5",
           vel: int = 80, gate: float = 1.0, bass: bool = False, bass_octave: int = 2, key: str | None = None,
           mode: str = "replace", project: str | None = None) -> dict:
    """Voice-led chords. Without a progression they follow the chord track (harmony) over the marker `section` or
    [at, end) (end defaults to the end of the chord track). progression: roman numerals in the key
    ("i VI III VII", "ii7 V7 Imaj7", "V/V", "bVI") or symbols ("Dm Bb F C", "Cmaj7/E"); each lasts chord_length
    (default 1 bar), override per chord with ":beats" ("i:2 iv:2 V:4"); with end/section it repeats to fill them.
    rhythm repeats within each chord: "h h", "q. e q q", "e r:e e e q h", "q>" accents.
    voices/low/high bound the voicing; bass=True adds a root in bass_octave."""
    return api.chords(track, progression, at, project, key, chord_length, rhythm, voices, low, high, vel, gate,
                      bass, bass_octave, mode, end, section)


@tool
def pattern(track: str, pattern: str, progression: str | None = None, at: Any = None, end: Any = None,
            section: str | None = None, rate: float = 0.5, octave: int = 4, vel: int = 85, gate: float = 0.9,
            chord_length: Any = None, restart: bool = True, key: str | None = None, mode: str = "replace",
            project: str | None = None) -> dict:
    """Arpeggios/basslines/ostinatos that follow the chords: the chord track over `section` or [at, end) when no
    progression is given (like chords()), else the progression. pattern = chord degrees, one per `rate` beats:
    "1 3 5 8 5 3" arp, "1 . 1 5- 8 . 5- ." bass, "1 - - 5 8 -" ('-' holds, '.' rests), "5+"/"3-" octave
    shifts, "b7"/"#4" altered degrees above the root, "1>" accent. octave = octave of the chord root (C4 = middle C; bass ~2)."""
    return api.pattern(track, progression, pattern, at, project, key, chord_length, rate, octave, vel, gate,
                       restart, mode, end, section)


@tool
def drums(track: str, grid: dict, at: Any = 0, bars: int = 1, steps_per_beat: int = 4, swing: float = 0.0,
          vel: int = 100, drum_map: dict | None = None, mode: str = "replace", project: str | None = None) -> dict:
    """Step-sequenced drums: {"kick": "x.......x.x.....", "snare": "....x.......x...", "hat": "x.x.x.x.x.x.x.xX"}.
    x hit, X accent, o ghost, . rest; "|" separates alternate bars that cycle ("x...x...|x...x.x."). Names are
    GM (kick snare clap rim hat pedal_hat open_hat tom_low tom_mid tom_high crash ride ride_bell shaker
    tambourine cowbell ...) or MIDI numbers; drum_map overrides note numbers for non-GM kits."""
    return api.drums(track, grid, at, bars, project, steps_per_beat, swing, vel, drum_map, mode)


@tool
def cc(track: str, controller: Any, start: Any, end: Any = None, from_value: float | None = None,
       to_value: float | None = None, points: list | None = None, shape: str = "linear",
       resolution: float | None = None, mode: str = "replace", project: str | None = None) -> dict:
    """MIDI CC / pitch-bend curves: controller 1 (mod wheel = dynamics on most orchestral libraries), 11
    (expression), 64 (sustain), "bend" (-1..1; built-in synths move two semitones each way). Ramp from_value->to_value between start and end with shape
    linear|exp|log|swell, or explicit points [["1:1", 40], ["3:1", 100]]."""
    return api.cc(track, controller, start, end, from_value, to_value, points, shape, resolution, project, mode)


@look
def notes_read(track: str | None = None, start: Any = None, end: Any = None, format: str = "ttn",
               exact: bool = False, project: str | None = None) -> dict:
    """Read notes back as TTN per clip (format="ttn") or as [name, bar:beat, dur, vel] lists (format="list").
    TTN snaps humanized timing to a 1/24-beat grid and velocity to steps of 4 unless exact=True. end "24" includes
    bar 24; "24:1" stops before it."""
    return api.notes_read(track, start, end, project, format, exact)


@tool
def notes_edit(track: str, op: str, start: Any = None, end: Any = None, low: Any = None, high: Any = None,
               semitones: int | None = None, steps: int | None = None, grid: float | None = None,
               strength: float | None = None, swing: float | None = None, ends: bool | None = None,
               timing_ms: float | None = None, velocity: int | None = None, seed: int | None = None,
               set: int | None = None, scale: float | None = None, add: int | None = None,
               ramp_from: int | None = None, ramp_to: int | None = None, overlap: float | None = None,
               dur: float | None = None, factor: float | None = None, beats: float | None = None,
               axis: Any = None, interval: int | None = None, project: str | None = None) -> dict:
    """Edit notes in [start, end) and pitch [low, high] on a track. op:
    transpose(semitones | steps=diatonic) quantize(grid, strength, swing, ends) humanize(timing_ms, velocity, seed)
    velocity(set | scale | add | ramp_from+ramp_to) legato(overlap) length(dur | scale) stretch(factor)
    shift(beats) reverse invert(axis) double(interval: 12 octave, -12, 7...) delete fit_scale dedupe"""
    args = _clean(dict(semitones=semitones, steps=steps, grid=grid, strength=strength, swing=swing, ends=ends,
                       timing_ms=timing_ms, velocity=velocity, seed=seed, set=set, scale=scale, add=add,
                       ramp_from=ramp_from, ramp_to=ramp_to, overlap=overlap, dur=dur, factor=factor, beats=beats,
                       axis=axis, interval=interval))
    return api.notes_edit(track, op, start, end, low, high, project, **args)


@tool
def clip_edit(clip: Any, op: str, to: Any = None, track: str | None = None, times: int = 1, length: Any = None,
              at: Any = None, name: str | None = None, bpm: float | None = None, pitch: float | None = None,
              project: str | None = None, grid: Any = None, fade: Any = None, gain_db: Any = None) -> dict:
    """clip: id or list of ids (one undo). Ops: move/copy(to, track) duplicate(times)
    resize(length) split(at) trim(at = new left edge) glue(list, or one clip + the next) delete rename(name)
    mute unmute quantize(grid; MIDI notes to the song grid; audio: hits to the grid, stretched, no cuts)
    unwarp (audio back to how it was played) slice (cut at hits) fade(fade = [in, out]
    seconds, null keeps one) gain(gain_db) stretch(bpm, pitch) -
    audio: bpm = its own tempo, follows the song's (0 = off); pitch = semitones."""
    fi, fo = (list(fade) + [None, None])[:2] if isinstance(fade, (list, tuple)) else (fade, None)
    more = dict(grid=grid, fade_in=fi, fade_out=fo, gain_db=gain_db, markers=[] if op == "unwarp" else None)
    op = {"quantize_hits": "quantize", "unwarp": "warp"}.get(op, op)
    return api.clip_edit(clip, op, project, to, track, times, length, at, name, bpm, pitch,
                         **{k: v for k, v in more.items() if v is not None})  # unset: api's defaults


@tool
def comp(track: str, start: Any, end: Any, use: int, project: str | None = None, group: bool = False) -> dict:
    """Comping: from start to end, hear recording pass `use` on a track and mute the others there (cut at the
    edges; nothing is deleted). Passes are the `pass` numbers on the track's clips in project_info: one per time
    round the loop while recording, one per new recording over old material, 0 = not recorded. The answer lists
    what is heard where. group=true: audio tracks recorded together with it (a drum kit's mics) follow."""
    return api.comp(track, start, end, use, project, group)


@tool
def arrange(op: str, start: Any, end: Any, to: Any = None, tracks: list[str] | None = None,
            mode: str = "replace", project: str | None = None) -> dict:
    """Section editing across tracks: copy(start,end,to) move(start,end,to) insert(start,end) opens a gap,
    delete(start,end) removes and closes the gap, clear(start,end). copy mode="replace" (default) clears the
    destination's notes first, "merge" layers onto them. Automation moves with insert/delete; markers, tempo
    changes, loop region, song length and the chord track do too unless `tracks` limits it to some tracks (copy
    takes the chord track along in replace mode)."""
    return api.arrange(op, start, end, to, tracks, project, mode)


@tool
def audio_import(track: str, file: str, at: Any = 0, gain_db: float = 0.0, fade_in: float = 0.0,
                 fade_out: float = 0.0, bpm: float | None = None, pitch: float = 0.0,
                 project: str | None = None) -> dict:
    """Place an audio file (wav/flac/ogg/aiff) on an audio track; it's copied into the project.
    bpm: its own tempo, so it follows the song's; pitch: semitones."""
    return api.audio_import(track, file, at, project, True, gain_db, fade_in, fade_out, bpm, pitch)


@tool
def midi_import(file: str, at: Any = 0, instrument: Any = None, project: str | None = None) -> dict:
    """Import a .mid file as new tracks (one per MIDI track)."""
    return api.midi_import(file, at, project, instrument)


@tool
def midi_export(path: str | None = None, project: str | None = None) -> dict:
    """Export a multi-track .mid (tempo, markers, one track per part) for finishing in a DAW."""
    return api.midi_export(path, project)


@look
def theory(scale: str | None = None, chord: str | None = None, progression: str | None = None,
           key: str | None = None, range: str | None = None, chords_in_key: str | None = None,
           sevenths: bool = False) -> dict:
    """Theory lookups: scale notes ("D dorian"), chord tones ("F#m7b5"), a progression's chords in a key,
    diatonic chords of a key, an instrument's playable/comfortable range ("cello")."""
    return api.theory_info(scale, chord, progression, key, range, chords_in_key, sevenths)


@look
def knowledge(topic: str | None = None, find: str | None = None, seat: str | None = None) -> dict:
    """Reference notes on theory and craft (cadences, voice leading, modulation, form, textures...), read a piece
    at a time. No arguments: the index. topic="cadences" a note, "cadences#half" one section of it (cheapest);
    find="deceptive cadence" the sections that mention it. seat= narrows the index to one seat's notes."""
    return _knowledge.knowledge(topic, find, seat)


@tool
def lessons(seat: str | None = None, add: list[str] | None = None, remove: list[int] | None = None) -> dict:
    """Lessons earlier sessions taught a seat, kept across sessions; the latest go into that seat's brief.
    seat: a seat or "all" (default yours). add: rules that change a decision, with the reason. remove: numbers
    to drop (stale, wrong, merged). The Producer, Review and the user write for any seat, others for their own."""
    return _knowledge.lessons(seat, add, remove)


# ---- library -----------------------------------------------------------------------------------------------------

@look
def plugins_list(kind: str | None = None, query: str | None = None) -> dict:
    """Installed VST3 plugins (kind: instrument | effect)."""
    return api.plugins_list(kind, query)


@tool
def plugins_scan(force: bool = False, retry_failed: bool = False) -> dict:
    """Scan VST3 folders for new plugins (each is probed in a separate process)."""
    return api.plugins_scan(force, retry_failed)


@look
def plugin_params(device: str, query: str | None = None, limit: int = 120) -> dict:
    """List a VST3 plugin's (or "patch:<id>"'s) parameters with current value and display text."""
    return api.plugin_params(device, query, limit)


@look
def patches_list(query: str | None = None, kind: str | None = None, plugin: str | None = None) -> dict:
    """Saved patches (a plugin + a stored sound) searchable by words in id/name/tags/description."""
    return api.patches_list(query, kind, plugin)


@tool
def patch_capture(plugin: str, name: str, tags: list[str] | None = None, description: str = "",
                  base_patch: str | None = None, role: str | None = None, dynamics_cc: int | None = None,
                  drum_map: dict | None = None, patch_id: str | None = None) -> dict:
    """ONLY when the user is at the computer: opens the plugin's window so they can load/tweak a sound; when they
    close it the state is saved as a patch and auditioned. dynamics_cc: 1 or 11 if the sound's loudness follows
    that CC. drum_map: {"kick": 36, ...} for non-GM kits."""
    return api.patch_capture(plugin, name, tags, description, base_patch, role, dynamics_cc, drum_map, patch_id)


@tool
def patch_import(plugin: str, preset_file: str, name: str, tags: list[str] | None = None, description: str = "",
                 role: str | None = None) -> dict:
    """Create a patch headlessly from a .vstpreset/.fxp file for that plugin, or a MODO DRUM kit (.mdrp)."""
    return api.patch_import(plugin, preset_file, name, tags, description, role)


@tool
def patch_import_folder(plugin: str, folder: str, tags: list[str] | None = None, role: str | None = None) -> dict:
    """Create patches headlessly from every .vstpreset/.fxp (or MODO DRUM .mdrp kit) in a folder (subfolders
    included; each subfolder name becomes a tag). Returns the imported patch ids, per-file errors, and MODO kits
    skipped because their sound pack isn't installed."""
    return api.patch_import_folder(plugin, folder, tags, role)


@tool
def patch_update(patch_id: str, name: str | None = None, tags: list[str] | None = None,
                 description: str | None = None, role: str | None = None, dynamics_cc: int | None = None,
                 drum_map: dict | None = None, range: list | None = None, channel: int | None = None) -> dict:
    """Edit a patch's metadata. channel (1-16): MIDI channel the track's notes go out on, for patches that are one
    slot of a multitimbral plugin state (HALion slot N listens on channel N by default)."""
    return api.patch_update(patch_id, name, tags, description, role, dynamics_cc, drum_map, range, channel)


@look
def synths_list() -> dict:
    """Built-in synth presets and effects with their parameters and defaults."""
    return api.synths_list()


@tool
def drum_kits(kit: str | None = None, piece: str | None = None, track: str | None = None, save: str | None = None,
              project: str | None = None) -> dict:
    """Built-in drum kits, by genre (no arguments); kit or track: what each slot plays; piece="kick": its sounds.
    Play one with instrument="kit:trap". Mix kits on the track with track_update(instrument_params={"snare": "snare-dnb",
    "hat": "kit:909", "kick.tune": -2, "kick.decay": 0.7, "all.room": 0.2}); "off" silences a slot, "" takes a change back.
    drum:<sound> plays one sound tuned over the keys (drum:kick-808-trap = 808 bass). track + save="Name" keeps the mix."""
    return api.drum_kits(kit, piece, track, save, None, project)


@look
def sfz_list(query: str | None = None) -> dict:
    """SFZ instruments found in the sample folders (search by words in the path)."""
    return api.sfz_list(query)


@look
def sfz_info(path: str) -> dict:
    """An SFZ instrument's playable range, keyswitches and the CCs it responds to."""
    return api.sfz_info(path)


@tool
def sounds(want: str = "", like: str | None = None, beside: list[str] | None = None, together: int | None = None,
           plays: str | None = None, source: str | None = None, favourites: bool = False, count: int = 8,
           favourite: str | None = None, unfavourite: str | None = None, scan: str | None = None) -> dict:
    """Find instruments by how they sound, from measurements of every pitched sound here, plugin presets nobody has
    imported included. want: words for the sound (dark/bright, airy/pure, wide/mono, slowly moving/still/pulsing/
    shimmering, slow attack/plucky, long/short tail, sustained/decaying, deep/room for bass; very, slightly, not)
    plus names or tags: "very dark wide slowly moving pad, long tail". like: a sound's id; want then says what should
    differ ("airier"). beside: ids it has to leave room for. together: pick this many that do not mask each other.
    plays: notes it must reach, "C2-G4". source: patch | sfz | synth | preset. Ids go into track_add and audition.
    favourite/unfavourite: only when the user says so. scan: start | stop | state (runs in the background)."""
    if scan:
        return api.sounds_scan(scan)
    if favourite or unfavourite:
        return api.sounds_favourite(favourite or unfavourite, bool(favourite))
    return api.sounds_find(want, like, beside, together, plays, source, favourites, count)


@look
def audition(instrument: str | list[str], phrase: str = "auto") -> dict:
    """Render a short test phrase through an instrument to check it makes sound and how bright it is.
    instrument: one, or a list to compare candidates in one call (up to 12; each answers with its own figures or
    its own error). phrase: auto | chords | melody | bass | drums | any TTN text."""
    if isinstance(instrument, str):
        return api.audition(instrument, phrase)
    if not instrument or len(instrument) > 12:
        raise ValueError("Pass 1 to 12 instruments")
    out = []
    for name in instrument:
        try:
            r = api.audition(name, phrase)
            r.pop("file", None)  # the list is for comparing figures; audition one alone for its file
            out.append(r)
        except Exception as e:  # noqa: BLE001 - one that fails must not lose the others
            out.append({"instrument": name, "error": f"{type(e).__name__}: {e}"})
    return {"auditions": out}


# ---- render & review -------------------------------------------------------------------------------------------

@tool
def render(out: str | None = None, format: str = "wav", bits: int = 24, loop: str = "auto", normalize: bool = True,
           stems: bool = False, layers: bool = False, midi: bool = False, project: str | None = None) -> dict:
    """Render and analyse. out: folder or file path (extension sets format: .wav .ogg .flac .mp3); default
    <project>/renders. loop: auto (use project loop) | off | loop (loop body only) | intro+loop (with loop points).
    stems: per-track files; layers: one file per track layer (adaptive music); midi: also export .mid.
    Report: lufs, true peak, band balance %, per-track levels, warnings to act on, and file_format (sample rate,
    channels, bit depth of what was written: enough to check a delivery spec; the rate is the project's)."""
    rep = api.render(project, out, format, bits, loop, normalize, stems, layers, midi)
    return _mix_pass(rep) if out is None else rep


MIX_PASSES = 3  # briefs.MIX: two or three listening passes; a big cast gets more (_mix_passes)
_passes = 0     # working renders by this process; a launched agent's server lives for one run


def _mix_passes() -> int:
    """Listening passes for this session's mix: three, plus one per ten tracks past ten (a 30-track
    orchestra gets five)."""
    try:
        n = len(api.load(None).tracks)
    except Exception:
        return MIX_PASSES
    return MIX_PASSES + max(0, (n - 1) // 10)


def _mix_pass(rep: dict) -> dict:
    """Tell a launched Mix agent which listening pass this working render starts, first in the report. A brief
    that says "three at most" was read once and forgotten by the sixth render; the count arrives with each one.
    Nothing is refused: a take that came back may need another round, and that is a new run."""
    global _passes
    if not _launched() or studio.me() != "mix" or not isinstance(rep, dict):
        return rep
    _passes += 1
    n, MIX_PASSES = _passes, _mix_passes()
    if n < MIX_PASSES:
        note = (f"Listening pass {n} of {MIX_PASSES}. Fix the two or three things a listener would notice first; "
                f"leave the rest.")
    elif n == MIX_PASSES:
        note = (f"Listening pass {n} of {MIX_PASSES}: the last one. If this render shows what you just changed did "
                f"harm, undo() that; otherwise change nothing more. Hand in now with take_submit(summary) and put "
                f"what is still off in the summary, with bars and tracks.")
    else:
        note = (f"This is render {n}; your brief allows {MIX_PASSES} listening passes. Stop here: take_submit(summary) "
                f"with what is still off, and let the Producer decide whether it is worth another round.")
    return {"mix_pass": note, **rep}


cue_catalog = tool(api.cue_catalog)
phrasing_report = look(api.phrasing_report)


@look
def score(start: Any = None, end: Any = None, section: str | None = None, tracks: list[str] | None = None,
          check: bool = True, project: str | None = None) -> dict:
    """Read the music as a score, bar by bar: the chord on each beat (from the chord track; "Dm*" = inferred from
    the notes where it has none) and every part's notes in TTN, columns lined up by beat so you can see what
    sounds together. Harmony warnings ("!" lines and `warnings`) give bar:beat and a fix: lead/bass notes that clash
    with the chord on strong beats (not passing/neighbour notes that move on by step), parallel 5ths/8ves between
    bass and lead, voice crossings, parts that don't follow the chord track, leading tones and 7ths that don't
    resolve at V-I, +6/Neapolitan chords that skip V, leaps wider than an octave, a loop closing on V-I. Range: start/end or a marker section
    (default the whole song, up to 32 bars; end "24" includes bar 24). tracks: only these parts (drums are left out
    unless named)."""
    return api.score(start, end, section, tracks, check, project)


@look
def analyze(images: bool = True, start: Any = None, end: Any = None, project: str | None = None) -> dict:
    """Note checks (out-of-key, out-of-range, overlaps, low-register mud) and harmony_warnings (as in score()).
    images=True also writes a piano-roll PNG and a spectrogram PNG of the last render and returns their paths:
    open them to see the arrangement. A crew agent launched by the studio cannot open files, so it gets the checks
    only - score() is its view of the notes and listen() of the sound."""
    return api.analyze(project, images and not _launched(), start, end)


@look
def listen(reference: str | None = None, probe: bool = True, section_bars: int | None = None,
           tracks: list[str] | None = None, start: Any = None, end: Any = None, section: str | None = None,
           project: str | None = None) -> dict:
    """Your ears: measures the rendered audio instead of the notes. Run it after render() and act on its warnings.
    sections: loudness (LUFS), brightness, stereo width, notes per bar and each track's level per marker section
    (or every section_bars bars), bar_lufs (one value per bar), energy_arc; flags neighbouring sections that barely
    differ and big level jumps at the loop point.
    masking: each track's main band and how far it sits above (+) or under (-) the rest of the mix there, what covers
    it, and pairs of tracks fighting for one band (kick vs bass, pad vs lead) with the bars.
    verify: bars where a track has notes but no sound, and a probe render of every pitch each track uses (tracks:
    limit it to these): pitches that are silent or much quieter (out of range), slow attacks, instruments sounding
    transposed, and what each drum note really sounds like (kick/snare/hat/cymbal/click) vs its name.
    dynamics: per track as delivered, while it plays: lufs, crest_db (peak over RMS; drums under 8 are squashed),
    range_lu, and jumps (bars where a part leaps out of its own level). leads: the tracks masking holds on top.
    reference: a recording (path, or a reference()'s name) to compare the mix with: tone per octave at equal
    loudness, loudness range, crest, brightness, width (default: every reference used for the mix). With a bar range,
    against the section of it that is closest in level.
    start/end ("13:1", "25:1"; end "24" includes bar 24) or a marker section: sections, bar_lufs and masking for
    those bars only. To look
    closely at a few bars, pass the range with section_bars=1 instead of asking for a block per bar of the song."""
    return api.listen(project, reference, probe, section_bars, tracks, start, end, section)


@look
def compare(before: str | int, start: Any = None, end: Any = None, section: str | None = None,
            project: str | None = None) -> dict:
    """What changed against another version, measured on both renders. Run it whenever the ask is relative ("darker",
    "softer drums, same tune"): listen() finds faults in one mix, not whether it became what was asked.
    before: a song or folder, a take ("tk2"), "session", or an earlier revision of this one (its number: note
    project_info's rev before you start).
    notes: parts rewritten, played differently, identical. mix: length, loudness, brightness, tone per octave,
    punch, width. parts_db: each part's level against the whole band, + is louder. sections: brightness, and only the
    parts that moved differently there than in the whole song. edits: every setting changed. "About the same" is a
    finding: if that is what was meant to change, it did not. start/end or section: the sound of those bars only."""
    return api.compare(before, start, end, section, project)


@tool
def hear(question: str, start: Any = None, end: Any = None, section: str | None = None,
         compare: list[str] | None = None, file: str | None = None, votes: int = 1,
         project: str | None = None) -> dict:
    """A listening model's ears on the mix, for what measuring cannot settle: does it fit the brief, does it sound
    generic, does the drop land, which version is better. Ask one pointed question ("Does the B section lift
    after the A? What holds it back?"). Returns verdict, fits_brief and generic_risk (0-10), problems with times
    (m:ss from the clip start) and fixes, strongest_moment, answer.
    start/end or section: those bars only (shorter is cheaper and sharper; up to 3 minutes).
    compare: takes ("tk2", "session") or audio files, heard as B, C... over the same bars -> winner and why.
    votes 2-3: ask again and keep what repeats, for a verdict that decides a take.
    It hears 16 kHz mono: nothing above 8 kHz, no stereo, and its tempo/key/timing claims are guesses - listen()
    and score() are the facts. Costs money per call: after listen(), not instead of it."""
    return api.hear(question, start, end, section, compare, file, votes, project)


@look
def scope(target: str = "mix", start: Any = None, end: Any = None, section: str | None = None,
          images: bool = True, project: str | None = None) -> dict:
    """Mixing meters (the user's OmniScope analyser, measured on the render). target: "mix" (as delivered:
    normalised and limited), a track or bus name (its sound in the mix), or an audio file (a reference, a stem).
    loudness: integrated, momentary/short-term max, loudness range, true peak, PLR, PSR (peak over short-term
    loudness: below ~7 LU the mix is squashed; psr_min_at says where). stereo: correlation (1 mono, <0 out of phase,
    its lowest moment), width % (side over mid), mono_loss_db (0 mono, -3 uncorrelated, lower cancels), and per
    octave band balance_db (+ = left), width, mono loss. spectrum: tilt_db_oct (pink -3; finished mixes -4 to -5.5)
    and third-octave bumps/dips against it. resonances: narrow peaks that stand out in many frames (Hz, note,
    dB, % of the audio, on the mix the track carrying it); "music" marks one that comes and goes with that part's
    notes (a harmonic or the instrument's own partial), not a fault. Use it on a track before EQing it:
    cut the resonances it names, not guessed ones. start/end or section: those bars only.
    images=True also writes one PNG (loudness over time, spectrum mid/side, goniometer): open it to see the mix."""
    return api.scope(project, target, start, end, section, images and not _launched())


@tool
def play(file: str | None = None, project: str | None = None) -> dict:
    """Play a file (default: the last render) in the user's audio player."""
    return api.play(file, project)


@tool
def ui_open(project: str | None = None) -> dict:
    """Open the TuneTrack editor (arrangement, piano roll, mixer) in the browser for the user."""
    from .server import ensure_running
    url = ensure_running()
    if project:
        api.project_open(project)
    import webbrowser
    webbrowser.open(url)
    return {"url": url}


# ---- studio: seats, tasks, talkback, Needs You, takes -------------------------------------------------------------

@look
def studio_status(session: str | None = None) -> dict:
    """The studio board: seats and who is in them, open tasks, takes waiting for acceptance, the user's Needs You
    list, and which seat you are. Start here when you join a session from outside. A crew agent the studio
    started has what it needs in its task message: this is for looking something up mid-task."""
    if _launched():
        return studio.studio_status(session, lean=True)
    out = studio.studio_status(session)
    if studio.me() in (roles.YOU, "producer"):
        out["departments"] = [f"{r['id']}: {r['purpose']}" for r in roles.catalog()]
    return out


@tool
def seat_join(seat: str | None = None) -> dict:
    """Take a seat in the session ("composer", "mix", ...), or stand up again (None): you then act for the user.
    A seated client works in takes and gets that seat's tasks and messages from inbox()."""
    return studio.seat_join(seat)


@tool
def seat_assign(seat: str, kind: str | None = None, runner: str | None = None, model: str | None = None,
                effort: str | None = None, label: str | None = None, mode: str | None = None,
                notes: str | None = None, session: str | None = None, audition_model: str | None = None) -> dict:
    """Put someone in a seat or change how it works. kind: "agent" (with runner = claude | codex | kilo | agy and a
    model), "human" (the user takes it), "external" (an outside app sits in), "none" (empty it).
    mode: "propose" (work in takes) or "direct". notes: standing instructions for whoever sits there.
    audition_model: cheaper model for audition-only runs ("" = off)."""
    return studio.seat_assign(seat, kind, runner, model, effort, label, mode, notes, session, audition_model)


@tool
def task_add(seat: str, title: str, detail: str = "", depends: list[str] | None = None, scope: dict | None = None,
             session: str | None = None) -> dict:
    """Give a seat a task. detail: enough to work from alone - what to make, which tracks and bars, what it must
    fit with, what done looks like. depends: task ids that must be done first. scope: {"tracks": [...],
    "bars": "9-16"}. Seats: producer, spotting, composer, arranger, rhythm, sound, tracking, mix, review."""
    return studio.task_add(seat, title, detail, depends, scope, session)


@tool
def task_update(task: str, state: str | None = None, result: str | None = None, title: str | None = None,
                detail: str | None = None, depends: list[str] | None = None, session: str | None = None) -> dict:
    """Move a task along: state = queued | working | needs_you | done | failed | cancelled (take_submit sets
    "submitted" for you; a task a crew agent was started on is already "working"). result: one or two sentences on
    what was done, or why it failed and what you tried."""
    return studio.task_update(task, state, result, None, title, detail, depends, session)


@tool
def inbox(session: str | None = None) -> dict:
    """What is waiting for your seat: unread messages (including the user's answers to your questions) and your
    open tasks. A crew agent the studio started gets both in its task message; call this only to look for
    something new mid-task."""
    return studio.inbox(None, True, session)


@tool
def message_send(to: str, text: str, task: str | None = None, session: str | None = None) -> dict:
    """Talkback: say something to a seat, to "all", or to "you" (the user), in a line or two. task: the task it is
    about. Send one when the receiver has to act on it or decide differently because of it - not to say that
    something is done or passed, which the board shows. Work that someone must do goes on the board with task_add."""
    return studio.message_send(to, text, task, session)


@tool
def report_write(title: str, body: str, kind: str = "report", report: str | None = None,
                 session: str | None = None) -> dict:
    """File a document in the studio's REPORTS when your task asks for one: a review, or findings someone will act
    on. Not a record of what you did - a hand-in summary or a task result is that. body: markdown, findings first,
    one line each (where: bars, tracks | what you measured | who should fix it). kind: "report", "review" or "note".
    report: the id of an earlier one to replace instead of filing a new one."""
    return studio.report_write(title, body, kind, report, session)


@look
def report_list(session: str | None = None) -> dict:
    """The reports filed in this session (id, title, kind, who filed it)."""
    return studio.report_list(session)


@look
def report_read(report: str, session: str | None = None) -> dict:
    """One report in full, by id."""
    return studio.report_read(report, session)


@tool
def ask_human(title: str, detail: str = "", kind: str = "decision", options: list[Any] | None = None,
              task: str | None = None, blocks: list[str] | None = None, session: str | None = None) -> dict:
    """Put something on the user's Needs You list. kind: "decision" (choose between options), "input" (they must
    provide or pick something), "blocker" (you cannot continue). options: labels, or {"label", "take": "<take
    id>", "audio": "<file>", "detail"} so each can be auditioned. task: the task it is about (it waits);
    blocks: other tasks that must wait too. The answer arrives in inbox(). Keep working on what doesn't depend on
    it. For real choices and blockers only - not progress reports, and not "please listen for me": listen() and
    render() are how you hear. When taste has to decide between versions, pass their takes as options so the user
    gets a play key for each."""
    return studio.ask_human(title, detail, kind, options, task, blocks, session)


@tool
def needs_you(resolve: str | None = None, option: str | None = None, text: str = "",
              session: str | None = None) -> dict:
    """The user's Needs You list. With resolve=<item id>, answer it for the user: option = the chosen option's id
    or label, text = anything they added. Only answer with what the user actually said."""
    if resolve:
        return studio.attention_resolve(resolve, option, text, session)
    return studio.attention_list("open", session)


@tool
def take_new(name: str | None = None, task: str | None = None, session: str | None = None) -> dict:
    """Cut a take: a private copy of the session's project. Your tools then edit the take, so nobody's work changes
    under you and yours isn't heard until it is accepted. task: the task the take is for."""
    return _take_in_hand(task, session) or takes.take_new(name, task, None, True, session)


def _take_in_hand(task: str | None, session: str | None) -> dict | None:
    """The take a launched agent already works in, when it asks for one for the same task (or names none). The
    floor manager cuts the take before the agent starts; an agent that calls take_new() out of habit would leave
    that one open and empty and hand in another. It gets the one it has."""
    d = api._default_project
    if not _launched() or not d or session:
        return None
    try:
        meta = takes._meta(Path(d))
    except (OSError, ValueError, KeyError):
        return None  # its tools edit the session: there is no take yet
    if meta.get("state") != "open" or meta.get("seat") != studio.me():
        return None
    if task and str(task).strip().lower() != str(meta.get("task") or "").lower():
        return None
    return {"take": meta["id"], "project": str(d), "base_rev": meta.get("base_rev"),
            "note": f"You already have {meta['id']} open" + (f" for {meta['task']}" if meta.get("task") else "")
                    + ": your tools edit it and nothing new was cut. take_diff shows what you changed; "
                      "take_submit hands it in."}


@tool
def take_use(take: str | None = None, session: str | None = None) -> dict:
    """Point your tools at an existing take (to continue or audition it), or back at the session (None)."""
    return takes.take_use(take, session)


@look
def take_diff(take: str | None = None, session: str | None = None) -> dict:
    """What a take changed (default: the one you are working in), anything outside its seat's department, and - if
    the session has moved on since - the conflicts accepting it would hit."""
    return takes.take_diff(take, session)


@tool
def take_sync(take: str | None = None, on_conflict: str = "fail", session: str | None = None) -> dict:
    """Bring what the session has accepted since your take was cut into your take. on_conflict: "fail" (list the
    conflicts, change nothing), "mine" or "session"."""
    return takes.take_sync(take, on_conflict, session)


@tool
def take_submit(summary: str, take: str | None = None, session: str | None = None) -> dict:
    """Hand in your take. summary, three lines at most: what you made and where (tracks, bars), what to check, and
    anything you could not do or verify. The take's diff is shown to whoever auditions it: do not list it again."""
    return takes.take_submit(summary, take, session)


@tool
def take_accept(take: str, on_conflict: str = "fail", session: str | None = None) -> dict:
    """Merge a take into the session (one undo step). Listen first: take_use(take), render(), listen().
    on_conflict: "fail" (default: list the conflicts, change nothing), "take" or "session" wins each conflict.
    Finishes the take's task and any task to audition it, and puts your tools back on the session."""
    return takes.take_accept(take, on_conflict, session)


@tool
def take_reject(take: str, reason: str, session: str | None = None) -> dict:
    """Send a take back to its seat. reason: what has to change, specific enough to act on - bars, tracks, what
    you heard. Its task goes back in the queue and the take stays open for the seat to continue. Finishes any task
    to audition it and puts your tools back on the session."""
    return takes.take_reject(take, reason, session)


@tool
def take_discard(take: str, session: str | None = None) -> dict:
    """Close a take without merging it: its work is left out of the session for good (the files stay on disk).
    For a take that is not wanted - superseded, cut by mistake, or left over when its task was closed. A take
    that needs changes is returned with take_reject instead."""
    return takes.take_discard(take, session)


@tool
def cleanup(project: str | None = None, dry_run: bool = False) -> dict:
    """Free disk: delete cached renders no live project (session, open or handed-in takes) would use again."""
    return api.cleanup(project, dry_run)


def apply_seat() -> list[str]:
    """Leave a seated agent only its seat's tools (roles.py); the user and unseated clients keep them all."""
    allowed = roles.tools_for(studio.me())
    removed = [] if allowed is None else [n for n in TOOLS if n not in allowed]
    for n in removed:
        mcp.remove_tool(n)
    return removed


def main() -> None:
    apply_seat()
    mcp.run()


if __name__ == "__main__":
    main()
