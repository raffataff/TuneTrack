# TuneTrack

An AI-controllable multitrack music workstation for game soundtracks. An agent (Claude Code, or anything that speaks MCP or
runs a shell) writes notes, chords, patterns and expression curves; TuneTrack plays them through real instruments (your VST3
plugins, SFZ sample libraries, built-in synths), mixes them through your VST3 effects, masters, and renders loop-ready files
with analysis the agent can act on. A browser editor gives you the usual arrangement / piano roll / mixer tools on the same
project, live.

```
"Use TuneTrack to make main-menu music for this game"
  -> agent reads the game, writes a brief, plans the form, composes, renders, reviews the report and piano roll,
     fixes issues, delivers Audio/Music/menu_theme.ogg + menu_theme.loop.json
```

## Setup

```bash
uv sync
```
```bash
uv run tunetrack setup
```
```bash
uv run tunetrack install-claude
```

`setup` creates `library/` and scans every VST3 in `C:\Program Files\Common Files\VST3` (each plugin is probed in its own
process; re-run `tunetrack scan` after installing plugins). `install-claude` copies the skill to `~/.claude/skills/tunetrack`
and registers the MCP server with Claude Code at user scope, so every project can use it. Restart Claude Code afterwards.

Then, in any project: *"use TuneTrack to generate some menu music for this project"*.

## Sound sources

| Source | Use | How the agent picks it |
|---|---|---|
| **Patches** | A VST3 plugin plus a saved sound (HALion program, BBC SO instrument, a Supermassive setting...) | `patch:<id>` |
| **SFZ** | Sample libraries played by TuneTrack's own sampler, no GUI needed | `sfz:<path>` |
| **Built-in synths** | 23 Faust synths: supersaw, pads, strings, brass, basses, Karplus-Strong plucks, FM keys/bells/mallets, chiptune channels, organ | `synth:<name>` |
| **Drum kits** | 53 built-in kits in ten styles, made from 209 drum sounds; every piece can be swapped | `kit:<name>` |
| **VST3 directly** | Instruments that make sound with default settings (e.g. MODO DRUM) | `vst3:<name>` |

**Drum kits.** The built-in kits run from drum machines (808, 909, LM-1) through house, techno, bass music, hip-hop and pop to
acoustic and cinematic kits, with 62 kicks and 48 snares among the sounds. In the editor, **EDIT KIT** on a drum track opens the
kit sheet: pick a kit, take any piece from another kit or from the list of sounds, turn its dials (tune, decay, tone, punch,
drive, room, level, pan), hear it in a loop, and save the result as your own kit. Agents do the same with `drum_kits()` and
`track_update(instrument_params={"snare": "snare-rock", "hat": "kit:909", "kick.tune": -2})`. The sounds are calculated by
`drumsynth.py` from the recipes in `drumbook.py` the first time they are needed and kept in `library/drums/`; no samples are
shipped. Songs made with the older `synth:drums` keep it until you choose a kit.

**One mixer track per piece.** A new kit track comes split: `<kit> Kick`, `Snare`, `Clap`, `Hat`, `Toms`, `Cymbals` and `Perc`, each
with its own fader, inserts and sends, into a `<kit> Bus`. The notes stay on the kit track. **SPLIT** and **ONE TRACK** on the TRACK
tab switch it later, or `track_update(track, split=True/False)`; `track_add(..., split=False)` starts whole. Splitting moves the
kit's own inserts, fader and sends to the bus, so it sounds the same.

**MODO DRUM multi-out.** A MODO kit track is split over the kit's outputs by default, the way you would route it in
MODO's mixer in Cubase: TuneTrack sets each mixer channel's output in the kit and adds output tracks `<kit> Kick`, `Snare`,
`Hat`, `Toms`, `Cymbals`, `OH`, `Room` and `Perc` (each with its own fader, inserts and sends) into a `<kit> Bus`. The notes stay
on the kit track. `track_add(..., split=False)` keeps one stereo kit; `track_update(track, split=True/False)` changes it later.
Multi-out plays in the engine; the DawDreamer renderer plays the whole kit on the kit track and says so.

**Capturing patches.** HALion Sonic, Groove Agent, BBC Symphony Orchestra, Spitfire LABS and most romplers load empty, so an
agent can't use them until you've saved some sounds:

