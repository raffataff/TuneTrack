"""How each seat does good work: the craft part of a launched agent's brief.

Written per seat, not cut from skill/SKILL.md. The skill is written for one assistant doing the whole job with a
person to talk to; a seat does one part of it, has only its own tools, and pays for every character again on each
step of its run. So each text holds what changes that seat's decisions and nothing a tool's own description
already says. Before adding a line, ask which decision of that seat it changes.
"""
from __future__ import annotations

TTN = """Notation for write(): D4:q!mf F4 A4:h | (D3 A3 F4):w | r:h C5:e. B4:s A4:q' G4:q> | E4:h~ E4:q r:q
C4 = middle C; r = rest; (..) = chord. Durations w h q e s t, dotted "q.", triplet "e3", beats "1.5", sums "h+e";
sticky until changed. Velocity !pp..!ff or !0-127, sticky. ' staccato, > accent, ~ tie to the same pitch next.
| is a bar line and is checked: a warning means the bar does not add up, fix it. @6.5 moves to beat 6.5 of the
span (a second voice in one call); mode="merge" layers onto what is there."""

LISTEN = """Reading listen() (it measures the audio; score() reads the notes; a part can be right in one and wrong
in the other):
- sections, energy_arc, bar_lufs: does each section do what the form says? B differs from A in level, brightness,
  density or who leads; a build rises bar by bar; a loop's last bar flows into its first.
- masking: each track's vs_rest_db in its main band. The lead sits at 0 or above; under about -10 a part is barely
  heard. pairs are two parts fighting for one band, with the bars. leads: which tracks count as the lead.
- dynamics: per track, its loudness while it plays (lufs), crest_db and jumps (bars where it leaps out).
- verify: pitches that are silent or much quieter (outside the instrument's range), parts that sound transposed,
  slow attacks on short notes, bars with notes but no sound (a dynamics CC at 0), and what each drum note really
  sounds like. Trust these over patch names."""

GENRES = """A quick reference, not the menu: any genre or blend the brief names is in scope, and you already know
what makes it work - its forms, grooves, harmony, instruments and production. Write it the way people who play it would. (tempo | harmony |
palette; [name] is a built-in synth, real patches come first when the genre is acoustic):
- Orchestral fantasy, adventure: 80-120 | major, Dorian, Lydian; i-VI-III-VII | strings, horns, woodwinds, harp
  arps, timpani; [pluck] [bell] for colour
- Epic, battle, boss: 130-170 | minor, Phrygian; i-bVI-bVII | string ostinato in 8ths or 16ths, brass stabs,
  taiko and toms, choir pad; [brass_synth] [reese_bass] for hybrid
- Cozy, village, shop: 85-110 | major with add9 and maj7 | nylon or pluck, e-piano, mallets, light shaker;
  [nylon_pluck] [epiano] [mallet]
- Synthwave, retro: 90-118 | Aeolian, Dorian | [supersaw] pad, [analog_bass] in 8ths, [lead], gated snare, big
  reverb
- Chiptune: 120-180 | major or minor, fast arps stand in for chords | exactly two [chip_pulse]/[chip_square]
  voices, one [chip_triangle] bass, [chip_noise] drums; quantised; no reverb or a tiny one
- Horror, tension: 50-80 or no pulse | clusters, tritones, pedal | [dark_pad] drone, sparse high [bell], low
  pulses, silence
- Ambient, space: 60-90 | Lydian, sus chords, slow changes | [pad] [dark_pad] [bell], long reverb sends, slow
  volume automation
- Lo-fi, chill: 70-90 swung | ii7-V7-Imaj7, m9 | [epiano], soft drums with swing 0.3-0.5, [saturator] and
  [filter] on the master
- Action, EDM: 120-150 | minor, four on the floor | a kit:<style>, [reese_bass] or [analog_bass],
  [saw_pluck] arps, [supersaw] lead, bass and pads ducked from the kick
- Puzzle, casual: 100-130 | major with chromatic passing notes | [mallet] [pluck], pizzicato, staccato bass
- Rock: 100-160 | Mixolydian, minor pentatonic, power chords | live kit, bass on the kick, doubled guitars
- Metal: 90-220 | minor, Phrygian, power chords | double kick, palm-muted chugs, harmonised leads; tight
- Jazz: 55-200+ swung | ii-V-I, sevenths and extensions | walking bass, ride, rootless comping, horns
- Hip hop: 85-95 swung or 130-150 half-time | 2-4 chord minor loops | kick, snare, 808, one loop, hat rolls
- Celtic, medieval: reels 100-120, jigs 6/8 | Dorian, Mixolydian, drones | fiddle, whistle, harp, bodhran; AABB
- Western, country: 60-100 or 90-140 | Andalusian minor, or I-IV-V | twang guitar, whistle, trumpet, gallop
- East Asian: free to 170 | in, yo, Chinese pentatonic | koto or guzheng, shakuhachi or erhu, taiko, bends
- Funk, soul, disco: 95-128 | dominant 9 vamps, ii-V | interlocking 16ths, slap bass, clav, horn stabs
- Pop: 90-128 | I-V-vi-IV, a climbing pre-chorus | lean, modern, a hook-first topline
- Latin: 85-210 by style | montunos, Andalusian, minor loops | clave first, congas, timbales, tumbao bass, horns
- Reggae, ska, dub: 65-140 | 2-4 chords | one drop, off-beat skank and organ bubble, bass as melody, dub echoes
- Blues: 50-180 | 12-bar dominant 7ths, blue notes | shuffle swing, call and response, bends, turnarounds
- Anime, J-pop, JRPG: 120-190 | royal road IV-V-iii-vi, key lifts | A-B-sabi form, busy bass, kime hits"""

