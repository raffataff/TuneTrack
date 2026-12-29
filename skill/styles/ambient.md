---
title: Ambient
match: ambient, ambience, dark ambient, drone, space ambient, new age
loose: atmospheric, atmosphere, meditative, meditation, ethereal, chillout, chill out
setting: space, spacey, dreamy, calm, underwater
about: Space and slow change: pads and drones, little pulse, sounds that evolve rather than repeat.
---

## producer
- 60-90 bpm or no clear pulse; Lydian, sus chords, slow harmonic change (a chord every 2-4 bars). A 1.5-3 min loop unless the brief says otherwise.
- Pads, drones, a sparse bell or piano voice, textures; no drum kit. The interest comes from slow change in colour
  and density.
- Name the kind: warm (piano, soft pads), space (wide, cold, high shimmer), dark (drone, low noise, half steps),
  underwater (filtered, slow wobble), nature (small irregular sounds).
- Plan one event per 30-40 seconds: a new register, a chord from outside, the melody's return. Three to six parts.

## composer
- Harmony that floats: sus2 and sus4 chords, add9, Lydian #4, a pedal note under slowly moving chords; avoid
  strong V-I cadences. Moves that work: Imaj7-II over 1, IVmaj7-Iadd9, i9-bVImaj7, two chords a third apart.
- Move one voice at a time: keep two or three notes of the chord and change the rest by step.
- Melody is a few notes far apart in time: a bell motif of three to five notes that returns, changed, every 8-16
  bars.
- Lines of unequal length (5, 7 and 11 bars) drift against each other, so a loop does not sound like one.
- Long notes overlap (notes_edit(op="legato")) so nothing ends abruptly.
- Dark ambient: a cluster low down, a tritone held far above, no tune.
- Now and then keep the lowest note off the root, so nothing pulls towards home.

## arranger
- Layers that enter and leave over 8-16 bars: a low drone, a mid pad, a high shimmer, an occasional melodic voice.
- Avoid rhythmic unison: let layers change on different bars.
- Volume swells with cc() rather than notes starting at full level.
- Wide spacing: a tenth or more between the lowest two notes, close voicings only above C4. Piano notes rolled or alone.

## rhythm
- Usually none. If a pulse is wanted: a soft heartbeat-like low tone or a quiet pulsing arp, far back.
- Texture as rhythm: single wood, metal or water-like hits at irregular distances, never on a grid the ear can find.

## sound
- [pad], [dark_pad], [bell], soft pianos, bowed or granular textures; slow attacks and long releases (built-in
  synths: instrument_params attack and release).
- Give each layer its own movement and brightness: one still and dark, one slowly opening, one grainy. Two pads that sound
  alike are one pad, louder.
- A sampled instrument played very softly (felt piano, cello, choir) keeps synthetic beds human.

## mix
- Long reverb (hall or plate, 4-8 s) on a bus, sends high; a slow tempo-synced delay on the bell or piano.
- Slow volume automation over 8-16 bars so the texture breathes. Wide stereo on pads, the drone centre.
- Movement: builtin:strange (speed 0.1-0.3) or builtin:orbit on one layer; builtin:fractal behind the bell; builtin:amber
  to hold a chord across a change (hold back at 0 before the loop point).
- Underwater: a low-pass drifting between 600 and 2000 Hz and slow chorus on everything but one clear voice.
- High-pass the pads around 100-150 Hz, leaving the low end to one drone. Master -18 to -22 LUFS.

## review
- Static is the failure: if nothing changes for 16 bars, say which layer should move.
- A pulse, a busy melody or sharp attacks are out of style unless the brief asks.
- Check the low end: two drones or pads fighting under 200 Hz.
- Compare two moments a minute apart: they should differ in colour, register or density, and still be one place.