```bash
uv run tunetrack capture "HALion Sonic" "Warm Strings" --tags strings,legato,warm --role strings
```

The plugin's own window opens. Pick a program and tweak it, then close the window. The state is saved to `library/patches/`, auditioned, and
from then on any agent can use `patch:halion-sonic-warm-strings`. In the editor, the same flow is on the Track tab ("Pick
sound in plugin window..."). Tag patches well (`strings`, `brass`, `pad`, `drums`, `orchestral`, `synthwave`...), because agents search by tag.
For CC-driven libraries (BBC SO, LABS, most orchestral), add `--dynamics-cc 1` so agents write mod-wheel curves.

Effects work the same way: `vst3:TDR Nova`, `vst3:ValhallaSupermassive`, SSL, Waves (shell plugins are hosted through
pedalboard) or the built-ins (`eq`, `compressor`, `reverb`, `delay`, `chorus`, `saturator`, `width`, `filter`, `bitcrush`,
`gain`, `input`, `gate`, `limiter`, and the [physics and maths inserts](#physics-and-maths-inserts) below). Agents set VST3 parameters by name and display text: `{"Mix": "100 %", "LowCut": "200 Hz"}`. Frequencies in Hz
also land on plugins that show kHz without a unit (SSL's "0.80"), and a value a plugin can't show is reported in the render
warnings instead of quietly snapping to the end of its range.

#### Physics and maths inserts

Seventeen built-in effects (`builtin:<name>`, `src/tunetrack/inserts.py`) for moving, bending and growing sound. The ones
with a `beats`, `every`, `step` or `time` setting are locked to the song: they follow tempo changes, and a loop or a seek lands
where the bar says. Every setting can be automated.

| | Insert | What it does |
|---|---|---|
| Sweeps | `sweep` | A build that lands on the bar: filter, a flange that closes through zero and a speeding gate, then clean on the downbeat |
| | `riser` | Makes the riser itself (noise and a climbing tone), then the boom and the fall; works on an empty bus |
| | `penrose` | A sweep that climbs or sinks for ever (Shepard-Risset staircase); sings or phases |
| Motion | `orbit` | The track flies round your head on a Kepler orbit with real Doppler, distance and head shadow |
| | `strange` | The Lorenz attractor steers filter, pitch and place: never the same twice, always the same render |
| | `euclid` | Euclidean rhythm gate (3 of 8, 5 of 16 ...) through a vactrol that rings shut |
| | `glitch` | Stutter, reverse, tape stop and octave jumps on the grid, in a pattern that repeats |
| | `spiral` | Echoes that each move by the same number of Hz; very short, an endless barber-pole phaser |
| Colour | `throat` | A human vocal tract (twelve lengths of tube) sliding between two vowels |
| | `origami` | Wavefolding with the aliasing integrated away |
| | `shock` | Loud waves steepen into shock fronts, as in a blazing trombone |
| | `prism` | Glass: highs arrive first, lows trail, every hit a falling chirp |
| | `matter` | The track strikes a string, drumhead, metal bar, plate or bell, or anything between |
| | `imprint` | Stamps one track's shape on another (`sidechain`), or moves a track's own formants |
| Space | `tarab` | Sympathetic strings tuned to a chord, with a sitar's buzzing bridge |
| | `fractal` | 128 self-similar echoes that never colour the mix |
| | `amber` | A hall that can hold a chord for ever, with an octave shimmer |

They use no oversampling, FFT or lookahead, so they add no latency. In the engine each costs 0.07 to 0.95 % of one core at
48 kHz (one of each: about 7 %), next to 0.16 % for the built-in reverb.

**EQ engines.** The built-in `eq` (hpf, low shelf, one mid bell, high shelf, lpf) can run on SSL Native Channel Strip 2 or
TDR Nova with the same settings: `project_set(eq_engine="ssl")` (or `"nova"`, `"builtin"`) switches every `builtin:eq` insert
in a project, and `eq:ssl` / `eq:nova` / `eq:builtin` choose for a single insert. The settings are translated and calibrated
against the built-in EQ (Nova matches it within about 0.1 dB; SSL hits the asked gain and frequency but keeps its broad,
console-style curves and 18 dB/oct high-pass). Settings a plugin can't reach are clamped and reported, and when the plugin
isn't installed the built-in EQ runs, with a warning. Set `"eq_engine"` in `library/config.json` to make one the default for
new projects.

**Sidechain.** `fx_add("Bass", "vst3:SSL Native Bus Compressor 2", sidechain="Kick")` keys the compressor from the Kick track's
own sound (before its fader, and even while it's muted, so a silent ghost-kick track works). It works with `builtin:compressor`
and with VST3s that have a sidechain input (SSL Bus Compressor 2, Channel Strip 2, G3 MultiBusComp, LMC+). TuneTrack turns on
the plugin's external sidechain switch ("External S/C" and similar) for you. Waves shells hosted through pedalboard can't be
keyed. Keyed tracks render after their keys, and a change to the key re-renders the tracks it ducks. The editor's Track tab has
a Sidechain picker on each effect.

### Free instruments worth installing

- **BBC Symphony Orchestra Discover** and **Spitfire LABS** (free, Spitfire account + app). Install them, run `tunetrack scan`, then capture
  a patch per instrument/articulation you want agents to use.
- **Surge XT** (free, open source, surge-synthesizer.github.io): a deep synth for electronic music. Capture patches from its preset browser.
- **Dexed** (free FM synth): DX7 sounds.
- **Find by sound**: `tunetrack sounds scan` (or MEASURE in the gear drawer, or `sounds(scan="start")` for an agent) plays every
  pitched sound you have once, silently and in the background, and keeps what it measured: how dark or bright, airy, wide and
  deep it is, how it moves, fades in and rings out, and the notes it reaches. That includes the presets in Surge XT's own
  folders that nobody has imported. Then search in words, `tunetrack sounds find "dark wide slowly moving pad, long tail"`, ask
  for more like one you have, or for a set that keeps out of each other's way. In the drawer: FIND BY SOUND, MORE LIKE THIS,
  and ★ for favourites, which later searches lean towards. The first scan takes about an hour for 3,000 sounds; it can be
  stopped and carried on, and later ones measure only what is new. Other plugins' `.fxp` folders: `preset_dirs` in
  `library/config.json` (`{"<plugin>": ["<folder>"]}`).
- Free **SFZ** libraries: drop them into `library/instruments/` and they're found automatically (`sfz_list`).
  - VSCO 2 Community Edition (CC0 chamber orchestra, github.com/sgossner/VSCO-2-CE)
  - Virtual Playing Orchestra (virtualplaying.com), Sonatina Symphonic Orchestra
  - Salamander Grand Piano and the libraries at sfzinstruments.github.io
  - Versilian Community Sample Library (CC0 percussion, keys and folk instruments)

## The editor

```bash
uv run tunetrack ui
```

### As an app

`uv run tunetrack app` opens the editor in a window of its own (Edge or Chrome in app mode: no tabs or address
bar, on its own profile in `library/app-profile`). The server it starts quits about 90 s after the last window
closes, unless a crew is running or a recording is in progress; a server already started by `tunetrack ui` is
reused and left running. `uv run tunetrack app --shortcut` only adds a "TuneTrack Studio" Start menu shortcut that
launches it without a console window.

The editor has two rooms, switched in the header.

**Studio** is the crew: a rack with one unit per seat (who is in it, what it is working on, its activity), SEAT to
choose an agent app and model or to sit in it yourself, HOLD to pause one seat, OPEN for the seat's tasks, takes
and log. RUN starts the seated agents and BRIEF gives the Producer a new brief; the crew keeps running in the
editor's server until you press STOP. **Needs You** lists what is waiting on you: a handed-in take can be heard
against the session (A/B), accepted, or returned with a reason. The **monitor** shows what every seat does and
says, and you can talk to a seat or to everyone from it.

**Desk** is the arrangement, piano roll and mixer:

- **Arrangement**: drag clips to move (Alt-drag copies), drag the right edge to resize, double-click empty space for a new clip,
  right-click for rename/duplicate/split/mute/delete. Click the ruler to move the playhead, shift-drag it (or drag its top
  strip) to set the loop region, right-click it for markers. Ctrl+wheel zooms; the wheel scrolls the tracks over their
  headers too. Buses sit under the tracks, whatever their order in the project.
- **Whole song** (the strip under the lanes): drag the lit window to move, its edges to zoom, click to go there. FIT (F) shows
  the whole song, and again goes back to where you were.
- **The panel underneath**: drag the rail above it to size it (double-click: the usual height), maximise it (B) or fold it away
  (Shift+B). It follows the track you pick: notes for an instrument, the waveform for a recording.
- **Chord lane** (under the ruler): double-click a bar to write its chord (`Am7`, `F/A`, or roman numerals in the key; several
  in one slot share it), Tab moves to the next slot, drag a chord's right edge to resize it, `Write…` or right-click for a
  whole progression over a section or the loop.
- **Piano roll**: double-click to add or delete, drag to move, drag the edge to resize, drag empty space to box-select,
  arrows to nudge (shift = octave), Ctrl+D duplicates, Delete removes, velocity lane below. Ctrl+wheel zooms in time,
  Ctrl+Shift+wheel in pitch, Shift+F fits the clip.
- **Waveform** (audio clips): click to move the playhead, drag the squares along the top for the fades and the dB readout for
  the clip's volume; Find hits puts markers on the hits, which Q and Slice use. Zooms as the piano roll does.
- **Mixer**: faders, pan, mute/solo at a glance; a strip's summary opens it in the MIX room.
- **MIX room**: the full console. Each strip runs top to bottom the way the sound goes: a screen with its EQ curve and gain
  reduction, input (trim, polarity, high-pass, low-pass), inserts, sends (after or before the fader), output, fader group, pan,
  fader and meter. Drag an insert to another slot to change the order, or onto another strip or the master to move it there
  (Ctrl or Alt: a copy); Alt+Up/Down does it from the keyboard. Click an insert, or a strip's screen, for the CHANNEL page: the
  chain, an EQ graph to drag, dynamics curves with a gain-reduction meter, and every setting as a knob. The centre section has
  VU and phase meters, loudness against the target, eight scenes (A to H) that keep and bring back the whole mix, and the
  control room (monitor level, dim, mono: what you hear, never the render). Right-click a strip to copy its settings to others.
- **Track**: instrument picker, built-in synth/FX parameters, VST3 parameter browser, patch capture, audition.
- **Render report**: loudness, true peak, band balance, per-track levels, warnings, output files.
- **Space** renders the changed tracks and plays (unchanged tracks come from cache). The Loop button loops the loop region.
  With LIVE off, playback is a render and the tag beside the transport says whether it is the current revision; LIVE plays
  the session through the live engine in real time.
- Ctrl+Z / Ctrl+Y undo/redo (shared with the agent's edits).

Everything goes through the same API the agents use, and the editor follows the project and the studio board live, so you
can watch an agent work and take over at any point.

## Rendering and delivery

`render(out="C:/Game/Audio/Music/menu.ogg")` (or Export... in the editor):

- **Loop region set**: tails after the loop end are folded into the loop start, so the file loops seamlessly. The region can sit in the
  middle of a song: whatever starts after the loop end is left out, and automation holds the value it has there. Notes that cross the
  end by up to a bar ring on over the start, and longer ones (a drone) are let go there; audio clips of up to 8 s (a crash) ring on, and
  longer ones are cut there. With an intro before the loop,
  you get an intro+loop file whose loop points are in a `smpl` chunk (WAV) and a `.loop.json` sidecar (samples and seconds:
  Godot `loop_offset`, Unity scheduling, FMOD/Wwise markers).
- Loudness normalised to the project's `target_lufs` (default -16), brick-wall limited to `ceiling_db`.
- `stems=True`: per-track files. `layers=True`: one file per track `layer` for vertical adaptive music. `midi=True`: a type-1
  MIDI file to finish the arrangement in Cubase.
- Formats: wav (16/24/32-bit), ogg, flac, mp3.

## Reviewing a soundtrack and its performances

The Producer can register each accepted cue in a soundtrack catalog. From that cue's project, run
`cue_catalog(action="save", soundtrack="North Road", cue="forest")`. Saving the same ID refreshes it.
Use a shared `theme` for deliberate variations. Existing projects can be registered at any time.

Before writing the next cue, try `cue_catalog(soundtrack="North Road", plan={"tempo": 84, "meter": "6/8",
"palette": ["flute", "strings"]})`. Each match names the shared and differing decisions. Without a plan the
tool measures the current score, including the lead's opening intervals and rhythm, typical spacing between
attacks and changes in their density across the cue. The brief can also supply `form`, `rhythm` and `shape`
labels for comparison with planned cues. Only the available axes count, so read the number compared alongside the similarity.
An audio-only cue supplies project metadata. Use `action="list"` to see registered cues and their signatures.

`phrasing_report(tracks=["Flute"], section="Bridge", compare="session")` shows what changed in a take.
It measures local gaps, overlaps, same-pitch re-attacks, onset timing against a selectable grid, velocity span,
CC11 movement and sustain-pedal presses. Examples give bar and beat. For chords it follows repeated pitches
between consecutive attacks. Drum parts get timing and dynamics measurements. Both tools work through MCP
and `tunetrack call`.

## Listening (the agent's ears)

An agent can't hear, so `listen()` (`tunetrack call listen '{}'`) measures the rendered audio and reports it as text it can act
on. The full report is also saved to `renders/listen.json`.

- **Sections**: loudness, peak, brightness, stereo width, notes per bar, band balance and each track's level per marker section
  (or every `section_bars` bars), plus one loudness value per bar. Warns when neighbouring sections barely differ, or when the
  loop wraps across a big level jump.
- **Masking**: each track's main octave band, how far it sits above or below everything else there, and what covers it. Also
  pairs of tracks that fight for one band (kick vs bass, pad vs lead), with the bars where they do.
- **Verify**: bars that have notes but no sound, and a probe render of every pitch each track uses through its instrument. This
  catches pitches that make no sound or are much quieter (outside the range), patches that sound transposed, slow attacks on
  short notes, and what each drum note really sounds like (kick/snare/hat/cymbal/click, with its level at equal velocity), so a
  wrong drum map or a choked crash shows up. Probe renders are cached like track renders.
- **Reference**: the mix next to every reference track used for the mix (below), or `reference="song.wav"` for one listen: tone
  per octave at equal loudness, loudness range, crest, brightness and width. A bar range is held against the section of the
  reference closest to it in level.

`scope()` is the mixing meter, for the mix, one track or bus, or an audio file (`tunetrack call scope '{"target": "Bass"}'`):
loudness with PSR (how squashed the mix is, and where), stereo and mono safety per octave band, the tilt and bumps of the
spectrum, and the exact frequency of narrow resonances with the track that carries each. A peak that follows a part's notes is
marked as music. It draws one picture: loudness over time, mid/side spectrum and goniometer. `listen()` includes its warnings.
To look yourself, the **OmniScope** button beside a render in the report opens that file in the OmniScope analyser.

`compare(before)` answers the other question: did this version become what was asked for? It renders both and reports what
changed and what did not: notes (rewritten, only played differently, identical), length, loudness, brightness and tone per
octave, each part's level against the whole band, the same per section, and every setting that differs. `before` is another
song, a take, `"session"` or an earlier revision of the same song (`project_info()` shows the current `rev`):

```bash
uv run tunetrack call compare '{"before": "my-song", "project": "my-song-sleepy"}'
```

The drum and pitch readings are heuristics (spectral features, harmonic matching). They're tuned on the built-in synths,
Groove Agent SE, MODO DRUM and HALion, and they only warn on clear mismatches. Your ears still decide.

## The studio: a crew of agents

A project can be worked on by a crew. Each seat is a standing job; who fills it - an agent, an outside app, or
you - can change at any time.

| Seat | Does |
|---|---|
| Producer | Plans from the brief, hands out tasks, auditions what comes back, accepts or returns it |
| Spotting | Reads the picture or the game: cue sheet, hit points, tempo map (picture work only) |
| Composer | Themes, harmony, structure |
| Arranger | Who plays what: voicings, doublings, articulations, dynamics |
| Rhythm | Drums, percussion, bass, feel |
| Sound | Chooses and shapes the instruments |
| Tracking | Recorded audio: passes, comping, placing clips (a person records; an agent can comp and clean) |
| Mix | Balance, EQ, dynamics, space, automation, master |
| Review | Independent ears: listens against the brief and sends located problems back |

```bash
uv run tunetrack crew detect
```
```bash
uv run tunetrack call seat_assign '{"seat": "producer", "kind": "agent", "runner": "codex", "model": "gpt-5.6-luna"}'
```
```bash
uv run tunetrack crew run --brief "A hopeful 16-bar menu theme, piano and strings, loops cleanly"
```

`crew detect` lists the agent apps on this machine (Claude Code, Codex, Kilo) with their models; any of them can
fill any seat, and `kind: "human"` puts you in it. `crew run` starts the seated agents on whatever is ready and
stops when nothing more can happen without you.

- **Takes.** A seat works in a take: a private copy of the project that every tool then edits. Nothing is heard
  until the take is accepted, so several seats work at once. Accepting is a three-way merge by department: a
  Composer's notes and a Mix engineer's fader moves on the same track combine, two takes that changed different
  bars of one clip combine note by note, and two that changed the same bars are a conflict that is reported, not
  guessed. A take that strays outside its seat's department is flagged. Accepting is one undo step. Takes share
  the session's render cache, so auditioning one renders only what it changed.
- **Tasks and talkback.** The Producer splits the brief into tasks with dependencies (`task_add`); seats report
  with `task_update` and talk with `message_send`.
- **Needs You.** `ask_human` puts a decision, an input or a blocker on your list while the rest of the crew
  carries on; your answer goes back to the seat that asked. A handed-in take lands there for audition when no
  Producer agent is seated. An agent that cannot start (not logged in, wrong model) or keeps failing becomes a
  blocker there instead of a lamp that says "working" forever.
- **From another app.** Claude Desktop, Claude Code or Codex connected to the MCP server acts for you by default;
  `seat_join("composer")` makes it that seat, working in takes like any other.
- **Limits you can set.** `--parallel` agents at once, `--max-runs` agent runs before the crew stops and asks.
  Launched agents get only their seat's studio tools: no shell, no file access.

The board lives in `<songs folder>/<name>/studio/` (state, activity log, per-run logs) and takes in
`<songs folder>/<name>/takes/`.

Where this is heading (live engine, rack UI, recording, scoring to picture) and what is built so far:
[docs/STUDIO_PLAN.md](docs/STUDIO_PLAN.md).

## Harmony: the chord track and the score

A project holds one harmonic timeline, the chord track (`chord_track` in `project.json`, covered by undo). Set it per
section, then let the parts follow it:

```python
harmony("i VI III VII", section="Intro")         # roman numerals follow the project key; symbols too: "Am7 F/A G"
harmony("i VI III VII i VI iv V", section="A")   # one chord per bar, or "i:2 iv:2 V7:4"; repeats to fill the section
chords("Pad", section="A", voices=4)             # no progression: follows the chord track
pattern("Bass", pattern="1 - - 1 . 1 5- .", section="A", octave=2)
```

To reharmonise, change the chord track for a range (`harmony("III iv:2 V:2", at="10:1", end="12:1")`) and re-run the
generators there. An explicit `progression` works as before and ignores the chord track. `arrange` moves the chord
track with insert/delete/move and copies it in replace mode. `%` repeats a chord, `N.C.` leaves a gap, `key=` gives a
range its own key.

`score()` (`tunetrack call score '{"section": "A"}'`) is the text view an agent reads alongside `analyze()` and
`listen()`:

```
bar 11
  chord   Gm(iv)            -       A(V)    -
  Melody  G5:q.             F5:e    E5:q    D5
  Harp    G3:e D4           G4 Bb4  D5 Bb4  G4 D4
  Pad     (G3 Bb3 D4 G4):w
  Bass    G2:q.             G2:e    r G2    D2
  ! 11:3-12:1 Pad doesn't follow the chord track (plays Gm where it says A(V)): re-run chords()/pattern() for
    11:3-12:1 without a progression so it follows the chord track, or change the chord track there
```

- **Chords**: the chord on each beat, from the chord track, or inferred from all pitched parts where it has none (`Dm*`).
- **Parts**: each part's notes per bar in TTN, highest part first, columns lined up by beat. Humanized timing and gated
  lengths read as written and `%` repeats the bar before, so a 32-bar, 6-track cue comes to about 2-4k tokens. Drums
  are left out unless named in `tracks`.
- **Harmony warnings**, each with bar:beat and a fix (also in `analyze()` as `harmony_warnings`): lead or bass notes that
  clash with the chord on a strong beat, unless they move on by step; parallel fifths/octaves between bass and lead;
  voice crossings by role; parts that don't follow the chord track. Like `listen()` it only flags clear problems:
  colour tones (9ths, 11ths, 13ths, maj7), passing and neighbour notes, pedal points, slash chords like D/E and long
  octave doublings pass.

## Reference tracks

`reference(file="C:/Music/song.mp3", use=["mix", "form"])` copies a recording into the session and measures it once
(a few seconds). `use` says what to borrow, and the crew is shown only that:

- **mix**: every `listen()` compares with it.
- **form**: where the sound changes, and each section's length, level, brightness and attacks a second. The Producer
  plans from it.
- **groove**: the tempo, with the other readings of the same pulse (half, double, 3:2), and how busy it is.
- **key**: the likeliest keys. A key and its relative (E minor, G major) share their notes, so both are named.
- **chords**: the progression, section by section, for the crew to move to the piece's own key. Optional install:

```
uv sync --inexact --extra chords
```

It adds onnxruntime (about 50 MB); the two small models come with TuneTrack ([whose they are](src/tunetrack/models/README.md))
and run on this computer, with no internet. They also find the beats and bar lines, so the tempo, the beats in a bar and the
section starts get better. Restart TuneTrack after installing: references are then measured again.

Several references are fine, in any genre, each lending something else. On the Brief tab: `ADD A SONG…` or drop a file, then
press the tiles. wav, flac, ogg, mp3 and aiff, up to 20 minutes.

These are estimates, and each says how sure it is. On 29 of our own mixes, with the chord reader: chords right 92% of the time
as major or minor and 80% with their sevenths (the 20 with a chord track); the tempo right in 26; the true key among those named in 26; about seven in ten
section starts within a bar. A chord marked `?` is a guess. Without the chord reader the tempo was right in 24 of 28 and two in
three section starts were found. None of those mixes has vocals, and no commercial recording has been scored. In 6/8 or freely
played music it finds no steady bar, and gives the chords in order without their lengths. It reads no melody, bass line or
instruments, and does not say which sections repeat.

## Music to picture

A video (a cutscene, a trailer, recorded gameplay) can be the picture the music is written to. It needs `ffmpeg` on
PATH. `picture(file="C:/Videos/cutscene.mp4")` copies it into the session and reads it: the cuts, and where its own
sound is loud. `picture_frames(at="cuts")` puts the first frame of every shot on one image. `hits(add=[{"t": 12.4,
"name": "door slams"}])` marks the moments the music must catch; they belong to the picture, so they keep their time
when the tempo changes. `tempo_fit()` lists the steady tempos that put them on beats, `tempo_fit(mode="map")` writes
a tempo map that lands each one exactly, and `render(out="cue.mp4")` exports the video with the music on it.

In the editor the picture is a film strip under the chord track (cuts, hits and how many milliseconds each hit is
from a beat) and a video window that follows the transport. `+ Pic` sets it, double-click the strip or press `H` at
the playhead to mark a hit, `Fit…` chooses the tempo. A screenshot (`picture(file="shot.png", note="...")`) is kept
as a mood reference instead.

## Recording

With the live engine built and LIVE on, the editor records. Choose the interface input on an audio track's header,
press `R` to arm it (`I` monitors the input through the track's effects), then `●`: recording starts at the playhead
after the count-in. With the loop on, each time round is another pass; a new recording over an old one is too.
Passes sit on rows inside the track, the heard one bright: Ctrl+drag along another pass to hear it over that
stretch (`comp(track, start, end, use=<pass>)` for agents); with Shift held too, the tracks recorded together (a drum
kit's mics) follow. Nothing is deleted. `PUNCH` records the loop region only: the count-in bars play the music up
to the punch in, the old pass is silent under the punch, and recording stops by itself after the punch out.
An armed instrument track is played and recorded from any MIDI keyboard that is plugged in (right-click `R` to give
a track one keyboard), or from `KEYS`, a piano on screen that the computer keyboard plays too; the menu beside the
count-in moves recorded notes onto a grid. Click the `LIVE ·` tag to choose the audio device and where to record
from. `record_offset_ms` in `library/config.json` corrects an interface that reports its latency wrong.

## For agents

89 MCP tools (`tunetrack mcp`), the same operations as `tunetrack call <fn> '<json>'` (list them with `tunetrack functions`).
The 22 that only look (`project_info`, `score`, `listen`, `audition`...) say so with `readOnlyHint`, so a client can call them
without asking you. A tool that changes something with one of its arguments, such as `harmony` or `markers`, isn't among them.
The skill (`skill/SKILL.md`) is the composition playbook: understanding the project, forms per cue type, melody/harmony/bass/
arrangement craft, genre palettes, mixing targets, the review loop and delivery per engine.

TTN, the note notation agents write in:

```
D4:q!mf F4 A4:h | (D3 A3 F4):w | r:h C5:e. B4:s A4:q' G4:q> | E4:h~ E4:q r:q
```

`examples/ember_hollow_menu.py` builds a complete intro+loop menu theme with nothing but API calls, its harmony set once
on the chord track.

## Layout

```
src/tunetrack/
  model.py      project/track/clip/note data, tempo map, undo snapshots
  notation.py   TTN parser/formatter         theory.py  keys, modes, chords, roman numerals, voice leading, ranges
  generators.py chords/arps/basslines/drums  edit.py    transpose, quantize, humanize, legato, ...
  synths.py     built-in Faust synths + FX   sfz.py     native SFZ sampler
  plugins.py    VST3 registry + patch library
  worker.py     plugin host subprocess (DawDreamer; pedalboard for shell plugins)
  engine.py     cached parallel track renders, mixing, buses, master, loudness, limiter, loops, stems, MIDI export
  analysis.py   loudness/spectrum/loop-seam/note checks, piano-roll and spectrogram images
  harmony.py    chord track, chord inference, score() text view, harmony check (clashes, parallels, crossings)
  listening.py  listen(): per-section measurements, masking, probe renders that verify each instrument, reference compare
  scope.py      scope(): mixing meters (loudness and PSR, stereo per band, spectrum tilt, resonances)
  compare.py    compare(): what changed between two versions, in the notes, the settings and the sound
  reference.py  reference tracks: measure a recording (mix, sections, tempo, key), what is borrowed from each
  chordbeat.py  beats, bar lines and chords of a recording by two small models (optional: onnxruntime)
  api.py        every operation (shared by MCP, CLI and editor)
  roles.py      the seats: what each is for, what it may change, which tools it gets
  studio.py     the board: seats, tasks, messages, Needs You, activity log
  takes.py      working copies and the three-way merge that accepts them
  crew/         detect.py (installed agent apps + models), runners.py (launch them headless),
                briefs.py (what each seat is told), floor.py (start agents on ready tasks, route takes, handle failures)
  mcp_server.py MCP tools    server.py + web/  editor    cli.py  command line
library/        plugins.json, patches/, instruments/ (SFZ), config.json
projects/<name>/project.json, audio/, renders/, cache/, history/  (gitignored: songs stay local)
```

Songs are kept in `projects/` unless you name another folder: set `"projects_dir"` in `library/config.json`, for example
`"projects_dir": "~/Documents/TuneTrack Songs"`, and start TuneTrack again. Every way of starting it (the desktop app, the
command line, agents through MCP) then uses that folder. Changing it doesn't move the songs you already have.
`TUNETRACK_PROJECTS` in the environment comes before it.

## Limits

- Built-in synths ignore CC (VST3 and SFZ instruments respond to it). Pitch bend moves them two semitones each way,
  except the old `synth:drums`, where a key is a drum. `cc()` points are held until the next one: a ramped bend is
  written finely enough to be heard as a slide.
- Automation (`automation(track, param, points, device=...)`: faders, pans, any setting of a built-in effect or synth, any
  VST3 parameter) moves a VST3 parameter once per audio block (512 samples offline, the interface's buffer live) and a
  built-in setting every 32 samples. Without the live engine built (the DawDreamer fallback), automated device settings
  stay at their static value, and the render says so.
- In the live engine VST3 effects get the tempo map as the host tempo, and the built-in delay keeps its time in beats
  across tempo changes. Some plugins ignore the host tempo (SSL X-Delay did in a test; Waves H-Delay follows it).
- Audio clips follow the tempo when given the tempo they were played at (`bpm`) and transpose by `pitch`, through Rubber
  Band (pedalboard), offline and cached: formants are not kept, and the first stretch at a new ratio in a process spends
  a few seconds measuring Rubber Band's rate error so beats land within about 2 ms.

## Licence

TuneTrack is free software, licensed under the GNU Affero General Public License v3.0 (AGPL-3.0).
See [LICENSE](LICENSE). The engine uses the JUCE framework, which is also available under AGPLv3.

Sample libraries and plugins under `library/` and `engine/third_party/` are not covered by this licence. Each keeps its own
licence, and not every one allows redistribution. Check each licence before shipping a build.