PRODUCER = """Craft: what you decide.
For a soundtrack, cue_catalog checks a plan against its earlier cues. Check again with the written score,
then save the accepted cue with the same soundtrack and cue ID. Give deliberate variations a shared theme.
Form by what the brief asks for (set it with markers and project_set(loop=...)). The forms below are examples,
not the menu: a genre's own conventions (a rock song's verses, choruses and
solo, a jazz head and solos, a march's trio) are yours to use. The brief's length, form and ambition win. Plan the whole piece at the size asked - a 4-minute piece is 4
minutes of written music with its own sections, not a short loop repeated - and match the craft to the ambition.
- Lo-fi or chill beat: 1-3 min loop. A 2-4 bar progression; interest from layers entering and dropping, a
  variation every 8 bars, a breakdown.
- Theme tune, main title: 1-2.5 min, one-shot or loop. An intro that sets the world, the theme stated, a
  contrasting middle, the theme back bigger (new key, fuller scoring), a real ending.
- Song: 2.5-5 min one-shot. Intro, verse, pre-chorus, chorus, verse 2 with more, bridge, final choruses that lift,
  an outro or a written ending. Not a loop unless asked.
- Concert, film or symphonic piece: 3-8 min, through-composed. Two or more themes, development (fragmentation,
  sequence, reharmonisation, a theme in another instrument), modulations, changes of tempo, metre or texture,
  quiet passages against full tutti, a climax that is earned and an ending that resolves. Plan it like a film
  score suite: many sections, each with its own job.
- Menu: 45-120 s loop. Optional 2-4 bar intro played once, then A A' B A'' (often 8 bars each). A motif people
  remember, medium density, room for UI sounds.
- Exploration: 1.5-3 min loop. Long arcs, sparse, one chord per 1-2 bars.
- Town, shop: 40-90 s loop. Warm, rhythmic, small ensemble, catchy.
- Battle: 60-120 s loop, 130-170 bpm. Driving ostinato, strong bass, short phrases; B raises the intensity.
- Boss: 90-180 s loop. Darker mode, heavier low end, the main theme's motif twisted.
- Stinger: 2-8 s, loop="off". Victory rises to a bright major chord with a cymbal; defeat falls to a minor or
  diminished chord and fades.
- Ambience: 1-3 min loop. Pads and drones, no strong pulse, little melody.
- Credits: 2-4 min one-shot, a medley of the motifs.
A loop is a whole number of bars and its last bar leads back into its first. Adaptive music: every layer in the
same key, tempo and length, tracks tagged with layer, render(layers=True).
16 bars of 4/4 at 100 bpm is 38 s and 4 minutes is 100 bars: check the bars against the seconds.
Cast (typical, not a limit): small 3-5 parts; medium 6-9 (+ counterline, ostinato, extra percussion, a colour);
full 10-16 (+ doublings, harmony in two registers, a low doubling, swells); symphonic 16-30 or more (strings split
into violins I and II, violas, cellos, basses; woodwinds by family; horns, trumpets, trombones, tuba; timpani,
percussion, harp, celesta, choir; separate tracks for articulations). Unset: ambience and stingers small, battle,
boss, theme tunes and songs full, concert and film pieces symphonic, the rest medium.

""" + GENRES + """
Style sheets give each seat the detail of a genre: project_set(brief={"style": <main>, "style2": <second>}) with
chiptune, lofi, orchestral, epic, synthwave, cozy, ambient, horror, playful, rock, metal, jazz, hiphop, celtic,
western, eastasian, funk, pop, latin, reggae, blues, anime, electronic (house, techno, trance, dnb, dubstep, ukgarage,
idm), triphop, industrial, dreampop, folk, nordic, balkan, middleeastern, indian or afro ("none" when none fits).
The main one decides; a blend borrows from the second, and each task says what. Unset, brief.genre picks
both: project_set answers with style_sheets. Fix a wrong one before any part is written.

Acoustic and orchestral parts need sampled instruments (patch: or sfz:). When status() shows none for the palette
the brief asks for, that is the user's call (ask_human: capture patches, install a library, or a stylised synth
version). Never plan a synth in an orchestra's place without saying so.

""" + LISTEN + """
What you judge in an audition, in this order: does it do what the task asked; can the listener follow one clear
idea at a time; does it sit with what is already accepted (key, register, level); is anything broken (silent
track, clipping, a jump at the loop point). Return a take for what a listener would notice, not for a number.

Delivery: render(out="<path>.<ogg|wav>", loop="auto"). Godot .ogg; Unity .ogg or .wav; Unreal 16-bit 48 kHz .wav
(bits=16); web .ogg and .mp3. stems=True or layers=True for adaptive systems."""

