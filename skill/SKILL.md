---
name: tunetrack
description: Compose, arrange, mix and render game music (menu themes, exploration/battle/boss loops, town and shop themes, stingers, adaptive layers) with the TuneTrack MCP tools. Use whenever the user asks for music, a soundtrack, theme, loop, jingle, stinger or ambience for a game or any project, or mentions TuneTrack.
---

# TuneTrack: game music with the `tunetrack` MCP tools

TuneTrack is the user's own music workstation. You write the music as notes, chords, patterns and CC curves; TuneTrack plays them
through real instruments (the user's VST3 plugins via saved patches, SFZ sample libraries, or built-in Faust synths), mixes,
masters and renders loop-ready files. You can't hear, so you work from music theory, the tool's analysis reports and the
piano-roll image. Every decision should be deliberate. No filler loops, no generic noodling.

If the tools are missing, the MCP server isn't registered: `claude mcp add --scope user tunetrack -- C:\Users\Owner\Documents\TuneTrack\.venv\Scripts\tunetrack-mcp.exe`.

## 1. Understand the project first

Before writing a note, find out what the music is for:
- Read the game project: README, design docs, story/setting text, scene/level names, art style (look at a few images), UI theme
  colours, existing audio folders and file naming, the engine (Godot `project.godot`, Unity `Assets/`, Unreal `.uproject`, web).
- Settle on: **genre/palette, mood (2-3 adjectives), energy, tempo, key/mode, cue type, length, loop form, delivery format and path.**
  If the user gave intent ("dark synthwave menu, 100 bpm") it wins over your inference. Ask only if the project gives no clue.
- Record it: `project_new(name, tempo, key, time_sig, brief={genre, mood, use, form, game, references, notes, length, size}, eq_engine=...)`
  (eq_engine: see section 6). form: "loop" or a full track with an ending; length: seconds or m:ss; size: small (3-5 parts), medium (6-9), full (10-16) or symphonic (16-30+) - a starting
  cast, not a cap: add a part whenever a section needs one.

- **Reference tracks**: when the user names a recording, `reference(file="<path>", use=["mix", "form", "groove", "key", "chords"])` with
  what they want from it (ask if it is unclear; "mix" alone when they say "make it sound like this"). It returns the sections, energy,
  tempo and likely keys to plan from, with how sure each is, and `listen()` compares every mix with the ones used for the mix.
  "chords" gives the progression by section; it needs an optional install, and the reply says how when it is missing.
  Several are fine, in any genre. Borrow the shape and the sound, never the tune.

## 2. Check the instrument library

`status()` lists VST3 instruments, **patches** (a plugin plus a saved sound, with tags), SFZ instruments and built-in synths.
- Acoustic/orchestral parts need real samples: use `patch:<id>` (e.g. HALion, BBC Symphony Orchestra, Spitfire LABS patches)
  or `sfz:<path>`. Built-in synths are excellent for electronic, synthwave, chiptune, ambient and lo-fi, and fine as support layers.
- VST3 instruments like HALion Sonic and Groove Agent load **empty**: without a patch they render silence (render warns you).
  MODO DRUM works without a patch. A MODO kit track is split over the kit's outputs automatically (`split=False` to keep
  one stereo kit): write the notes on the kit track, mix on "<kit> Kick/Snare/Hat/Toms/Cymbals/OH/Room/Perc" into "<kit> Bus".
- Built-in drum kits: `kit:<name>`, one per style (`drum_kits()` lists them; `drum_kits(piece="kick")` lists the kicks). Any
  piece can come from another sound or kit, with its own dials: `track_update("Drums", instrument_params={"snare": "snare-rock",
  "hat": "kit:909", "kick.tune": -2, "all.room": 0.2})`. It comes split like a MODO kit, over "<kit>
  Kick/Snare/Clap/Hat/Toms/Cymbals/Perc" (no OH or Room; its own strip plays nothing). `drum:<sound>` plays one sound across the keys (808 bass lines).
