# TuneTrack plugins

TuneTrack's own audio effects, built as VST3 with JUCE (the same JUCE 9 checkout as `engine/`). They load in
Cubase or any VST3 host, and in TuneTrack itself (`fx_add`), with the same parameters.

| Plugin | What it is |
|---|---|
| **TT Tape** (`tape/`) | Tape machine: magnetic hysteresis, record/playback emphasis, head bump, wow and flutter, hiss |

## Build (Windows)

```
cmake -S plugins -B plugins/build -A x64
cmake --build plugins/build --config Release --parallel
```

First build compiles JUCE (about 4 minutes); later builds take seconds. Results:

- `plugins/build/tape/TTTape_artefacts/Release/VST3/TT Tape.vst3`: the plugin
- `plugins/build/tape/tt-tape-tests_artefacts/Release/tt-tape-tests.exe`: the measurement suite
- `plugins/build/tape/tt-tape-snapshot_artefacts/Release/tt-tape-snapshot.exe`: renders the editor to a PNG

## Install

- **TuneTrack:** copy `TT Tape.vst3` into `library/vst3/` (gitignored, already a scan folder), then `plugins_scan`.
- **Cubase and other hosts:** copy it into `C:\Program Files\Common Files\VST3` from an administrator
  PowerShell, then rescan in the host (Cubase: Studio > VST Plug-in Manager > Rescan):

  ```
  Copy-Item -Recurse -Force "plugins\build\tape\TTTape_artefacts\Release\VST3\TT Tape.vst3" "C:\Program Files\Common Files\VST3\"
  ```

## Test

`tt-tape-tests` runs every check and exits 1 on a failure; `tt-tape-tests <name>` runs one
(`drypaths latency blocksizes levels aliasing response robustness silenceafterburst wowflutter noise samplerates
mono zipper cpu`). `tt-tape-tests tune hScale=.. kClean=.. kDirty=.. cClean=.. cDirty=..` prints gain and THD
tables for a voicing. `tt-tape-snapshot out.png [scale]` feeds the processor audio and saves the editor; no host
or audio device needed.

---

## TT Tape

Signal path (per channel, stereo or mono):

```
input gain -> record pre-emphasis -> [ oversampled 2x/4x/8x: magnetic hysteresis + electronics ]
  -> playback de-emphasis -> bias tilt -> head bump -> low and high roll-off -> auto gain
  -> wow/flutter (16-tap windowed-sinc modulated delay) -> hiss -> dry/wet mix -> output
```

### Controls

| Control | Range | What it does |
|---|---|---|
| Input | -18..+24 dB | How hard the tape is hit. With Auto Gain on, the output is turned down by the same amount, so you hear the saturation rather than the level |
| Bias | 0..100 % | Low: gritty, brighter, the low-level "grain" of under-biased tape. High: clean, smooth, slightly darker |
| Speed | 7.5 / 15 / 30 ips | Sets the emphasis corner (90 / 50 / 17.5 us), head bump (38 / 58 / 108 Hz), high roll-off (14 / 19.5 / 25 kHz), hiss colour and flutter rate |
| Head Bump | 0..100 % | Low-end lift at the bump frequency (up to +4.5 dB, with the dip above it and the roll-off below it) |
| Wow | 0..1 % | Slow pitch drift (about 0.55 and 0.93 Hz components that wander so they never loop) |
| Flutter | 0..0.3 % | Fast wobble (capstan and rollers; rate follows the speed) |
| Noise | Off, -90..-30 dB | Hiss, RMS level; independent per channel |
| Mix | 0..100 % | Dry/wet; the dry path is delayed to match, so a blend never combs |
| Output | -24..+12 dB | Final level |
| Auto Gain | on/off | See Input |
| Quality | 2x / 4x / 8x | Oversampling for the hysteresis. Capped so the internal rate stays at or below 400 kHz (8x up to 48 kHz, 4x up to 96 kHz) |

Host bypass is a parameter, crossfaded over 20 ms, and keeps the latency. Latency is constant whatever the
settings: about 4.6 ms at 48 kHz (oversampling filters plus the wow/flutter centre delay), reported to the host.

Presets: Default 15 ips, Mix Bus Glue, Hot 15, Drum Smash, Bass Weight, Warm Keys, Worn Cassette, Seasick
Warble, Clean Print.

### Measured (tt-tape-tests, 48 kHz)

| | |
|---|---|
| 0 VU (-18 dBFS RMS, 1 kHz), bias 50 % | unity gain, 0.33 % THD |
| 0 dBFS, bias 50 % | -1.4 dB (compressing), 4.2 % THD |
| +6 dBFS, bias 50 % | -3.9 dB, 10 % THD |
| Aliasing, 7 kHz at -6 dBFS, input +12 dB | 2x: -48 dB, 4x: -92 dB, 8x: -118 dB below the fundamental |
| CPU, stereo | 2x 1.6 %, 4x 2.5 %, 8x 4.2 % of one core |
| Mix 0 % and bypass | bit-exact delayed input |
| Output vs host block size (1..4096) | identical |

### Design notes

- **Hysteresis.** Jiles-Atherton in its decomposed form, M = (1 - c) M_irr + c M_an. The irreversible part
  only moves when the field pushes it toward the anhysteretic curve, and then relaxes toward it with field
  constant k; that law is integrated exactly per step (`1 - exp(-|dH| / k)`), which is unconditionally stable.
  An explicit RK4 solve of the same equation (as in Chowdhury, DAFx 2019) went unstable at high bias and +12 dB
  input, where dH per sample is many times k. It is also about 3x cheaper.
- **Bias.** J-A without AC bias behaves as a low-level expander (quiet signals lose gain and gain grain). Real
  bias removes that. The Bias control moves k geometrically (0.025 to 0.002) and c with a cubic (0.5 to 0.97),
  so the expander only takes hold toward 0 %, where it is the point.
- **No remanence thump.** M_irr also relaxes toward M_an with a 5 ms time constant, so a signal that stops
  abruptly leaves no DC (-100 dBFS 100 ms later). Real tape leaves the record head within microseconds.
- **Auto gain** is calibrated by running the hysteresis at the 0 VU level for 65 bias values at prepare time.
- **Emphasis** filters are first-order shelves designed as exact inverses, so for small signals record and
  playback emphasis cancel to the last bit.
- **Wow/flutter** is one transport for both channels, as on a real machine. The knob is the peak speed
  deviation; component depths are derived from it (delay amplitude = deviation / 2 pi f).