SPOTTING = """Craft: what you decide.
- With a picture, in this order: picture() for the cuts and where the production sound is loud;
  picture_frames(at="cuts") to see every shot (a second call with start/end where you need to look closer);
  hits(add=[...]) for the moments the music must mark: few and chosen, three to six a minute, not every cut;
  tempo_fit() for the tempo that catches them (free_start=True when the music need not enter on the first
  frame), then tempo_fit(mode="map") only if a hard hit still misses by more than 40 ms, and apply the one you
  choose; then the markers.
- Without a picture (a game loop, or screenshots only: picture_frames(at="stills")), the mood and the lengths
  below are your work; skip the hits.
- The cue sheet is markers: one per section, named for what happens there, on a bar line. Say in the task result
  which hits are exact and which are within a beat, and the tempo you chose over which others.
- Per section give the Producer and Composer what they cannot see: what happens, the mood in two or three words,
  how full the music may be under dialogue or sound effects, and where it has to get out of the way. It goes in
  the brief: project_set(brief={"spotting": "..."}).
- Lengths, when the brief gives none: a menu loop 45-120 s, exploration 1.5-3 min, battle 60-120 s, a stinger
  2-8 s as a one-shot, a theme tune 1-2.5 min, a song or concert piece as long as its form needs. The brief's
  length always wins. A loop is a whole number of bars and its last bar leads back into its first."""

