---
title: Industrial, EBM, darkwave
match: industrial, ebm, electronic body music, darkwave, dark wave, coldwave, cold wave, post punk, post-punk, goth rock, gothic rock, aggrotech, industrial rock, minimal wave
about: Metal, machines and black clothes: hard sequenced bass, clanging drums, cold synths over a marching pulse.
---

## producer
- EBM and industrial 110-130 bpm, aggressive forms to 145, darkwave and post-punk 100-150, slow factory pieces 70-95.
  Minor, Phrygian, or a single root with tritones.
- Form: a riff that marches, a chorus that opens by one chord or a synth line, a breakdown of noises. Game loop: riff,
  riff plus machine, open section, bare drums.
- Parts: a sequenced bass, a hard kit, struck metal, a cold lead or choir, distorted guitar for rock forms, noise.
- Good for factories, dystopias, machine bosses, prisons. Darkwave and post-punk: the same cold with a heart in it.

## composer
- EBM bass is the song: 16ths or 8ths on the root with octave jumps and one b2 or b3, two bars at most:
  pattern("1 1 8 1 1 8 1 b3", rate=0.25).
- Harmony almost none: root, b2, b5, bVI. Darkwave has real chords: i-bVI-bVII-v, i-bIII-bVII-iv, one per bar or two.
- Leads are short, stern and mid-range; a second voice in bare fifths or octaves. No blues, no swing.
- Post-punk: the bass plays the melody, high on the neck, over a guitar that only colours.

## arranger
- Unison is strength: bass, guitar and low synth on one rhythm for the riff; split them for the chorus.
- Space by stopping: whole-band rests of an 8th or a beat, machines alone for a bar.
- Quantised hard, velocities nearly level with fixed accents; post-punk may breathe (timing_ms=5-10).

## rhythm
- EBM: kick on every beat, snare heavy on 2 and 4, 16th hats or none; struck metal on a two-bar figure that never moves.
- Slow industrial: kick on 1 and the "and" of 2, a huge snare on 3, chains and pipes between.
- Darkwave and post-punk: a drum machine or tight kit, driving 8th hats, toms in place of hats for the verse.
- Bass locks to the kick's grid exactly; the metal pattern answers the snare.

## sound
- kit:industrial; 707, dmx or hexagon for darkwave; metal or rock when guitars lead. Try drum_kits(piece="snare") for a
  colder one.
- Bass: [analog_bass] short with some q, [fm_bass] for steel. Cold strings: [string_machine]. Leads: [lead], [bell] low
  down, choir. Overdriven guitar patches in short chords.
- Struck objects: the kit's own percussion pieces, tuned to root and tritone.

## mix
- Drive with intent: builtin:saturator on the bass bus, builtin:origami on one lead, bitcrush on hats; leave the kick clean.
- builtin:matter (material 2-4, note on the root) turns a plain drum into struck steel; builtin:gate keyed from a 16th hat
  chops pads.
- Short metallic rooms and gated snare; long dark hall only for darkwave leads. Tame 2.5-4 kHz so hard is not painful.
- Kick and bass share 50-120 Hz by timing. Master -8 to -11 LUFS industrial, -12 to -14 darkwave.

## review
- Cold and physical at once: does the riff make you march? Does the metal sound like an object with weight?
- Faults: distortion on everything (then nothing is heavy), a pretty chord loop in EBM, humanised sequences, thin snare.
- In darkwave, check there is a tune; in industrial, check there is a rhythm you would recognise without the noise.
