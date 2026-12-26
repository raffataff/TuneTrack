---
title: Rock
match: rock, hard rock, rock and roll, rock n roll, punk, pop punk, garage, grunge, indie rock, alt rock, alternative rock, classic rock, stoner, surf rock, prog rock, progressive rock, psychedelic rock, power pop, guitar band
about: A band in a room: drums, bass and guitars locked together, riffs you can sing, a chorus that hits harder.
---

## producer
- 100-160 bpm (punk 160-200, stoner and grunge 70-110), 4/4. Song form: intro riff, verse, pre-chorus, chorus,
  verse, chorus, bridge or solo, double chorus, out on the riff. As a game loop, riff A and chorus B with a fill
  into the loop point.
- The band is four or five players: drums, bass, rhythm guitar, a lead guitar (or a second rhythm part
  answering), and a lead voice: a lead guitar, or a vocal-like synth or organ if the brief has no singer. Keys
  only when the style wants them (organ in classic rock, piano in power pop).
- Contrast comes from the band, not new instruments: the verse thins out (palm-muted 8ths, closed hats), the
  chorus opens (open chords, ride or crash, bass on 8ths).

## composer
- Harmony is mostly power chords and triads, often Mixolydian or minor pentatonic: I-bVII-IV, I-IV-V, i-bVI-bVII,
  I-V-vi-IV in the chorus, bIII and bVII borrowed freely. Blues turns (I7-IV7) for classic rock.
- The riff is the hook: 1-2 bars, pentatonic, syncopated, with a rest or a held note in it, repeated and then
  varied on its last pass. Write it first; the verse often sits on it.
- The lead line (or vocal stand-in) has short phrases in the verse and a higher, longer chorus melody that peaks
  on its third or fourth bar. Solos tell a story: start low and sparse, climb, end on a held bend-like note.
- A stop or a one-bar break before the chorus or the last chorus is a classic move.

## arranger
- Rhythm guitar: power chords (root, 5th, octave) in 8ths, palm-muted in the verse (short notes, lower
  velocity), open and ringing in the chorus. Double it with a second take panned the other way for width.
- Bass follows the kick and the root in 8ths, walking up to the next chord on the last beat; it locks with the
  guitar's riff in unison when the riff is the hook.
- Lead guitar: answers between lines, plays the riff an octave up, takes the solo. Never in the same register as
  the rhythm part while the melody plays.
- Humanise everything a little (timing_ms=6-12, velocity=6-10); rock is played, not programmed.

## rhythm
- A real kit feel: kick on 1 and 3 with pushes (the "and" of 2 or 4), snare hard on 2 and 4, 8th hats in the
  verse and 8th ride or crash-ride in the chorus, accents on the hats' downbeats.
- Fills of one beat or one bar into every section, toms high to low, crash on the next downbeat. Punk: fast
  8th-note kick-snare alternation, the "d-beat" or a straight two-step.
- Ghost notes (o) on the snare in funkier grooves; keep straight 8ths unless the style is shuffle (blues rock,
  swing=0.5-0.6).
- Bass and kick are one instrument: put bass notes on the kick hits.

## sound
- A sampled acoustic kit (patch or sfz), not a drum machine. A real bass patch (finger or pick), electric guitar
  patches (clean or crunch), an organ ([organ] works) or piano if needed.
- Distorted guitars rarely exist as built-ins: if status() has no amp or guitar plugin and the brief needs a heavy
  sound, ask_human about one; as a stand-in, a clean guitar or [saw_pluck] into a hard saturator and a low-pass
  (about 5-6 kHz) reads as crunch.

## mix
- Kick and bass centre; rhythm guitars hard left and right (two parts); lead and lead voice centre on top; the
  snare upfront and loud.
- High-pass guitars at 80-120 Hz so the bass owns the low end; a 2-4 kHz bump on guitars for bite, cut 300-500 Hz
  if the board flags mud. A short room reverb on drums, a plate on the lead and snare, little else.
- Bus compression on the drums (SSL Native Bus Compressor 2 if installed) and a gentle glue on the mix.
  Master -11 to -14 LUFS.

## review
- Does it rock? The groove must lock (bass on the kick) and the chorus must hit harder than the verse.
- Faults: a riff that never comes back, chords on every beat, everything quantised and identical, guitars and
  bass fighting below 200 Hz, synth pads where the guitars should be.
- A thin guitar sound is the usual failure here: say so and name the fix (doubling, drive, a real patch).