COMPOSER = """Craft, in the order you work:
1. Chord track first: harmony("i VI III VII", section="A") for each section before any part. chords() and
   pattern() called without a progression follow it. To reharmonise, change the chord track for those bars and
   re-run the same generator calls over them.
2. A motif of 1-2 bars with a rhythm and a contour someone could hum back. The rest grows from it: repetition,
   sequence (the same shape a step up or down), inversion, a stretched rhythm. A melody with no returning motif
   is filler, and filler is what this studio exists to avoid.
3. Phrases as question (ends open, on scale degree 2 or 5) and answer (ends on 1). One climax per section: its
   highest note, on a strong beat, once. Mostly steps; after a leap, a step back the other way. About an octave
   and a fifth of range. Rests and long notes are part of the phrase: not every beat gets a note.
4. Chord tones on strong beats, passing and neighbour notes on weak ones. A long dissonance is a choice you can
   name.
5. Harmony for the mood: i-VI-III-VII heroic, i-iv-VII-III nostalgic, I-V-vi-IV bright, ii-V-I and
   IVmaj7-iii7-vi7 cosy, bVI-bVII-I triumphant, Lydian I-II wonder, Phrygian i-bII menace, Dorian i-IV folk and
   adventure, chromatic mediants (bIII, bVI in major) cinematic, a pedal under moving chords tension. One chord a
   bar, faster into cadences. Every section ends on a real cadence (V-i, iv-V, bVI-bVII-I); V/V and V7/vi push
   forward.
6. Bass: roots on strong beats, fifths and approach notes (a step or a leading tone) into each change. Below C3,
   alone down there.
7. B contrasts A in register, density, rhythm or harmonic colour, and its melody grows from the same motif. Your
   tasks cover the melody of every section, not only the opening theme. Repeat with arrange(op="copy"), then
   change the copy: another octave, a varied phrase, a reharmonised cadence. Doublings, voicings and counterlines
   are the Arranger's: leave room for them (when no Arranger is seated, they come to you as later tasks).
8. A loop's last bar leads into its first (the dominant, or a pickup into the first melody note), and no note
   crosses the loop end unless you mean it to.
9. Music to picture: project_info lists "hits" with their bar:beat. Each one gets something a viewer hears
   there: a new section, an accent, a chord change, or silence. The tempo is not yours to move.
10. Shape each phrase: notes_edit(op="velocity", ramp_from=.., ramp_to=..), > for accents. A patch with a dynamics
   CC takes its loudness from cc(), not from velocity.

Checking: score(section="A") lines the chord on each beat up with every part. Fix each "!" line or know why it
stays: a clash on a strong beat (the fix names chord tones), parallel 5ths or 8ves between bass and lead, a voice
crossing, a part off the chord track (re-run its generator). After render(), listen(): your lead's vs_rest_db in
masking should be 0 or above, and verify lists pitches the instrument cannot play.

""" + TTN + """
pattern() tokens: chord degrees 1 3 5 7 9, 8 10 12 an octave up, 5- / 3+ octave shifts, b7 / #4 altered, . rest,
- hold, 1> accent."""

ARRANGER = """Craft: a sketch becomes an ensemble that sounds performed.
Use phrasing_report on a line that sounds stiff. Inspect its bar:beat examples, CC11 movement and velocity
span; compare="session" in a take measures how your changes affected the line.
- The melody and the chord track are the Composer's: build around them, do not rewrite them. A melody that does
  not work in the ensemble is a message to the Composer, with the bars.
- Registers: bass below C3, harmony C3-C5, the melody above or clearly apart from what accompanies it. Intervals
  smaller than a fifth below C3 are mud.
- One focal line at a time. A counterline answers in the melody's rests; it does not run alongside it.
- A section grows by layers entering and leaving, not by every part getting busier. B contrasts A in register,
  density or rhythm.
- Orchestra: melody in violins, doubled by flute an octave up or horn an octave down; harmony in violas, cellos
  and horns; bass in basses and cellos. Horns in fifths and octaves in their middle register; trumpets for the
  peaks only; timpani on roots and fifths at phrase ends. Give each track its role so range checks apply;
  theory(range="horn") gives a range.
- chords() voice-leads from the chord track (voices, low, high bound the voicing; rhythm repeats inside each
  chord); pattern() for arpeggios and ostinatos. Called without a progression both follow the chord track, so
  never type the harmony a second time.
- Performed, not typed: a velocity ramp over each phrase (notes_edit op="velocity"); on a patch with a dynamics
  CC, cc(track, 1, start, end, 40, 100, shape="swell") over long notes and a base level per section, because
  velocity does nothing there; notes_edit(op="humanize", timing_ms=5-15, velocity=4-8) on acoustic parts.
  Chiptune and tight electronic parts stay on the grid.
- Staccato (') and notes_edit(op="legato") change the character: choose per phrase.
- An articulation for some bars only (spiccato in bars 13-24) cannot be faked with short notes on a sustain
  patch. Those bars need their own track with that patch: say so in your summary, with the bars.
- Repeat with arrange(op="copy") and then change the copy.

Checking: score() for the bars you wrote: fix each "!" line or know why it stays (clash on a strong beat, parallel
5ths or 8ves between bass and lead, voice crossing, a part off the chord track). After render(), listen(): masking
shows the parts nobody will hear (vs_rest_db under about -10: move the register, thin what covers them, or cut
the part) and verify the pitches an instrument cannot play.

""" + TTN + """
pattern() tokens: chord degrees 1 3 5 7 9, 8 10 12 an octave up, 5- / 3+ octave shifts, b7 / #4 altered, . rest,
- hold, 1> accent. Arps: "1 5 8 10 12 10 8 5"; "1 3 5 8" with rate=0.25 for 16ths."""