- If the palette the brief needs is missing (for example orchestral strings with no string patch or SFZ), say so plainly and
  offer: (a) the user captures patches (`patch_capture` opens the plugin window; only while they're at the computer), (b) installing
  a free library (README lists some), or (c) a stylised synth version. Don't pass a synth off as an orchestra.
- `sounds("very dark, wide, slowly moving pad, long tail")` finds instruments by how they measured, unimported plugin
  presets included (their `preset:...` id works as an instrument). `like="<id>"` with words for what should differ ("airier");
  `beside=["<bass id>"]` for what it must leave room for; `together=5` for textures that don't mask each other; `plays="C2-G4"`.
  Start here for pads, textures and synth parts, then audition the finalists. When it says sounds are not measured yet,
  offer the user a scan (`sounds(scan="start")`: background, about an hour the first time, then only what is new). `favourite=`
  only when the user says they like a sound; favourites lead later searches.
- `audition("patch:<id>")` checks an instrument makes sound and reports its brightness. `sfz_info` shows range and keyswitches.
- Patches with `dynamics_cc` (1 or 11) get their loudness from that CC, not from velocity: always write `cc()` curves for them.

## 3. Plan the form (before the notes)

**Music to picture** (a cutscene, a trailer, recorded gameplay): spot it before anything else. `picture(file=...)`
reads the video (cuts, where its own sound is loud), `picture_frames(at="cuts")` shows every shot. Mark the few moments
the music must catch with `hits(add=[{"t": 12.4, "name": "door slams"}])`: three to six a minute, not every cut. Then
`tempo_fit()` for the steady tempo that puts them on beats (under about 40 ms reads as on the beat), and
`tempo_fit(mode="map", tempo=..., apply=True)` only when a hard hit still misses. Fit the tempo before writing: notes
keep their bars when it moves. Give every hit something a viewer hears there (a new section, an accent, a chord
change, silence), keep the music thin where `sound.loud` shows dialogue, and deliver with `render(out="cue.mp4")`.

Set `markers()` for sections and `project_set(loop="5:1-21:1")` for the loop region, then put each section's harmony on
the chord track (section 4). Typical forms (check bars against seconds: 16 bars of 4/4 at 100 bpm is only 38 s; 4 minutes is 100 bars). Sections should grow: plan which
parts enter and leave in each section, holding some back so A' and B arrive, rather than every part playing throughout.

| Cue | Length | Form and notes |
|---|---|---|
| Main menu | 45-120 s loop | Optional 2-4 bar intro (played once) then A A' B A'' (often 8 bars each). Memorable motif, medium density, leaves room for UI sounds. |
| Exploration / overworld | 1.5-3 min loop | Long arcs, sparse texture, breathing room, slow harmonic rhythm (1-2 bars per chord). |
| Town / shop | 40-90 s loop | Warm, rhythmic, small ensemble, catchy. |
| Battle | 60-120 s loop | 130-170 bpm, driving ostinato, strong bass, accents and hits, short phrases; B section raises intensity. |
| Boss | 90-180 s loop | Darker mode, heavier low end, a motif that is twisted from the main theme. |
| Victory / defeat stinger | 2-8 s, one-shot | Victory: rising line to a bright major chord + cymbal. Defeat: falling line to a minor or diminished chord, fade. `loop="off"`. |
| Ambience bed | 1-3 min loop | Pads/drones, slow movement, no strong pulse, little melody. |
| Credits | 2-4 min, one-shot | Medley of the game's motifs. |
| Lo-fi / chill beat | 1-3 min loop | A 2-4 bar progression; interest from layers entering and dropping, a variation every 8 bars, a breakdown. |
| Theme tune / main title | 1-2.5 min, one-shot or loop | Intro that sets the world, theme stated, contrasting middle, theme back bigger (new key, fuller scoring), a real ending. |
| Song | 2.5-5 min, one-shot | Intro, verse, pre-chorus, chorus, verse 2 with more, bridge, final choruses that lift, outro or written ending. |
| Concert / film / symphonic piece | 3-8 min, through-composed | Two or more themes, development, modulations, tempo/metre/texture changes, quiet passages against full tutti, an earned climax, a resolved ending. |

These are starting points, not limits: the user's length, form and ambition win. A 4-minute piece is 4 minutes of written music, not a short loop repeated.

Loop rules: the loop is a whole number of bars; its last bar must lead back into its first (dominant, or a pickup into the first
melody note). Don't let notes cross the loop end unless you want them to. Release and reverb tails are folded into the loop start
automatically by `render(loop="auto")`.

Adaptive music: put every layer in the same key, tempo and length, tag tracks with `layer` (`base`, `tension`, `combat`), and
render with `layers=True` for vertically layered stems that the game crossfades. Make the full mix work first, and make each
layer a complete musical thought by itself.

## 4. Write the music

Order: **motif, then harmony on the chord track, bass, melody phrases, counterline and inner parts, rhythm section,
dynamics, then variation.**

Chord track first
- Set the harmony once per section before writing parts: `harmony("i VI III VII i VI iv V", section="A")`. Roman numerals
  follow the project key; symbols work too (`"Am7 F/A G"`). One chord per bar, or `:beats` per chord (`"i:2 iv:2 V7:4"`);
  with `section` or `end` the progression repeats to fill the range. `harmony()` with no progression reads it back.
- Then generate the parts that follow it, without passing a progression: `chords("Pad", section="A")`,
  `pattern("Bass", pattern="1 - - 1 . 1 5- .", section="A", octave=2)`, `pattern("Harp", pattern="1 5 8 10", section="B")`.
  Write melodies against it with `write()`; `score()` checks them against it.
- Reharmonise by editing the chord track for a range (`harmony("III iv:2 V:2", at="10:1", end="12:1")`) and re-running
  the generators for that range (`chords("Pad", at="10:1", end="12:1", ...)` with the same settings as before). `score()`
  flags any part you forgot as "doesn't follow the chord track". A modulation: `harmony(..., key="F major")` for that range.

Melody
- Build from a 1-2 bar motif with a recognisable rhythm and contour. Develop it with repetition, sequence (moved up a step),
  inversion, rhythmic augmentation. Structure phrases as question (ends open, on 2 or 5) and answer (ends on 1).
- One clear climax per section (highest note, strongest beat). Stepwise motion with occasional leaps; resolve leaps by step in the
  opposite direction. Keep it singable (about an octave and a fifth) unless it's an instrumental showpiece.
- Leave space: rests and long notes give phrases shape and room to breathe. Not every beat needs a note.
- Chord tones on strong beats; passing and neighbour tones on weak beats. Long notes on dissonances are deliberate choices.

Harmony
- `chords()` voice-leads for you (following the chord track). Choose progressions that serve the mood. Vary harmonic rhythm: 1 chord per bar, faster at cadences.
- Useful moves: minor i-VI-III-VII (epic/heroic), i-iv-VII-III (nostalgic), I-V-vi-IV (bright), ii-V-I and IVmaj7-iii7-vi7
  (jazzy/cozy), bVI-bVII-I (triumphant), Lydian I-II (wonder/magic), Phrygian i-bII (menace), Dorian i-IV (adventurous, folk),
  chromatic mediants (bIII, bVI major in major key) for cinematic colour, pedal points under changing chords for tension.
- End sections with real cadences (V-i, iv-V, bVI-bVII-I). Secondary dominants (`V/V`, `V7/vi`) add forward motion.

Bass
- Roots on strong beats, fifths and approach notes (step or leading tone) into chord changes. Give it a rhythm that locks with the
  kick. Keep it below C3 and alone in its register.

Arrangement
- Registers: bass below C3, harmony C3-C5, melody above or clearly separated from the accompaniment. Intervals smaller than a fifth
  below C3 sound muddy (analyze flags this).
- One focal element at a time; counterlines answer in the melody's rests (call and response).
- Build sections by adding and removing layers. B should contrast A: different register, density, rhythm or harmonic colour.
- Orchestral: melody in violins (doubled by flute an octave up or horn an octave down for warmth), harmony in violas/cellos/horns,
  bass in basses/cellos. Horns sound best in fifths and octaves in their mid register; trumpets for fanfare peaks; timpani on roots
  and fifths at phrase ends. Use `role` on tracks so range checks apply. `theory(range="horn")`.
- Theory reference: for a technique you are unsure of (cadence types, modulation, voice leading, augmented sixths, form,
  textures) read one section, `knowledge("cadences#half")` or `knowledge(find="pivot chord")`; `knowledge()` lists the
  topics. Never read every note up front. Numerals also take It+6/Fr+6/Ger+6, N6 and figures (I64, V65, V42).
- Drums: a groove with variation every 4 bars and a fill into section changes (the last beat or two of bar 8). Crash on the downbeat
  of new sections. Ghost notes (`o`) and swing add life.

Dynamics and feel
- Shape every phrase: `notes_edit(op="velocity", ramp_from, ramp_to)` for crescendos, accents with `>`.
- CC-controlled orchestral patches: `cc(track, 1, start, end, 40, 100, shape="swell")` on long notes, and base levels per section.
- `notes_edit(op="humanize", timing_ms=5-15, velocity=4-8)` for acoustic parts. Keep chiptune and tight electronic parts on the grid.
- Staccato (`'`) and legato (`notes_edit(op="legato")`) change character a lot. Use them on purpose.

Reuse without copy-paste monotony: `arrange(op="copy")` a section, then vary the copy (new counterline, octave shift,
reharmonised cadence, drums opened up).

## 5. Genre palettes (built-in synth names in brackets; prefer real patches when the genre is acoustic)

| Genre | Tempo | Modes / harmony | Palette and rhythm |
|---|---|---|---|
| Orchestral fantasy / adventure | 80-120 | Major/Dorian/Lydian, i-VI-III-VII | Strings, horns, woodwinds, harp arps, timpani; [pluck], [bell] for colour |
| Epic / battle | 130-170 | Minor, Phrygian, i-bVI-bVII | String ostinato in 8ths/16ths, brass stabs, taiko/toms, choir pads; [brass_synth], [reese_bass] hybrid |
| Cozy / village / farming | 85-110 | Major, add9 and maj7 chords | Nylon/pluck, e-piano, mallets, light shaker; [nylon_pluck], [epiano], [mallet] |
| Synthwave / retro | 90-118 | Minor (Aeolian/Dorian) | [supersaw] pads, [analog_bass] 8th-note bass, [lead], gated snare, big reverb |
| Chiptune (NES-style) | 120-180 | Major or minor, fast arps for chords | Exactly 2 [chip_pulse]/[chip_square] voices, 1 [chip_triangle] bass, [chip_noise] drums; no reverb or a tiny one; quantized |
| Horror / tension | 50-80 or no pulse | Chromatic clusters, tritones, pedal | [dark_pad] drones, sparse high [bell] notes, low pulses, silence as a tool |
| Ambient / space | 60-90 | Lydian, sus chords, slow changes | [pad], [dark_pad], [bell], long reverb sends, slow volume automation |
| Lo-fi / chill | 70-90, swing | ii7-V7-Imaj7, m9 chords | [epiano], soft drums with swing 0.3-0.5, [saturator] and [filter] on the master |
| Action / EDM | 120-150 | Minor, four-on-the-floor | `kit:warehouse`, `kit:festival`, `kit:dnb`..., [reese_bass]/[analog_bass], [saw_pluck] arps, [supersaw] leads, bass and pads ducked from the kick (sidechain) |
| Puzzle / casual | 100-130 | Major, playful chromatic passing tones | [mallet], [pluck], pizzicato patches, staccato bass |
| Rock | 100-160 | Mixolydian, minor pentatonic, power chords | Sampled kit, bass locked to the kick, doubled rhythm guitars, a lead line; humanised |
| Metal | 90-220 | Minor, Phrygian, power chords | Double kick, palm-muted chugs doubled by the bass, harmonised leads; quantised tight |
| Jazz | 55-200+, swing | ii-V-I, 7ths and extensions | Upright bass walking, ride and brushes, rootless piano comping, sax or trumpet |
| Hip hop | 85-95 swung, or 130-150 half-time | 2-4 chord minor loops | Hard kick and snare, 808 or [sub_bass] with drive, one loop, trap hat rolls |
| Celtic / medieval | Reels 100-120, jigs 6/8 | Dorian, Mixolydian, drones | Fiddle, whistle, harp, bodhran; AABB dance tunes with ornaments; no kit |
| Western / country | 60-100 (spaghetti), 90-140 (country) | Andalusian minor, or I-IV-V | Twangy guitar, whistle, trumpet, gallop on toms; or boom-chick guitar, banjo, fiddle |
| East Asian | Free to 170 | In, yo, Chinese pentatonic | Koto or guzheng, shakuhachi or erhu, taiko; bends, space, heterophony |
| Funk / soul / disco | 95-128 | Dominant 9 vamps, ii-V | Interlocking 16ths, slap bass, clav, choppy guitar, horn stabs; disco four on the floor |
| Pop | 90-128 | I-V-vi-IV, a climbing pre-chorus | Lean modern production, hook-first topline, every section adds something |
| Latin | 85-210 by style | Montunos, Andalusian cadence, minor loops | Clave first, congas, timbales, tumbao bass, piano montuno, horns; or tango, reggaeton, flamenco |
| Reggae / ska / dub | 65-140 | 2-4 chord riddims | One drop, off-beat skank and organ bubble, the bass as the melody, dub delays and drop-outs |
| Blues | 50-180 | 12-bar dominant 7ths, blue notes | Shuffle swing, call and response, bends, turnarounds, harmonica, piano or guitar |
| Anime / J-pop / JRPG | 120-190 (endings 70-110) | Royal road IV-V-iii-vi, 2 chords a bar, key lifts | A-B-sabi form, busy melodic bass, kime hits, strings or synths on a rock or pop band |

## 6. Mix and master

- Gain staging: start tracks around -6 to -12 dB; the melody sits on top and the pads below it. Render reports per-track levels.
- Start with `balance()`: it renders, measures how loud each part is where it plays, and sets every fader at once, by role
  (lead in front, bass and drums just under, pads behind) or where you say: `balance({"Bass": -5, "Bell": "far"})`, in dB
  against the lead. Volume automation keeps its shape, and the old mix is stored as a scene first. `rest="keep"` moves only the
  parts you name, `section="B"` measures there, `apply=False` only reports. It is a rough mix: judge the result with `listen()`.
- Add a shared reverb on a bus (`track_add("Reverb", kind="bus", fx=["builtin:reverb"])` or a VST3 such as ValhallaSupermassive with
  Mix at 100%), and send to it per track. Drier for fast or busy music, wetter for ambient.
- High-pass everything that isn't bass or kick (`builtin:eq` hpf 100-200 Hz), cut 250-500 Hz on pads if the report says muddy.
- EQ engine: `builtin:eq` runs on the project's `eq_engine` (`project_info` shows it; `status()` lists `eq_engines` and
  whether each is installed). Same params on every engine: hpf, low_freq/low_gain (shelf), mid_freq/mid_gain/mid_q (bell),
  high_freq/high_gain (shelf), lpf. When the SSL and Nova plugins are installed, set it in `project_new(eq_engine=...)`:
  - `"nova"` (TDR Nova): clean, matches the built-in curves, wide ranges. The default choice for orchestral, ambient,
    cozy, chiptune and anything needing surgical cuts.
  - `"ssl"` (SSL Native Channel Strip 2): console colour. Its bells are broad (about 3.5 octaves even at mid_q 1+), its
    high-pass is 18 dB/oct and its high shelf can't turn over above ~6 kHz. Good for rock, synthwave, action/EDM and hybrid
    drums, bass, brass and guitars; poor for narrow mud cuts.
  - Mix them per insert: `fx=["eq:ssl"]` on drums/bass, `"eq:nova"` on pads for a narrow 300 Hz cut. `fx_add` "notes" list
    settings the plugin couldn't reach (clamped); act on them.
  - For things the simple params don't cover, insert the plugin itself: Nova's dynamic EQ (a band that only cuts when
    the build-up happens, the best fix for `listen()` masking warnings): `vst3:TDR Nova` with `{"EQ Auto Gain": "Off",
    "Band 2 Frequency": "350", "Band 2 Q": "1.40", "Band 2 Gain": "0.0", "Band 2 Dyn": "On", "Band 2 Threshold":
    "-30.0", "Band 2 Ratio": "2.0"}`. Gain stays a static cut/boost (0 = none while it's quiet); the dynamic cut grows
    as the band rises above Threshold (measured: -8 dB on a loud pad, 0 on a quiet one; Ratio 4 = -11 dB). The SSL
    strip's E/G types and its compressor/gate are also available that way. Keep Nova's "EQ Auto Gain" Off, or render
    levels stop meaning anything.
- Pan for width (guitars apart, hats slightly off-centre). Keep bass and kick centred.
- BBC Symphony Orchestra tracks stay at pan 0, no pan automation: each instrument is recorded in its seat, and a mixer
  pan pushes it further. If the mix leans to one side, fix it with levels or the other parts.
- A split MODO kit is a miked kit: "Drums Kick/Snare/Hat/Toms/Cymbals/OH/Room/Perc" all into "Drums Bus".
  - Balance OH and Room first, then the close mics under them. Leave pans at 0 (MODO places the pieces).
  - Inserts: Kick hpf 30-40, dip 300-500 (mid bell), click on the high shelf at 3-5 kHz, compressor attack 0.02-0.03. Snare hpf 80-100, body
    150-250, crack 4-6 kHz, ratio 3-4. Hat/Cymbals hpf 300-500. Toms hpf 60-80, dip 400. OH hpf 150-250, little
    compression. Room squashed for energy (ratio 8+, fast attack).
  - Sends: reverb from Snare, Toms, Perc (a touch of OH in sparse music); none from Kick, Hat, Cymbals, Room. Parallel
    punch: a "Drums Crush" bus with a heavy compressor, fed by sends from Kick, Snare and Room, output into "Drums Bus".
  - Glue compressor and final EQ on "Drums Bus". Duck the bass from "Drums Kick" (a key on "Drums" goes there
    itself). Put nothing on "Drums": it carries only MODO's FX returns.
- Movement and transitions: `builtin:` inserts locked to the bar (settings and defaults in `synths_list`). One or two per
  song, on a part or a bus, not on everything; automate `mix` or `amount` to bring them in for a section.
  - Build into a drop or chorus: `riser` on an empty bus and `sweep` on the drums or synth bus, both `every` = section length,
    `beats` 8-16, `offset` when the landing isn't a multiple of `every`. EDM: `roll` 1. Rock, pop, orchestral: `roll` 0, `jet` 0.2.
  - Endless rise (tension, horror, boss): `penrose` on a pad, `beats` 16, `dir` 1; `depth` -30 for a gentle phaser (funk, dub).
  - Pads and drones: `strange` (`speed` 0.1-0.6), `orbit` (`beats` 16, `size` 3-8); `amber` with `hold` automated 0 to 1 on a
    chord, and back to 0 by the end (a held hall never fades). Ambient, space: `fractal` 0.618.
  - Rhythm from a held chord: `euclid` 3/8, 5/8, 5/16, 7/16 (Latin, techno, synthwave). Hip hop, IDM, chiptune: `glitch` on a copy or fill.
  - Dub: `spiral` `shift` 3-20, `time` 0.75. Metal, horror, sci-fi: `spiral` `shift` 80-400, `matter` 2-4 tuned to the key, `prism` on snare or toms.
  - Leads and basses: `throat` (talkbox funk, wub bass with `beats` 0.5-1), `origami` (growl bass), `shock` (brass, guitars, 808s).
  - Drums through a pad, or a voice through a synth: `fx_add("Pad", "builtin:imprint", sidechain="Drums")`.
  - Folk, Indian, medieval, anime: `tarab` with `note` on the tonic, `chord` 1 minor, 2 major, 0 when the harmony moves.
- Loudness: the master is normalised to `target_lufs` (default -16). Background/menu cues often sit at -18 to -20; battle at -14 to -16.
- The user's VST3 effects (SSL, TDR Nova, Waves, Valhalla) can go on tracks, buses or the master via `fx_add`; set parameters by name
  with display text (`{"Mix": "100 %", "LowCut": "200 Hz"}`). Some start neutral and do nothing until you set them (SSL X-Comp's
  threshold starts at +12 dB, Vocalstrip 2's modules start off): check `plugin_params` and set them.
- Effect order matters: `fx_move("Bass", 2, 0)` puts the third effect first, `to_track="Drums"` (or `"master"`) moves it there,
  `copy=True` leaves the original. Before trying a different balance, `mix_scene("save", "A")` keeps the whole mix (levels, pans,
  effects, sends, mutes); `mix_scene("recall", "A")` brings it back. A send with `"pre": True` keeps its level when the fader moves.
- Sidechain ducking (kick pumping the bass or pads, or the music dipping under a stinger): `fx_add("Bass", <compressor>,
  sidechain="Kick")`. The key is the Kick track's own sound before its fader, and it keys even when the Kick is muted. A muted
  ghost-kick track with short notes (or a kit with `"kick.decay": 0.3`) gives a clean pump without changing the drums.
  Compressors: `builtin:compressor` (e.g. threshold -30, ratio 8, attack 0.002, release 0.12, makeup 0), or VST3s with a sidechain
  input: SSL Native Bus Compressor 2 (Threshold "-20.0", Ratio "10:1", Attack "0.1", Release "0.1"), SSL Native Channel
  Strip 2, SSL G3 MultiBusComp (one band, e.g. only the lows), SSL LMC+. TuneTrack switches the plugin's external sidechain
  switch on for you (see `notes`); on G3, set only the band you want (`{"Low Ext S/C": "On"}`). Waves plugins can't be keyed.
  A key that rings through the whole beat keeps the compressor clamped (flat, not pumping): use a short key. The render
  report lists every connection under `sidechains`, and the keyed track's level in it drops by about the average ducking.
  `fx_update(..., sidechain="")` disconnects and switches the plugin back.

## 7. Review loop (always)

1. `score(section="A")` (or `start`/`end`) per section: the chord on each beat and every part's notes in TTN, bar by bar, lined
   up by beat so you can see what sounds together. Read it like a score: does the bass land on roots or chosen inversions, does
   the melody sit on chord tones at strong beats, do counterlines answer in the gaps? Fix every `!` line or decide it's
   deliberate: clashes on strong beats (the fix names chord tones to use), parallel 5ths/8ves between bass and lead, voice
   crossings, parts that don't follow the chord track (re-run that generator for the range). `Dm*` marks a chord inferred
   from the notes where the chord track has none.
   `notes_read(track)` shows a clip's TTN with velocities. `analyze()` gives key/range/overlap/mud checks, the same
   `harmony_warnings` and a piano-roll PNG. **Read the PNG** to check the form, density and register spread.
2. `render()`. Act on every warning: silent track (no patch loaded), mud, dull or harsh top end, peaks, limiter working hard, loop
   seam. Unchanged tracks are cached, so iterate freely.
   For cues in the same game, use `cue_catalog(soundtrack=..., plan={...})` before writing and check again
   without a plan after arranging. Save accepted cues with `action="save"`; reuse a theme for variations.
   For stiff MIDI parts, `phrasing_report(tracks=[...], section=...)` locates gaps, overlaps and repeated attacks.
   From a take, add `compare="session"` for changes against the accepted arrangement.
3. `listen()`: your ears. It measures the rendered audio, not the notes, and catches what the notes can't show you:
   - `energy_arc`, `sections`, `bar_lufs`: does each section do what the form says? B should differ from A in level, brightness,
     density or who leads (`tracks_db`, `most_present`); builds rise bar by bar; the loop's last bar flows into its first.
   - `masking`: each track's `vs_rest_db` in its main band. Keep the lead at 0 or above. Parts under about -10 are barely heard:
     raise them, EQ-dip the `covered_by` track there, move register, or cut them. `pairs` are parts fighting for one band
     (kick vs bass at 63 Hz: let one own the lows, or duck the bass on the hits with a sidechain compressor keyed by the kick).
   - `verify`: probe renders of every pitch each part uses. They show silent or much quieter pitches (outside the instrument's
     range), parts that sound transposed, slow attacks on short notes, bars with notes but no sound (CC at 0?), and `drum_notes`:
     what each drum note really sounds like and how loud it is at equal velocity. Trust these over patch names and descriptions.
   Fix, re-render, listen again until every warning is fixed or deliberate. The first run probe-renders each instrument (seconds
   per plugin track, cached after). `reference()` recordings used for the mix are compared here: tone per octave at equal loudness.
   `score()` tells you what the notes do, `listen()` what the audio does: a part can be right in the score and buried in the mix,
   or loud and clear but off the chord. Use both.
   `scope()` is the mixing meter (the user's OmniScope analyser, measured on the render): PSR shows a squashed mix and where,
   correlation/width/mono loss per band catch phase trouble, wide bass and lopsided panning, the spectrum tilt and bumps say
   which band sticks out, and `resonances` give the exact Hz (and note) of narrow peaks. Run `scope(target="<track>")` before
   EQing a part and cut what it names; on the mix each resonance names the `track` carrying it. A peak marked `music` comes
   and goes with that part's notes (a harmonic, or a bell's or synth's own partial): its timbre, not a fault. Its `png` shows loudness over time,
   the mid/side spectrum and a goniometer. listen() already includes its warnings for the whole mix.
   A relative request ("darker", "softer drums", "same tune, slower") is checked with `compare(before)`: `before` is the original
   song, or the `rev` that `project_info()` showed before you started. "About the same" on what was meant to change means it did
   not change enough, whatever the settings say.
4. Tell the user what you made and how it's built (form, key, tempo, instruments, the motif), give the file path, and offer
   `play()` or the editor (`ui_open()`) so they can listen. Their ears are the final judge, so ask what to change.

## 8. Deliver

`render(out="<game>/<audio dir>/<name>.<ogg|wav>", loop="auto")`, matching the project's folders and naming.
- Godot: `.ogg`. Set Loop in the import dock; for intro+loop use `loop_offset` = `loop_start_sec` from the `.loop.json`.
- Unity: `.ogg` or `.wav`. Loop flag on the AudioSource; intro+loop via two clips or scheduled playback using `.loop.json`.
- Unreal: 16-bit 48 kHz `.wav` (`bits=16`); the WAV carries a `smpl` loop chunk.
- Web: `.ogg` plus `.mp3`.
Use `stems=True` / `layers=True` for adaptive systems and `midi=True` to hand the arrangement to a DAW (Cubase).

## TTN notation (for `write`)

```
D4:q!mf F4 A4:h | (D3 A3 F4):w | r:h C5:e. B4:s A4:q' G4:q> | E4:h~ E4:q r:q
```
Pitch `C4` = middle C (MIDI 60), `F#3`, `Bb5`, or `r` for a rest. Chords `(C4 E4 G4)`.
Durations `w h q e s t` (whole down to 32nd), dotted `q.`, triplet `e3`, beats `1.5` or `3/2`, sums `h+e`; sticky until changed.
Velocity `!pp !p !mp !mf !f !ff` or `!0-127`, sticky. `'` staccato, `>` accent, `~` tie to the next same pitch.
`|` bar line, checked against the time signature (mismatches come back as warnings, so fix them).
`@6.5` moves the cursor to beat 6.5 of the written span, for a second voice in one call. Or use `mode="merge"`.

Pattern tokens (for `pattern`): chord degrees `1 3 5 7 9`, `8 10 12` an octave up, `5-`/`3+` octave shifts, `b7`/`#4` altered degrees above the root, `.` rest,
`-` hold, `1>` accent. Example basses: `"1 - - 1 . 1 5- ."` (pop), `"1 . 1 . 1 . 1 ."` (8ths, synthwave), `"1 - 5- - 8 - 5- -"`
(walking feel). Arps: `"1 5 8 10 12 10 8 5"`, `"1 3 5 8"` with rate 0.25 for 16ths.