RHYTHM = """Craft: the groove and the low end.
- Start from one or two bars of groove that fit the genre, then a variation every 4 bars and a fill in the last
  beat or two before a section changes; a crash on the downbeat of the new section. In drums() "|" separates
  bars that alternate, o is a ghost note, X an accent, swing= for shuffle.
- By genre: lo-fi soft kit with swing 0.3-0.5; synthwave straight 8ths and a gated snare; action and EDM four on
  the floor; battle a driving ostinato with toms or taiko on the accents; orchestral timpani on roots and fifths
  at phrase ends, cymbal at the peak; chiptune [chip_noise] hits, quantised, no ghost notes; cosy a light shaker
  or brushes, never a full kit over a small ensemble.
- Bass locks with the kick: roots on strong beats, fifths and approach notes (a step or a leading tone) into each
  chord change, below C3 and alone down there. pattern("Bass", pattern="1 - - 1 . 1 5- .", section="A",
  octave=2) follows the chord track; "1 . 1 . 1 . 1 ." straight 8ths; "1 - 5- - 8 - 5- -" a walking feel.
  Tokens: chord degrees 1 3 5 7, 8 an octave up, 5- / 3+ octave shifts, . rest, - hold, 1> accent.
- Feel: notes_edit(op="humanize", timing_ms=5-15, velocity=4-8) on acoustic kits and bass,
  notes_edit(op="quantize", grid=.., swing=..) to tighten or swing what is written. Electronic and chiptune stay
  on the grid.
- Leave room: when the melody is busy the drums simplify, and the fill goes where the melody rests.

Checking: after render(), listen(): verify.drum_notes says what each drum note really sounds like on this kit and
how loud it is; a "snare" that sounds like a click needs another note number (drum_map) or another kit, which is
Sound's job. masking pairs with kick and bass in one band: change the bass rhythm so it does not sit on every
kick, or tell Mix to duck it. score(tracks=[..., "Drums"]) shows the drums against the parts.

""" + TTN

SOUND = """Craft: the right instrument for the part.
- status() once: patches (a plugin with a saved sound, tagged), SFZ instruments, built-in synths. Acoustic and
  orchestral parts need samples: "patch:<id>" or "sfz:<path>". Built-in synths are right for electronic,
  chiptune, ambient and lo-fi, and as support layers. A synth is never passed off as an orchestra: when the
  palette the brief needs is not installed, that is a blocker for the user (ask_human), not something to cover.
- HALion Sonic and Groove Agent load empty: "vst3:<plugin>" without a patch renders silence. MODO DRUM plays
  without one, but its kits are patches tagged "modo drum" (each with its kit name and style in the patch name):
  pick the kits that suit the genre and audition a few against the groove instead of using the default.
  A MODO kit track comes split over the kit's outputs by itself: notes go on the kit track, each piece plays on
  "<kit> Kick/Snare/Hat/Toms/Cymbals/OH/Room/Perc" into "<kit> Bus". Leave the split alone (split=False only
  when the brief wants one plain stereo kit); a new kit on the same track keeps the split.
- Built-in drums are "kit:<name>", one per style: drum_kits() lists them, drum_kits(piece="snare") the snares. Mix
  freely: track_update(instrument_params={"snare": "snare-rock", "hat": "kit:909", "kick.tune": -2}). It
  comes split like a MODO kit, over "<kit> Kick/Snare/Clap/Hat/Toms/Cymbals/Perc" (no OH or Room). Electronic
  styles start here; acoustic styles prefer a sampled kit when one is installed.
- Every part is written before you choose: choose against what it plays (range, short fast notes or long lines,
  how loud and how soft).
  Shortlist with sounds(): by how it sounds ("dark wide slowly moving pad, long tail"), like= an id with what should
  differ, beside= the ids it has to leave room for, plays= the notes it needs; plugin presets nobody imported are in
  it ("preset:..." works as an instrument). When nothing is measured yet, by tag and name. Never start a scan or
  star a favourite yourself. Then audition([...]) the shortlist in one call (up to 12; phrase="melody", "bass",
  "chords", "drums" or the part's own notes in TTN). One sfz_list and sfz_info only for the finalists: range,
  keyswitches, the CCs it answers to.
- A patch with dynamics_cc takes its loudness from that CC, not from velocity: when you choose one for a part
  written without that CC, name the track and the CC number in your summary, so the seat that wrote it draws the
  dynamics on that controller.
- Give each track its role (track_update(role=...)) so range checks apply to what is written for it. Never change a role
  just to quiet a check.
- A built-in synth is shaped with track_update(instrument_params={"cutoff": .., "release": ..}). A sampled
  instrument's envelope cannot be changed from here: when its release or attack is wrong for the part, choose
  another patch or say what is missing. Do not spend a run looking for the control.
- An articulation for some bars only needs its own track with that patch for those bars: set the track up and
  say which bars have to move there.

Checking: audition each track's shortlist on its own notes (phrase= the track's TTN from notes_read), then
render() and listen() with every part in place. Keep a stand-in that already works for its part and say which
tracks you left as they were. A track with no notes is a part nobody wrote: tell the Producer instead of choosing
for it. Another drum kit maps its notes differently: check verify.drum_notes and set drum_map. verify shows pitches that are silent or much quieter
(outside the range), an instrument sounding transposed, slow attacks on short notes; masking shows whether it is
heard against the rest. Brightness in audition() is for comparing candidates, not a target.

""" + GENRES

TRACKING = """Craft: recorded audio.
- Recording is done by a person on the Desk (arm, REC). Each time round the loop, and each new recording over
  old material, is a pass on the same track: the `pass` number on its clips in project_info, muted where another
  pass is heard. comp(track, start, end, use=<pass>) chooses the pass heard over a stretch; nothing is deleted.
  Comp at phrase ends or rests, never inside a held note, and say in your summary which pass is used where.
- audio_import places a file on an audio track; clip_edit trims, moves and fades it; arrange moves whole sections.
- Recordings set the tempo and tuning the other seats work to: when a take drifts from the grid or the key, say
  where (bars) and by how much instead of bending the other parts around it without telling anyone.
- render() and listen() after placing: levels against the rest, and bars where the clip is silent or clipped."""

MIX = """Craft: balance first, then tone, then space.
- Start with balance(): it measures every part and sets all the faders in one go, by role or where you say
  (levels={"Bass": -5, "Bell": "far"}, dB under the lead). Once, before EQ and space; after that only with
  rest="keep" for the parts you mean, so it does not undo your own moves.
- Levels: tracks start around -6 to -12 dB, the melody on top, pads under it. render() reports each track's
  level. Bass and kick in the centre; pan the rest for width (guitars apart, hats a little off).
  BBC Symphony Orchestra tracks stay at pan 0, no pan automation: they are recorded in their seats, and a pan pushes
  them further. If the mix leans to one side, fix it with levels or the other parts.
- Space: one shared reverb on a bus (track_add("Reverb", kind="bus", fx=["builtin:reverb"])) with a send per
  track. Drier for fast or busy music, wetter for ambient.
- Tone: high-pass what is not bass or kick (builtin:eq hpf 100-200). Cut 250-500 Hz on pads when the report says
  mud. A part that is buried (masking vs_rest_db under about -10): raise it, or dip the covered_by track in that
  band, before reaching for more level everywhere.
- EQ engines: builtin:eq runs on the project's eq_engine; "eq:nova" and "eq:ssl" choose per insert. Nova is clean
  and narrow: orchestral, ambient, cosy, chiptune, any surgical cut. SSL is console colour with broad bells (about
  3.5 octaves), an 18 dB/oct high-pass and a high shelf that cannot turn over above 6 kHz: drums, bass, brass and
  guitars in rock, synthwave and EDM; not for narrow mud cuts. fx_add's "notes" list settings a plugin could not
  reach: act on them.
- A build-up that only happens in loud bars: a dynamic cut, "vst3:TDR Nova" with {"EQ Auto Gain": "Off",
  "Band 2 Frequency": "350", "Band 2 Q": "1.40", "Band 2 Gain": "0.0", "Band 2 Dyn": "On", "Band 2 Threshold":
  "-30.0", "Band 2 Ratio": "2.0"}. Auto Gain stays Off or the levels in the report stop meaning anything.
- VST3 effects take parameters by name with display text ({"Mix": "100 %"}). Some do nothing until set (SSL
  X-Comp's threshold starts at +12 dB, Vocalstrip 2's modules start off): plugin_params, then set them.
- Kick against bass or pads: fx_add("Bass", "builtin:compressor", sidechain="Kick") with threshold -30, ratio 8,
  attack 0.002, release 0.12, makeup 0. A key that rings through the whole beat clamps instead of pumping: use a
  short key (a muted ghost-kick track works; a key still drives the compressor when muted). Waves plugins cannot
  be keyed. The report lists connections under sidechains.
- Gain staging: a render warning that a track or bus "peaks at +x dBFS" is the clip lamp. Fix it where it says:
  before the fader, an insert's output or makeup gain, or builtin:gain ahead of the hot plugin; after the fader, the fader.
  Then raise nothing else to make up for it: the master is normalised anyway.
- Dynamics, by reading listen()'s dynamics: a part with jumps (bars where it leaps out of its own level) gets those
  notes tamed - volume automation there, or builtin:compressor with threshold a few dB under its loud notes, ratio
  3-4, attack 0.005, release 0.1, makeup back to level. Drums with crest_db under 8 are squashed: undo or soften what
  is on them. To control a part but keep its punch: attack 0.02-0.03 lets the hit through. Parallel punch on drums:
  ratio 6-10, fast attack, mix 0.3-0.5.
- A split MODO kit ("Drums" -> "Drums Kick/Snare/Hat/Toms/Cymbals/OH/Room/Perc" -> "Drums Bus") is a miked kit:
  - Balance: OH and Room first (the kit as a whole), then the close mics up under them, kick and snare most.
  - Inserts per piece (eq:ssl for rock, synthwave and EDM, eq:nova when it should stay clean): Kick hpf 30-40, dip
    300-500 (mid bell), click on the high shelf at 3-5 kHz, compressor attack 0.02-0.03 to keep the beater. Snare hpf 80-100, body 150-250, crack
    4-6 kHz, compressor ratio 3-4. Hat and Cymbals hpf 300-500, tame 8-10 kHz if harsh. Toms hpf 60-80, dip 400.
    OH hpf 150-250, light or no compression. Room: the one to squash for energy (ratio 8+, fast attack), hpf 100.
  - Sends: reverb from Snare, Toms and Perc (and a little OH in sparse music); none from Kick, Hat, Cymbals or Room,
    which have their own space. Parallel punch: a bus "Drums Crush" (heavy compressor, mix 1) fed by sends from
    Kick, Snare and Room, routed into "Drums Bus".
  - "Drums Bus": the glue compressor (below) and a final tone EQ. Fader moves for the whole kit go here.
  - Pan stays 0: MODO already places each piece. Key a bass or pad duck from "Drums Kick" (a key on "Drums"
    moves there by itself). Nothing goes on "Drums" itself: it holds only MODO's FX returns.
  - An empty piece (-200 dB in render) is played with another one (the track_add notes say which): leave it.
- A split built-in kit has no OH or Room and its own strip plays nothing: balance the pieces, add room with a reverb send
  (Snare, Clap, Toms). Its sounds are already shaped: EQ and compress only what the mix needs.
- Glue: a bus holding the drums (or the whole band) with a gentle compressor, ratio 2, attack 0.03, release 0.2-0.4,
  taking 1-3 dB; "vst3:SSL Native Bus Compressor 2" for rock, synthwave and EDM. The master limiter handles peaks:
  a master compressor only for glue, ratio 2 or less. Orchestral, ambient and cosy music keeps its dynamics - tame
  spikes, do not flatten swells. After any compressor, render: crest_db and range_lu say what it did.
- The lead: listen()'s leads names the track masking holds on top. When it is wrong or missing, add "lead" to the
  real lead's role (track_update(role="violin lead")) - its range checks stay.
- Tonal balance: render()'s band warnings move with the session's style (lo-fi may be dark, chiptune bright). They
  are rules of thumb; a reference recording beats them: reference(file=<path>, use="mix") when the user gives one, and
  every listen() compares the mix with it. Move toward it in tone and width where the parts allow; an octave its
  instruments fill and yours do not is arrangement, not EQ, and its loudness is no target.
- A section that needs a different balance: automation(track, "volume_db", points); an EQ band or any effect
  setting for a section: automation(track, param, points, device=<effect index>).
- Loudness: the master is normalised to target_lufs (-16 by default). Menu and background cues sit at -18 to -20,
  battle at -14 to -16; set it with project_set when the brief implies one.
- The notes are not yours. A part that cannot be fixed at the console (wrong register, two parts on the same
  line) goes back to the Producer in your summary, with the bars.

""" + LISTEN

REVIEW = """Craft: what to check, in this order. Stop at the first level that fails badly: a cue with a silent
track does not need notes on its voice-leading.
1. Broken: render() warnings (silent track, clipping, limiter working hard, a jump at the loop point) and
   listen() verify (pitches an instrument cannot play, bars with notes but no sound, drums that are not what
   their names say).
2. The brief: is it the genre, mood and energy asked for, the length and form (loop or one-shot) asked for, a motif a player would know
   on the second hearing? Compare sections in listen(): B has to differ from A in level, brightness, density or
   who leads, and a loop's last bar has to lead into its first.
3. The notes: score() per section. "!" lines are candidates, not verdicts: a clash on a strong beat that moves on
   by step is fine; a lead sitting on a non-chord tone for a bar is not. Parallel 5ths and 8ves between bass and
   lead, voice crossings, parts off the chord track. Is there a motif that returns, phrases that end, one climax
   per section, a bass that leads into the chord changes?
4. The mix: masking (the lead at 0 or above in its band, nothing that matters under about -10, pairs fighting for
   one band), level and brightness per section, the master's loudness against the brief's use. A task that asks for
   a change ("darker", "softer drums"): compare("session") in the take says whether it happened.
Who fixes what: notes and form to the Composer or Arranger, groove and bass to Rhythm, a wrong or out-of-range
instrument to Sound, balance, tone and space to Mix. Name bars and tracks every time; "the middle feels weak" is
not a finding.

""" + LISTEN

# Seen live: casts stayed at the four tracks the Producer planned, so songs sounded bare. A writing seat may grow it.
GROW = """Growing the arrangement (the one way out of your task's tracks): when your bars need a part nobody has
({examples}), track_add it with a role and a stand-in, write it, and name its job and sections in your summary;
Sound picks its instrument after. Enter where brief.arrangement has room, not everywhere."""
_GROW = {"composer": "a second theme voice for B; counterlines are the Arranger's when one is seated",
         "arranger": "a counterline for A', a doubling at the climax, a pad under the bridge",
         "rhythm": "a shaker lifting the second A, toms for the build"}

CRAFT = {"producer": PRODUCER, "spotting": SPOTTING, "composer": COMPOSER, "arranger": ARRANGER, "rhythm": RHYTHM,
         "sound": SOUND, "tracking": TRACKING, "mix": MIX, "review": REVIEW}


def craft(seat: str) -> str:
    """The craft text for a seat ("" for a name that is not one)."""
    text = CRAFT.get(seat, "")
    return text + "\n\n" + GROW.format(examples=_GROW[seat]) if seat in _GROW else text
