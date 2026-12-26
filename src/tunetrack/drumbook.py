"""The drum catalog: every built-in drum sound and every built-in kit, as recipes (drumsynth.py makes the sound,
drumkits.py puts kits together).

A sound: _s(id, "Name", family, "tags", "about", **recipe). `base=` starts from another sound's recipe. `open`/`pedal`
(hats) and `bell` (rides) are the settings that change for those notes of the same instrument.
A kit: _k(id, "Name", style, "about", slot="sound" | ("sound", {dial: value}), ..., all={dial: value}).
Adding one is one entry here; tests/test_drumkits.py checks that it is heard, levelled, and does not ring on.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Sound:
    id: str
    kind: str  # the voice that makes it: kick snare clap hat cymbal tom perc
    piece: str  # what it is in a kit: kick snare rim clap hat tom crash ride splash china, or a percussion name
    name: str
    family: str
    tags: tuple[str, ...]
    about: str
    recipe: dict
    variants: dict = field(default_factory=dict)


SOUNDS: dict[str, Sound] = {}
KITS: dict[str, dict] = {}
_VOICE = {"kick": "kick", "snare": "snare", "rim": "snare", "clap": "clap", "hat": "hat", "tom": "tom", "crash": "cymbal",
          "ride": "cymbal", "splash": "cymbal", "china": "cymbal"}


def _s(id: str, name: str, family: str, tags: str, about: str, base: str | None = None, voice: str | None = None,
       piece: str | None = None, open: dict | None = None, pedal: dict | None = None, bell: dict | None = None, **recipe) -> None:
    b = SOUNDS[base] if base else None
    piece = piece or id.split("-")[0]
    variants = dict(b.variants) if b else {}
    for k, v in (("open", open), ("pedal", pedal), ("bell", bell)):
        if v is not None:
            variants[k] = v
    SOUNDS[id] = Sound(id, voice or (b.kind if b else _VOICE.get(piece, "perc")), piece, name, family, tuple(tags.split()), about,
                       {**(b.recipe if b else {}), **recipe}, variants)


# ==== kicks =======================================================================================================

# ---- drum machines
_s("kick-808", "808", "Machines", "808 hiphop electro house", "The 808 with its decay at a third: round, clean, gone in time",
   f=49, sweep=13, sweep_t=0.007, snap=10, snap_t=0.002, len=0.62, hold=0.0, curve=1.0, click=0.22, click_f=2200)
_s("kick-808-short", "808 Short", "Machines", "808 electro pop minimal", "A tapped 808: all thump, no boom", base="kick-808",
   f=52, len=0.27, curve=1.3, click=0.3)
_s("kick-808-boom", "808 Boom", "Machines", "808 miami bass hiphop", "The decay turned right up: Miami bass", base="kick-808",
   f=46, len=1.7, sag=1.0, sag_t=0.2)
_s("kick-909", "909", "Machines", "909 house techno trance", "The 909: a bent triangle that drops fast, a noise click, a firm end",
   f=49, sweep=21, sweep_t=0.02, snap=16, snap_t=0.003, tri=0.25, len=0.36, hold=0.03, curve=1.35, click=0.58, strike="noise",
   click_f=4200, click_t=0.012, drive=4)
_s("kick-909-tight", "909 Tight", "Machines", "909 house garage tech-house", "Decay down, attack up", base="kick-909",
   f=53, len=0.2, hold=0.025, curve=1.6, click=0.7, snap_db=2)
_s("kick-909-long", "909 Long", "Machines", "909 techno trance", "Decay open: the tail carries the bar", base="kick-909", f=47,
   len=0.58, hold=0.05, curve=1.3, drive=5)
_s("kick-909-dirty", "909 Through The Desk", "Machines", "909 techno acid rave", "A 909 into a mixer channel that is too hot",
   base="kick-909", drive=17, shape="tube", len=0.34, eq=((180, 2.5, 0.9), ("lp", 9500)))
_s("kick-606", "606", "Machines", "606 acid electro indie", "Small, light and quick: leaves the low end to the bass", f=63, sweep=12,
   sweep_t=0.008, snap=8, len=0.2, curve=1.1, click=0.35, click_f=3000)
_s("kick-cr78", "CR-78", "Machines", "cr78 retro soul synthpop", "A preset box from the seventies: soft, woolly, short", f=66,
   sweep=6, sweep_t=0.01, snap=0, tri=0.3, len=0.17, curve=1.1, click=0.18, click_f=1500, eq=(("lp", 3800),))
_s("kick-linn", "LM-1", "Machines", "linn 80s pop funk synthpop", "An early sampled kick: short, dry, a woody knock in 8 bits",
   f=62, sweep=9, sweep_t=0.012, snap=14, len=0.19, hold=0.012, curve=1.4, head=0.45, head_t=0.12, click=0.55, strike="wood",
   click_f=2400, click_t=0.01, crush=(8, 28000), eq=(("lp", 9000), (110, 2, 1)))
_s("kick-dmx", "DMX", "Machines", "dmx hiphop electro 80s dancehall", "Heavier than the LM-1: the one under early hip-hop", f=57,
   sweep=12, sweep_t=0.016, snap=18, len=0.24, hold=0.02, curve=1.5, head=0.35, head_t=0.14, click=0.55, strike="felt",
   click_f=3200, click_t=0.012, crush=(8, 24000), drive=5)
_s("kick-707", "707", "Machines", "707 house 80s pop", "Digital, dry and mid-forward: Chicago's other kick", f=59, sweep=13,
   sweep_t=0.013, snap=16, len=0.2, hold=0.015, curve=1.5, head=0.25, head_t=0.1, click=0.55, strike="plastic", click_f=3200,
   click_t=0.008, crush=(8, 25000))
_s("kick-simmons", "Hexagon Pads", "Machines", "simmons 80s electro prog", "Eighties electronic pads: a long audible dive and a slap",
   f=54, sweep=26, sweep_t=0.045, snap=10, len=0.3, hold=0.02, curve=1.3, noise=0.35, noise_lo=300, noise_hi=5000, noise_t=0.03,
   click=0.45, strike="noise", click_f=3000)

# ---- house and disco
_s("kick-house-deep", "Deep House", "House", "house deep afro lounge", "Round and warm with a soft front, sits under everything", f=48,
   sweep=17, sweep_t=0.017, snap=9, len=0.31, hold=0.035, curve=1.5, click=0.18, strike="felt", click_f=2400, drive=4, shape="tube",
   eq=(("high", 5000, -4),))
_s("kick-house-tech", "Tech House", "House", "tech-house house club", "Tight, knocky, a dry click that cuts a club system", f=52,
   sweep=23, sweep_t=0.014, snap=22, snap_t=0.0024, len=0.21, hold=0.035, curve=1.9, click=0.5, strike="plastic", click_f=4300,
   click_t=0.007, drive=6, snap_db=2)
_s("kick-house-french", "Filter House", "House", "french-house disco house", "A 909 on top of a disco record, squeezed together", f=51,
   sweep=20, sweep_t=0.019, snap=14, len=0.27, hold=0.03, curve=1.5, head=0.4, head_f=74, head_t=0.12, click=0.4, strike="felt",
   click_f=3600, drive=8, shape="tube", comp=5, crush=(12, 32000))
_s("kick-house-afro", "Afro House", "House", "afro-house deep organic", "Low and skin-like, more drum than machine", f=46, sweep=14,
   sweep_t=0.022, snap=8, len=0.34, hold=0.03, curve=1.5, head=0.4, head_f=88, head_t=0.14, click=0.25, strike="wood", click_f=1500)
_s("kick-garage", "UK Garage", "House", "garage 2step bassline", "Short, woody and bouncing; leaves room for the sub", f=57, sweep=19,
   sweep_t=0.012, snap=18, len=0.17, hold=0.02, curve=1.7, click=0.5, strike="wood", click_f=2600, click_t=0.012, drive=5)
_s("kick-disco", "Disco", "House", "disco funk nudisco", "A dead, taped-up kick close to the mic: four on the floor since 1975", f=64,
   sweep=6, sweep_t=0.014, snap=6, len=0.16, hold=0.01, curve=1.3, body=0.8, head=0.7, head_t=0.13, click=0.5, strike="felt",
   click_f=3800, click_t=0.012, comp=5, eq=((330, -4, 1), (90, 2, 1)), space="booth", room=0.12)

# ---- techno
_s("kick-techno-warehouse", "Warehouse", "Techno", "techno dark club", "Heavy, driven, with a concrete room behind it", f=46, sweep=22,
   sweep_t=0.021, snap=18, len=0.36, hold=0.045, curve=1.6, click=0.3, strike="noise", click_f=3000, drive=11, eq=(("lp", 8000),),
   space="ware", room=0.17)
_s("kick-techno-rumble", "Rumble", "Techno", "techno rumble hypnotic", "A dry hit, then its own low reverb rolling into the next beat",
   f=45, sweep=22, sweep_t=0.018, snap=20, len=0.24, hold=0.04, curve=1.9, click=0.32, strike="noise", click_f=3400, drive=9,
   sub=0.34, sub_len=0.36, sub_at=0.12, space="ware", room=0.55, gate=0.42)
_s("kick-techno-peak", "Peak Time", "Techno", "techno peak festival", "Hard front, dense body, built for the drop", f=49, sweep=26,
   sweep_t=0.02, snap=24, len=0.32, hold=0.06, curve=1.9, click=0.5, strike="plastic", click_f=3800, click_t=0.009, drive=13,
   snap_db=2)
_s("kick-techno-minimal", "Minimal", "Techno", "minimal microhouse", "A small, exact thud", f=55, sweep=16, sweep_t=0.01, snap=14,
   len=0.15, hold=0.022, curve=1.9, click=0.3, click_f=3500)
_s("kick-techno-hard", "Hard Techno", "Techno", "hard-techno schranz rave", "Clipped until the body is a square and the tail growls", f=50,
   sweep=25, sweep_t=0.024, snap=20, len=0.33, hold=0.06, curve=1.8, click=0.45, strike="noise", click_f=4500, drive=22,
   shape="clip", pre=((160, 3, 0.8),), eq=((300, -2, 1), ("lp", 11000)))
_s("kick-industrial", "Industrial", "Techno", "industrial ebm darkwave", "Metal on concrete: fuzzed, ringing, shut by a gate", f=55, sweep=20,
   sweep_t=0.018, snap=24, len=0.24, hold=0.03, curve=1.4, noise=0.5, noise_lo=400, noise_hi=4200, noise_t=0.05, click=0.6,
   strike="wood", click_f=1700, click_t=0.02, drive=20, shape="square", space="gated_short", room=0.35)

# ---- trance, hard dance
_s("kick-trance", "Trance", "Hard dance", "trance uplifting edm", "Clean, bright and long enough to roll at 138", f=50, sweep=27,
   sweep_t=0.017, snap=24, len=0.29, hold=0.05, curve=1.8, click=0.55, strike="plastic", click_f=5200, click_t=0.007, drive=6)
_s("kick-psy", "Psytrance", "Hard dance", "psytrance goa", "A laser-tight zap and a short low stump: leaves space for the rolling bass",
   f=51, sweep=38, sweep_t=0.0105, snap=22, snap_t=0.0015, len=0.15, hold=0.055, curve=2.4, click=0.25, click_f=9000, drive=3)
_s("kick-hardstyle", "Hardstyle", "Hard dance", "hardstyle euphoric", "The punch, then a screaming distorted tail at pitch", f=52,
   sweep=30, sweep_t=0.026, snap=16, len=0.36, hold=0.13, curve=2.0, click=0.5, strike="noise", click_f=3800, drive=27, shape="tube",
   pre=((55, -6, 0.9), (190, -5, 1), (430, 8, 0.9)), eq=((52, 4, 0.8), (240, -3, 1), (2600, 2, 0.8), ("lp", 12000)))
_s("kick-rawstyle", "Rawstyle", "Hard dance", "rawstyle hardstyle", "Uglier: the tail folds over itself", base="kick-hardstyle", f=49,
   shape="fold", drive=15, sweep=33, sweep_t=0.03, hold=0.12, pre=((60, -4, 1), (320, 7, 0.8)), eq=((50, 5, 0.8), ("lp", 9000)))
_s("kick-gabber", "Gabber", "Hard dance", "gabber hardcore rave", "A 909 destroyed: Rotterdam, 180 and up", f=56, sweep=26, sweep_t=0.032,
   snap=14, tri=0.3, len=0.3, hold=0.08, curve=1.7, click=0.6, strike="noise", click_f=4000, drive=32, shape="clip",
   pre=((250, 5, 0.7),), eq=(("lp", 10500), (55, 2, 1)))
_s("kick-euro", "Eurodance", "Hard dance", "eurodance 90s pop rave", "A loud nineties 909 through a sampler", base="kick-909", f=54, len=0.25,
   curve=1.7, click=0.75, click_f=5200, drive=9, crush=(12, 32000), snap_db=2)

# ---- bass music
_s("kick-dnb", "Drum & Bass", "Bass music", "dnb liquid jungle", "Punch at 100 Hz and a hard knock; out of the sub's way", f=59, sweep=17,
   sweep_t=0.013, snap=20, len=0.17, hold=0.028, curve=1.8, head=0.35, head_f=104, head_t=0.09, click=0.6, strike="plastic",
   click_f=3300, click_t=0.009, drive=7, comp=3)
_s("kick-neuro", "Neuro", "Bass music", "neurofunk dnb dark", "Layered and clipped, all front", base="kick-dnb", f=57, drive=15, shape="clip",
   sweep=22, snap=26, click=0.7, click_f=4200, len=0.16, snap_db=3, eq=((420, -3, 1), (110, 2, 1)))
_s("kick-jungle", "Jungle Break", "Bass music", "jungle breakbeat dnb", "Cut from an old break: boxy, papery, sampled at 22 k", f=72, sweep=5,
   sweep_t=0.01, snap=4, len=0.12, body=0.7, head=0.9, head_t=0.13, click=0.5, strike="felt", click_f=3000, noise=0.25, noise_lo=300,
   noise_hi=3500, noise_t=0.09, crush=(12, 22050), comp=6, space="wood", room=0.25)
_s("kick-dubstep", "Dubstep", "Bass music", "dubstep halftime trap", "Wide thud and a crack on top, alone on the one", f=50, sweep=24,
   sweep_t=0.02, snap=24, len=0.25, hold=0.045, curve=1.8, click=0.6, strike="plastic", click_f=3000, click_t=0.012, drive=10,
   comp=3, space="room", room=0.08)
_s("kick-bigbeat", "Big Beat", "Bass music", "breaks bigbeat", "A rock kick slammed into a sampler", f=60, sweep=9, sweep_t=0.014, snap=12,
   len=0.18, hold=0.015, head=0.7, head_t=0.16, click=0.55, strike="plastic", click_f=2800, drive=13, shape="tube", comp=6,
   crush=(12, 30000), space="garage", room=0.18)

# ---- hip-hop
_s("kick-boombap", "Boom Bap", "Hip-hop", "boombap hiphop 90s sp1200", "A dug-up kick, pitched down in a 12-bit sampler: thick and blunt", f=55,
   sweep=10, sweep_t=0.016, snap=9, len=0.21, hold=0.02, curve=1.5, head=0.6, head_f=70, head_t=0.14, click=0.45, strike="felt",
   click_f=2800, click_t=0.014, drive=8, shape="tube", crush=(12, 26040), comp=4, eq=(("lp", 7500),))
_s("kick-boombap-hard", "Boom Bap Hard", "Hip-hop", "boombap hiphop battle", "The same crate, hit harder and clipped", base="kick-boombap", f=60,
   drive=15, len=0.17, click=0.7, strike="wood", click_f=2200, snap_db=3)
_s("kick-lofi", "Lo-fi", "Hip-hop", "lofi chill study", "Soft-edged, dark, a little dusty", f=54, sweep=8, sweep_t=0.016, snap=4, len=0.2,
   hold=0.02, curve=1.4, head=0.35, head_f=72, head_t=0.12, click=0.25, strike="felt", click_f=1500, noise=0.08, noise_lo=900,
   noise_hi=5000, noise_t=0.09, drive=4, shape="tube", crush=(11, 20000), eq=(("lp", 3200), (120, 2, 1)))
_s("kick-trap", "Trap", "Hip-hop", "trap hiphop drill", "A short, hard kick to sit on top of an 808 bass", f=54, sweep=26, sweep_t=0.014, snap=24,
   len=0.16, hold=0.03, curve=2.0, click=0.6, strike="plastic", click_f=3600, click_t=0.008, drive=9, snap_db=2)
_s("kick-808-trap", "Trap 808", "Hip-hop", "808 trap bass", "Kick and bass in one: long, a little hair on it so phones hear it", f=43.65,
   sweep=20, sweep_t=0.009, snap=16, len=1.9, hold=0.1, curve=1.15, click=0.4, click_f=5000, drive=9, shape="tube")
_s("kick-808-drill", "Drill 808", "Hip-hop", "808 drill grime", "The trap 808 with a slide down into the note", base="kick-808-trap", f=46.25, sag=5,
   sag_t=0.07, len=1.3, drive=11)
_s("kick-808-phonk", "Phonk 808", "Hip-hop", "808 phonk memphis drift", "Clipped hard: the 808 is the hook", base="kick-808-trap", f=49, len=0.9,
   hold=0.14, curve=1.5, drive=24, shape="clip", pre=((140, 4, 0.8),), eq=(("lp", 7000),))
_s("kick-rnb", "R&B", "Hip-hop", "rnb neosoul pop", "Polite, deep and quick to leave", f=50, sweep=14, sweep_t=0.014, snap=10, len=0.23, hold=0.03,
   curve=1.7, click=0.28, strike="felt", click_f=3000, drive=3)

# ---- pop and eighties
_s("kick-pop", "Modern Pop", "Pop", "pop dance radio", "Sub, knock and air in balance; survives any speaker", f=52, sweep=21, sweep_t=0.016, snap=22,
   len=0.24, hold=0.035, curve=1.7, head=0.25, head_f=96, head_t=0.1, click=0.5, strike="plastic", click_f=4200, click_t=0.009, drive=6,
   comp=3)
_s("kick-electropop", "Electropop", "Pop", "electropop indie synthpop", "Snappy and plastic", f=58, sweep=20, sweep_t=0.012, snap=20, tri=0.4, len=0.18,
   hold=0.025, curve=1.7, click=0.45, click_f=6500, drive=7)
_s("kick-synthwave", "Synthwave", "Pop", "synthwave retrowave 80s", "A big sampled eighties kick in a gated room", f=55, sweep=15, sweep_t=0.018, snap=18,
   len=0.25, hold=0.025, curve=1.5, head=0.35, head_f=76, head_t=0.15, click=0.55, strike="plastic", click_f=3400, drive=6,
   space="gated_short", room=0.22, crush=(12, 32000))
_s("kick-arena80", "Arena 80s", "Pop", "80s rock ballad", "Huge, wide, cut off by the gate", base="kick-synthwave", f=52, len=0.3, space="gated", room=0.45,
   crush=None)

# ---- chip
_s("kick-chip", "8-bit", "Chip", "chiptune nes 8bit", "A console's triangle channel diving in steps", f=52, sweep=34, sweep_t=0.03, snap=0, tri=1.0,
   len=0.15, hold=0.06, curve=2.5, click=0.0, crush=(4, 22000), eq=(("lp", 9000),))
_s("kick-chip-pulse", "Handheld", "Chip", "chiptune gameboy", "A pulse wave dropped off a cliff", base="kick-chip", f=60, tri=0.0, drive=30, shape="clip",
   sweep=30, sweep_t=0.02, len=0.11, crush=(4, 16000))

# ---- acoustic
_s("kick-rock", "Rock", "Acoustic", "rock acoustic pop", "22-inch, a pillow in it, plastic beater, a room around it", f=58, body=0.75, sweep=6,
   sweep_t=0.012, snap=6, len=0.24, hold=0.012, head=0.85, head_t=0.27, click=0.6, strike="plastic", click_f=3000, click_t=0.011,
   noise=0.12, noise_lo=200, noise_hi=2500, comp=4, eq=((380, -5, 0.9), (75, 3, 1), (4200, 3, 1)), space="room", room=0.18)
_s("kick-metal", "Metal", "Acoustic", "metal djent hardcore", "All click and chest: survives double-kick at 220", f=62, body=0.9, sweep=9, sweep_t=0.01,
   snap=12, len=0.13, hold=0.012, curve=1.6, head=0.6, head_t=0.1, click=0.95, strike="plastic", click_f=4600, click_t=0.009, comp=6,
   eq=((400, -9, 0.7), (70, 4, 1), (5200, 6, 1)), space="booth", room=0.1)
_s("kick-funk", "Funk", "Acoustic", "funk soul breaks", "20-inch, tuned up, dry, one blanket", f=71, body=0.6, sweep=4, sweep_t=0.01, snap=4, len=0.14,
   head=0.95, head_t=0.15, click=0.5, strike="felt", click_f=3600, click_t=0.012, comp=4, eq=((420, -3, 1),), space="booth", room=0.18)
_s("kick-jazz", "Jazz", "Acoustic", "jazz brushes swing", "18-inch, both heads on, no hole: it sings a little, softly", f=74, body=0.35, sweep=2, sweep_t=0.02,
   snap=0, len=0.3, head=1.0, head_t=0.42, head_drop=0.8, click=0.28, strike="felt", click_f=1500, click_t=0.016, space="wood", room=0.25,
   eq=(("lp", 6000),))
_s("kick-dead70s", "Dead 70s", "Acoustic", "70s indie soul rock", "Tea towels and close mics", f=66, body=0.8, sweep=4, sweep_t=0.01, snap=3, len=0.12, hold=0.01,
   curve=1.5, head=0.6, head_t=0.08, click=0.5, strike="felt", click_f=2600, comp=5, drive=4, shape="tube", eq=((300, -3, 1), ("lp", 7500)))
_s("kick-arena", "Arena Rock", "Acoustic", "rock stadium anthem", "The rock kick heard from the back row", base="kick-rock", f=54, len=0.26, space="arena", room=0.3)
_s("kick-reggae", "One Drop", "Acoustic", "reggae dub ska", "Low, damped and round, on the three", f=53, body=0.95, sweep=6, sweep_t=0.016, snap=2, len=0.24, hold=0.02,
   curve=1.5, head=0.45, head_t=0.15, click=0.22, strike="felt", click_f=1600, eq=(("lp", 4500),), space="room", room=0.1)
_s("kick-country", "Barn", "Acoustic", "country folk americana western", "A big old drum, felt beater, wooden floor", f=60, body=0.6, sweep=3, sweep_t=0.016, snap=0,
   len=0.24, head=0.9, head_t=0.24, click=0.35, strike="felt", click_f=2000, space="wood", room=0.3)

# ---- cinematic
_s("kick-gran-cassa", "Gran Cassa", "Cinematic", "orchestral epic drama", "The orchestra's bass drum, soft mallet, in a hall", f=38, body=0.5, sweep=2, sweep_t=0.05, snap=0,
   len=1.3, head=1.0, head_f=44, head_t=1.2, head_drop=1.0, click=0.25, strike="felt", click_f=700, click_t=0.03, space="hall", room=0.35,
   eq=(("lp", 4000),))
_s("kick-taiko", "Taiko", "Cinematic", "epic taiko battle japanese", "A big barrel drum struck in the middle with a club", f=61, body=0.5, sweep=5, sweep_t=0.03, snap=0,
   len=0.6, head=1.0, head_t=0.7, head_drop=2.2, click=0.6, strike="wood", click_f=1300, click_t=0.022, noise=0.2, noise_lo=200,
   noise_hi=1800, noise_t=0.07, space="hall", room=0.3)
_s("kick-trailer", "Trailer Hit", "Cinematic", "trailer epic boss impact", "Several drums and a sub drop landing at once", f=40, sweep=22, sweep_t=0.045, snap=16, len=1.0, hold=0.08,
   curve=1.3, head=0.8, head_f=58, head_t=0.6, head_drop=3, noise=0.5, noise_lo=120, noise_hi=2600, noise_t=0.13, click=0.6, strike="wood",
   click_f=1500, click_t=0.02, drive=12, comp=4, space="hall", room=0.4)
_s("kick-heart", "Heartbeat", "Cinematic", "horror tension ambient", "Felt more than heard", f=42, sweep=5, sweep_t=0.03, snap=0, len=0.34, hold=0.03, curve=1.6, click=0.06,
   strike="felt", click_f=500, click_t=0.03, eq=(("lp", 320),))

# ==== snares ======================================================================================================

_s("snare-808", "808", "Machines", "808 hiphop electro trap", "Two soft tones and a puff of high noise", f=178, f2=1.85, tone=0.75, tone2=0.4, tone_t=0.11,
   tone2_t=0.08, drop=3, drop_t=0.006, wires=0.6, wire_t=0.15, wire_lo=1800, wire_mid=5000, wire_low=0.15, buzz=0, crack=0.2,
   strike="tick", crack_f=6000)
_s("snare-808-snappy", "808 Snappy", "Machines", "808 trap electro", "Snappy at full: more air than drum", base="snare-808", wires=1.0, wire_t=0.22, bright=1.1, tone=0.5)
_s("snare-909", "909", "Machines", "909 house techno rave", "A pitch-bent body and hard, bright noise", f=182, f2=1.82, tone=0.85, tone2=0.55, tone_t=0.1, tone2_t=0.07,
   drop=9, drop_t=0.011, tri=0.4, wires=0.85, wire_t=0.17, wire_lo=1500, wire_low=0.3, buzz=0, crack=0.4, strike="noise", crack_f=5000,
   drive=4)
_s("snare-909-tight", "909 Tight", "Machines", "909 tech-house techno", "Short and up front", base="snare-909", f=205, wire_t=0.1, tone_t=0.07, crack=0.6, snap_db=2)
_s("snare-909-rave", "909 Rave", "Machines", "909 rave hardcore breakbeat", "Overdriven, in a hall that is too big", base="snare-909", drive=13, wire_t=0.24, space="plate", room=0.3)
_s("snare-606", "606", "Machines", "606 acid electro", "Thin, papery, polite", f=210, f2=1.7, tone=0.45, tone2=0.2, tone_t=0.07, tone2_t=0.05, drop=2, wires=0.8, wire_t=0.12,
   wire_lo=2600, wire_low=0.0, buzz=0, crack=0.2, strike="tick")
_s("snare-cr78", "CR-78", "Machines", "cr78 retro synthpop", "A sneeze from 1978", f=230, tone=0.25, tone2=0.1, tone_t=0.05, wires=0.9, wire_t=0.11, wire_lo=2200, wire_hi=9000,
   wire_low=0.05, buzz=0, crack=0.1, eq=(("lp", 9500),))
_s("snare-linn", "LM-1", "Machines", "linn 80s pop funk", "Dry, woody, 8-bit: tuned down it made the eighties", f=196, tone=0.4, tone2=0.15, head=0.55, head_t=0.12, wires=0.85, wire_t=0.13,
   wire_low=0.6, crack=0.6, crush=(8, 28000), comp=3)
_s("snare-dmx", "DMX", "Machines", "dmx hiphop electro dancehall", "Fat, with a crunchy end", f=176, tone=0.55, tone2=0.25, head=0.45, head_t=0.14, wires=0.9, wire_t=0.18, wire_low=0.7,
   crack=0.55, crush=(8, 24000), drive=5)
_s("snare-707", "707", "Machines", "707 house 80s", "Clean, digital, mid-heavy", f=214, tone=0.35, head=0.5, head_t=0.1, wires=0.8, wire_t=0.14, wire_low=0.5, crack=0.6,
   crush=(8, 25000))
_s("snare-simmons", "Hexagon Pads", "Machines", "simmons 80s electro prog", "The eighties electronic snare: a dive and a cannon of noise", f=170, tone=0.9, tone2=0.3, tone_t=0.16,
   drop=16, drop_t=0.03, wires=0.9, wire_t=0.26, wire_lo=900, wire_low=0.7, buzz=0, crack=0.5, strike="noise", crack_f=3500, drive=5)

_s("snare-house", "House", "House", "house deep disco", "A small, crisp snare that lets the clap lead", f=208, tone=0.6, tone2=0.35, tone_t=0.07, wires=0.75, wire_t=0.12, bright=1.0, crack=0.45,
   space="booth", room=0.1)
_s("snare-garage", "UK Garage", "House", "garage 2step", "Tight, high and swung: half rim, half snare", f=246, f2=1.6, tone=0.6, tone2=0.5, tone_t=0.055, tone2_t=0.05, wires=0.6, wire_t=0.09, crack=0.8,
   strike="wood", crack_f=2600, crack_t=0.02, drive=4, space="room", room=0.12)
_s("snare-disco", "Disco", "House", "disco funk", "Fat, damped, tuned low: the 1978 backbeat", f=168, tone=0.3, tone2=0, head=0.8, head_t=0.16, wires=0.9, wire_t=0.16, wire_low=0.9, crack=0.5,
   comp=5, space="plate", room=0.12)

_s("snare-techno", "Techno", "Techno", "techno dark club", "Noise with a spine, in a dark room", f=190, tone=0.6, tone2=0.4, tone_t=0.08, wires=0.9, wire_t=0.13, wire_low=0.6, bright=0.6, buzz=0, crack=0.4,
   drive=9, space="ware", room=0.22)
_s("snare-industrial", "Industrial", "Techno", "industrial ebm", "A steel door", f=165, tone=0.5, ring=0.6, ring_f=410, ring_t=0.2, wires=0.9, wire_t=0.16, wire_low=0.9, crack=0.7, strike="wood",
   crack_f=1800, crack_t=0.03, drive=19, shape="square", space="gated", room=0.4)
_s("snare-trance", "Trance", "Hard dance", "trance edm", "Bright, wide and sharp", f=205, tone=0.6, tone2=0.4, wires=0.9, wire_t=0.17, bright=1.2, crack=0.6, clap=0.35, drive=4, space="plate", room=0.2)
_s("snare-edm", "Festival", "Hard dance", "edm bigroom festival", "Layered: a body at 200, a crack at 2 k, a tail for the drop", f=200, tone=0.95, tone2=0.4, tone_t=0.11, drop=10, wires=0.95, wire_t=0.24, bright=1.1,
   crack=0.8, clap=0.5, drive=8, comp=4, space="plate", room=0.25)
_s("snare-hardcore", "Hardcore", "Hard dance", "gabber hardcore hardstyle", "Distorted flat", base="snare-909", drive=24, shape="clip", wire_t=0.19, crack=0.7)

_s("snare-dnb", "Drum & Bass", "Bass music", "dnb liquid", "A 200 Hz punch and a crack you can duck a bass with", f=204, f2=1.7, tone=1.0, tone2=0.35, tone_t=0.095, tone2_t=0.05, drop=8, drop_t=0.009, head=0.3,
   head_t=0.1, wires=0.75, wire_t=0.15, bright=1.0, crack=0.9, drive=8, comp=4, snap_db=2, space="room", room=0.1)
_s("snare-neuro", "Neuro", "Bass music", "neurofunk dnb dark", "Tighter and clipped", base="snare-dnb", f=212, drive=16, shape="clip", wire_t=0.12, snap_db=3, ring=0.25, ring_f=900, ring_t=0.09)
_s("snare-jungle", "Jungle Break", "Bass music", "jungle breakbeat dnb", "High, papery and ringing, from an old break pitched up", f=262, tone=0.15, tone2=0, head=0.8, head_t=0.2, ring=0.25, ring_f=930, ring_t=0.13,
   wires=0.95, wire_t=0.2, wire_low=0.6, crack=0.6, crush=(12, 22050), comp=7, space="wood", room=0.28)
_s("snare-dubstep", "Dubstep", "Bass music", "dubstep halftime", "The half-time snare: huge body, long bright tail", f=186, tone=1.1, tone2=0.4, tone_t=0.14, drop=10, drop_t=0.012, wires=0.9, wire_t=0.28, bright=1.1,
   crack=0.9, clap=0.4, drive=11, comp=5, snap_db=2, space="hall", room=0.2)
_s("snare-bigbeat", "Big Beat", "Bass music", "breaks bigbeat", "A rock snare flattened by a compressor", f=188, tone=0.3, head=0.8, head_t=0.22, wires=1.0, wire_t=0.2, wire_low=0.8, crack=0.6, drive=11,
   shape="tube", comp=8, crush=(12, 30000), space="garage", room=0.3)

_s("snare-boombap", "Boom Bap", "Hip-hop", "boombap hiphop 90s sp1200", "A chopped record snare: crunchy, mid-heavy, unapologetic", f=192, tone=0.3, tone2=0.1, head=0.8, head_t=0.17, wires=0.95, wire_t=0.16, wire_low=0.9,
   bright=0.7, crack=0.75, drive=9, shape="tube", crush=(12, 26040), comp=5, eq=((900, 2, 0.8), ("lp", 9500)), space="room", room=0.14)
_s("snare-boombap-crack", "Boom Bap Crack", "Hip-hop", "boombap hiphop battle", "Tuned up, rimshot in it", base="snare-boombap", f=244, ring=0.4, ring_f=820, ring_t=0.09, crack=1.0, wire_t=0.12)
_s("snare-lofi", "Lo-fi", "Hip-hop", "lofi chill", "Soft and dusty, brushed with noise", f=184, tone=0.35, tone2=0.1, tone_t=0.08, head=0.4, head_t=0.1, wires=0.8, wire_t=0.13, wire_low=0.8, bright=0.35, crack=0.3,
   crush=(11, 20000), drive=3, shape="tube", eq=(("lp", 5200),), space="room", room=0.15)
_s("snare-trap", "Trap", "Hip-hop", "trap hiphop", "Sharp and high with a tail of air", f=238, f2=1.5, tone=0.8, tone2=0.4, tone_t=0.07, drop=9, drop_t=0.007, wires=0.85, wire_t=0.17, wire_lo=2200, wire_low=0.2, bright=1.2,
   buzz=0, crack=0.8, drive=6, snap_db=2, clap=0.25)
_s("snare-drill", "Drill", "Hip-hop", "drill grime", "Short, hollow, off the grid", f=292, f2=1.45, tone=0.8, tone2=0.5, tone_t=0.055, wires=0.55, wire_t=0.09, crack=0.9, strike="wood", crack_f=3000, drive=6,
   space="room", room=0.12)
_s("snare-phonk", "Phonk", "Hip-hop", "phonk memphis", "Tape-worn Memphis", base="snare-808-snappy", drive=14, shape="tube", crush=(11, 20000), wire_t=0.17, clap=0.4, eq=(("lp", 8000),))
_s("snare-rnb", "R&B", "Hip-hop", "rnb neosoul", "Fat, late, half a finger snap", f=172, tone=0.5, head=0.5, head_t=0.11, wires=0.7, wire_t=0.15, wire_low=0.8, bright=0.6, crack=0.5, clap=0.35, drive=4, shape="tube",
   space="plate", room=0.12)

_s("snare-pop", "Modern Pop", "Pop", "pop dance radio", "Snare, clap and a thud, mixed into one", f=196, tone=0.75, tone2=0.3, head=0.35, head_t=0.1, wires=0.85, wire_t=0.17, bright=1.0, crack=0.7, clap=0.45, drive=5, comp=4,
   space="plate", room=0.15)
_s("snare-electropop", "Electropop", "Pop", "electropop indie synthpop", "Plastic and punchy", f=222, tone=0.8, tone2=0.5, tri=0.6, tone_t=0.08, wires=0.8, wire_t=0.13, buzz=0, crack=0.5, drive=7)
_s("snare-synthwave", "Gated 80s", "Pop", "synthwave 80s retrowave", "The gated snare: a wall of room, then nothing", f=182, tone=0.6, tone2=0.3, head=0.5, head_t=0.16, wires=0.95, wire_t=0.2, wire_low=0.7, crack=0.6, drive=4,
   comp=4, space="gated", room=0.75)
_s("snare-synthwave-short", "Gated Short", "Pop", "synthwave 80s pop", "The same trick at a faster tempo", base="snare-synthwave", space="gated_short", room=0.55, f=200)

_s("snare-chip", "8-bit", "Chip", "chiptune nes 8bit", "A console's noise channel, two steps", f=220, tone=0.35, tone2=0, tri=1.0, tone_t=0.05, drop=12, wires=1.0, wire_t=0.13, wire_low=1.0, buzz=0, late=0, crack=0,
   curve=1.4, crush=(4, 14000))
_s("snare-chip-short", "Handheld", "Chip", "chiptune gameboy", "Shorter and grittier", base="snare-chip", wire_t=0.07, crush=(3, 9000))

_s("snare-rock", "Rock", "Acoustic", "rock acoustic pop", "14 by 6.5 brass, hit in the middle, a live room", f=186, tone=0.2, tone2=0, head=0.95, head_t=0.3, ring=0.22, ring_f=640, ring_t=0.16, wires=1.0, wire_t=0.26, wire_low=0.7,
   crack=0.7, comp=4, eq=((200, 2, 1), (450, -2, 1.2), (5000, 2, 1)), space="room", room=0.28)
_s("snare-metal", "Metal", "Acoustic", "metal djent hardcore", "A tight steel shell with a cannon behind it", f=214, tone=0.35, head=0.85, head_t=0.2, ring=0.35, ring_f=760, ring_t=0.13, wires=0.9, wire_t=0.19, crack=1.0, comp=7,
   drive=5, eq=((210, 3, 1), (500, -4, 1), (4500, 3, 1)), space="garage", room=0.25)
_s("snare-funk", "Funk", "Acoustic", "funk soul breaks", "Tight and high, wires choked: every ghost note speaks", f=248, tone=0.1, tone2=0, head=0.9, head_t=0.16, ring=0.3, ring_f=880, ring_t=0.1, wires=0.9, wire_t=0.15, wire_low=0.5,
   crack=0.7, comp=3, space="booth", room=0.2)
_s("snare-jazz", "Jazz", "Acoustic", "jazz swing", "A maple 5-inch, open and sensitive", f=222, tone=0, tone2=0, head=0.9, head_t=0.34, ring=0.18, ring_f=700, ring_t=0.22, wires=0.85, wire_t=0.25, wire_low=0.5, bright=0.7, crack=0.4,
   space="wood", room=0.28)
_s("snare-brush", "Brush Tap", "Acoustic", "jazz ballad brushes", "Wire brushes on a coated head", f=218, tone=0, tone2=0, head=0.25, head_t=0.12, wires=0.9, wire_t=0.15, wire_low=0.5, bright=0.7, late=0.012, crack=0.12, strike="noise",
   crack_f=4000, crack_t=0.02, buzz=0.1, level=-3, space="wood", room=0.25)
_s("snare-dead70s", "Dead 70s", "Acoustic", "70s indie soul rock", "Wallet on the head: a low, dry thud", f=160, tone=0.35, tone2=0, tone_t=0.08, head=0.8, head_t=0.08, wires=0.85, wire_t=0.12, wire_low=1.0, bright=0.45, crack=0.45, comp=5,
   drive=3, shape="tube", eq=(("lp", 9000),))
_s("snare-arena", "Arena Rock", "Acoustic", "rock stadium anthem ballad", "Deep shell, big hall", base="snare-rock", f=170, wire_t=0.26, space="arena", room=0.42)
_s("snare-piccolo", "Piccolo", "Acoustic", "ska reggae funk rnb", "Three inches deep and tuned to crack", f=305, tone=0, tone2=0, head=0.8, head_t=0.18, ring=0.45, ring_f=1050, ring_t=0.14, wires=0.85, wire_t=0.14, crack=0.9, space="room", room=0.15)
_s("snare-country", "Train Beat", "Acoustic", "country folk americana western", "Light sticks, loose wires, wooden walls", f=206, tone=0, tone2=0, head=0.7, head_t=0.22, wires=1.0, wire_t=0.2, buzz=0.55, crack=0.45, space="wood", room=0.25)
_s("snare-march", "Field Drum", "Cinematic", "military march orchestral", "A deep field drum outdoors", f=176, tone=0, tone2=0, head=0.8, head_t=0.24, wires=1.0, wire_t=0.26, wire_low=0.6, buzz=0.6, crack=0.6, space="hall", room=0.22)
_s("snare-trailer", "Trailer Hit", "Cinematic", "trailer epic boss", "Snare, clap and a slammed door in a hall", f=150, tone=0.9, tone_t=0.18, head=0.7, head_t=0.25, wires=0.9, wire_t=0.32, wire_low=1.0, crack=0.9, strike="wood",
   crack_f=1900, crack_t=0.03, clap=0.5, drive=11, comp=5, space="hall", room=0.45)

# ---- rims and sticks
_s("rim-808", "808 Rim", "Machines", "808 electro reggaeton", "A tick with two tones in it", voice="perc", f=1667, ratios=(0.273, 1.0), amps=(0.5, 1.0), len=0.028, tilt=0, click=0.4)
_s("rim-909", "909 Rim", "Machines", "909 techno house", "Hard and metallic", voice="perc", f=500, ratios=(0.44, 1, 1.68), amps=(0.6, 1, 0.8), len=0.035, tilt=0, click=0.5, drive=12)
_s("rim-cross", "Cross Stick", "Acoustic", "jazz ballad reggae rnb bossa", "The stick laid across the head and clicked on the rim", voice="perc", f=980, ratios=(0.42, 1, 1.73, 2.6), amps=(0.45, 1, 0.5, 0.25),
   len=0.06, tilt=0.5, click=0.7, strike="wood", click_f=3400, click_t=0.012, space="room", room=0.15)
_s("rim-shot", "Rimshot", "Acoustic", "rock funk ska", "Head and rim at once", f=235, tone=0, tone2=0, head=0.8, head_t=0.14, ring=0.9, ring_f=870, ring_t=0.12, wires=0.7, wire_t=0.13, crack=1.1, space="room", room=0.2)
_s("rim-wood", "Wood Tick", "House", "garage house afro minimal", "Dry and small", voice="perc", f=1250, ratios=(1, 1.62), amps=(1, 0.5), len=0.035, tilt=0.5, click=0.5, strike="wood", click_f=2800)
_s("rim-dusty", "Dusty Rim", "Hip-hop", "lofi boombap rnb", "A cross stick from a worn record", base="rim-cross", crush=(11, 20000), eq=(("lp", 5500),))
_s("rim-chip", "8-bit Tick", "Chip", "chiptune", "One blip", voice="perc", f=1800, square=1.0, ratios=(1,), amps=(1,), len=0.03, click=0, crush=(4, 16000))

# ---- claps and snaps
_s("clap-808", "808", "Machines", "808 hiphop electro house", "The clap: three hands and a room, in noise", lo=800, hi=1900, len=0.17, hands=4, wide=0.0, top=0.3)
_s("clap-909", "909", "Machines", "909 house techno", "Brighter and longer", lo=950, hi=2700, len=0.22, top=0.6, tail=0.6, wide=0.0)
_s("clap-707", "707", "Machines", "707 house 80s", "Dry and grainy", lo=900, hi=3000, len=0.11, tail=0.4, crush=(8, 25000), wide=0.0)
_s("clap-house", "House", "House", "house deep disco", "Wide, tight, a plate behind it", lo=900, hi=3200, len=0.14, tail=0.45, wide=0.6, space="plate", room=0.15)
_s("clap-tight", "Tight", "House", "tech-house minimal garage", "One smack", hands=2, gap=0.007, lo=1000, hi=3600, len=0.07, tail=0.3, wide=0.3)
_s("clap-techno", "Techno", "Techno", "techno dark", "Low, dark, driven, in a concrete room", lo=600, hi=1900, len=0.16, top=0.25, drive=9, space="ware", room=0.3)
_s("clap-trap", "Trap", "Hip-hop", "trap drill", "Sharp, layered, short", hands=3, gap=0.008, lo=1100, hi=3800, len=0.13, top=0.8, body=0.3, body_f=500, drive=5, wide=0.4, snap_db=2)
_s("clap-boombap", "Boom Bap", "Hip-hop", "boombap lofi hiphop", "Real hands, cheap sampler", hands=3, gap=0.012, loose=0.4, lo=650, hi=2400, len=0.13, top=0.3, body=0.5, crush=(12, 22000), drive=4)
_s("clap-festival", "Festival", "Hard dance", "edm bigroom trance pop", "Stacked and wide", hands=4, lo=900, hi=4000, len=0.28, top=0.9, wide=0.8, body=0.4, drive=6, space="plate", room=0.35)
_s("clap-80s", "Gated 80s", "Pop", "synthwave 80s", "Claps in a gated room", lo=850, hi=3000, len=0.16, space="gated", room=0.6, wide=0.5)
_s("clap-crowd", "Crowd", "Acoustic", "pop folk stomp anthem", "Twelve people who nearly agree", people=12, scatter=0.028, hands=1, lo=700, hi=2800, len=0.05, tail=0.35, body=0.6, wide=0.8, space="wood", room=0.35)
_s("clap-hands", "Two Hands", "Acoustic", "flamenco funk gospel", "One person, close", hands=1, lo=800, hi=2900, len=0.05, tail=0.4, body=0.8, body_f=560, space="room", room=0.25)
_s("clap-chip", "8-bit", "Chip", "chiptune", "Noise in three steps", hands=3, gap=0.014, lo=700, hi=6000, len=0.08, crush=(3, 11000), wide=0.0)
_s("clap-snap", "Finger Snap", "Pop", "snap rnb pop trap jazz", "Fingers, with the pop at 2 k", hands=1, burst=0.006, lo=1700, hi=3100, len=0.045, tail=0.25, body=0.5, body_f=1150, top=0.4, space="plate", room=0.2)
_s("clap-snap-stack", "Snap Stack", "Hip-hop", "snap trap rnb", "Several snaps a hair apart", base="clap-snap", people=4, scatter=0.016, wide=0.7)

# ==== hats ========================================================================================================

_s("hat-808", "808", "Machines", "808 hiphop electro trap", "Six square waves through a high band: crisp and synthetic", lo=7200, len=0.08, metal=1.0, noise=0.12, mid=0.12,
   open=dict(len=0.75), pedal=dict(len=0.12, tick=0.1))
_s("hat-909", "909", "Machines", "909 house techno trance", "Brighter, grainier, more like a cymbal", lo=6200, metal=0.6, noise=0.7, mid=0.4, len=0.11, plate=0.6, crush=(8, 32000),
   open=dict(len=1.1, sizzle=0.4), pedal=dict(len=0.14))
_s("hat-606", "606", "Machines", "606 acid electro indie", "Thin silver", src="606", lo=8000, metal=1.0, noise=0.2, mid=0.05, len=0.07, open=dict(len=0.75), pedal=dict(len=0.1))
_s("hat-cr78", "CR-78", "Machines", "cr78 retro synthpop", "A soft tss with a tone in it", src="cr", lo=6000, hi=11000, metal=0.7, noise=0.5, len=0.08, tick=0.05, open=dict(len=0.6), pedal=dict(len=0.1))
_s("hat-linn", "LM-1", "Machines", "linn 80s pop funk dmx", "A sampled hat with its top missing", lo=5200, hi=12500, metal=0.0, noise=0.4, plate=1.0, len=0.12, crush=(8, 26000), open=dict(len=0.95), pedal=dict(len=0.1, foot=0.5))
_s("hat-house", "House", "House", "house disco deep", "A shuffling, silky top", lo=7600, metal=0.45, noise=0.8, len=0.085, plate=0.5, wide=0.25, open=dict(len=0.8, sizzle=0.5), pedal=dict(len=0.1))
_s("hat-tech", "Tech House", "House", "tech-house minimal garage", "Tight, dry, clicking", lo=8200, metal=0.6, noise=0.5, len=0.05, tick=0.5, open=dict(len=0.5), pedal=dict(len=0.065))
_s("hat-techno", "Techno", "Techno", "techno dark industrial", "Driven noise with metal in it", lo=6400, hi=13000, metal=0.7, noise=0.7, mid=0.5, len=0.07, drive=10, open=dict(len=0.6, curve=1.3), pedal=dict(len=0.09))
_s("hat-industrial", "Rust", "Techno", "industrial ebm", "Scraped steel", src="cr", f=1.3, lo=3500, hi=12000, metal=1.0, noise=0.4, mid=0.8, len=0.09, drive=18, shape="square", open=dict(len=0.55), pedal=dict(len=0.11))
_s("hat-trance", "Trance", "Hard dance", "trance edm hardstyle", "Bright and wide: made for the offbeat", lo=8000, metal=0.4, noise=1.0, len=0.07, wide=0.5, plate=0.4, open=dict(len=0.7, curve=1.3, sizzle=0.5), pedal=dict(len=0.09))
_s("hat-dnb", "Drum & Bass", "Bass music", "dnb neuro jungle", "Crisp, quick, a little dirty", lo=7000, metal=0.25, noise=0.6, plate=0.9, len=0.08, tick=0.45, drive=5, open=dict(len=0.7, sizzle=0.5), pedal=dict(len=0.08, foot=0.4))
_s("hat-break", "Old Break", "Bass music", "jungle breaks bigbeat boombap", "Washy, crunchy, off a record", lo=3800, hi=10500, metal=0, noise=0.6, plate=1.0, len=0.17, crush=(12, 22050), open=dict(len=1.05, sizzle=0.9), pedal=dict(len=0.12, foot=0.8))
_s("hat-boombap", "Boom Bap", "Hip-hop", "boombap hiphop", "Short, dark and gritty", lo=4500, hi=11000, metal=0, noise=0.4, plate=1.0, len=0.11, crush=(12, 26040), drive=4, open=dict(len=0.85, sizzle=0.7), pedal=dict(len=0.1, foot=0.7))
_s("hat-lofi", "Lo-fi", "Hip-hop", "lofi chill rnb", "Rolled-off and soft", lo=4200, hi=8500, metal=0, noise=0.6, plate=0.8, len=0.09, tick=0.1, crush=(11, 20000), open=dict(len=0.75), pedal=dict(len=0.09))
_s("hat-trap", "Trap", "Hip-hop", "trap drill hiphop", "Tiny and exact, for rolls in thirty-seconds", lo=8800, metal=0.9, noise=0.25, mid=0.05, len=0.05, tick=0.4, open=dict(len=0.6), pedal=dict(len=0.07))
_s("hat-pop", "Modern Pop", "Pop", "pop dance electropop", "Clean and airy", lo=7800, metal=0.3, noise=0.7, plate=0.6, len=0.07, wide=0.3, open=dict(len=0.75, sizzle=0.5), pedal=dict(len=0.08))
_s("hat-chip", "8-bit", "Chip", "chiptune nes gameboy", "The noise channel, blinked", lo=5000, metal=0, noise=1.0, mid=0.4, len=0.035, tick=0, curve=1.5, crush=(4, 22000), open=dict(len=0.16), pedal=dict(len=0.05))
_s("hat-rock", "Rock", "Acoustic", "rock metal pop", "14-inch, medium-heavy, struck on the edge", lo=3400, metal=0, noise=0.25, mid=0.1, plate=1.2, plate_n=130, len=0.24, tick=0.5, space="room", room=0.1,
   open=dict(len=2.2, sizzle=1.1), pedal=dict(len=0.16, foot=1.0, tick=0))
_s("hat-metal", "Metal", "Acoustic", "metal djent hardcore", "Heavier and louder", base="hat-rock", f=0.9, len=0.17, tick=0.7, drive=4, comp=3, open=dict(len=1.9, sizzle=1.3))
_s("hat-funk", "Funk", "Acoustic", "funk soul disco breaks", "13-inch and tight: sixteenths stay clear", f=1.15, lo=4600, metal=0, noise=0.2, plate=1.2, plate_n=110, len=0.13, tick=0.5, space="booth", room=0.1,
   open=dict(len=1.2, sizzle=0.8), pedal=dict(len=0.1, foot=1.0, tick=0))
_s("hat-jazz", "Jazz", "Acoustic", "jazz swing brushes ballad", "Thin old hats; the foot does the talking", f=0.92, lo=3000, hi=13000, metal=0, noise=0.12, plate=1.2, plate_n=140, len=0.3, tick=0.3, space="wood", room=0.18,
   open=dict(len=2.0, sizzle=0.6), pedal=dict(len=0.18, foot=1.3, tick=0))
_s("hat-country", "Loose", "Acoustic", "country folk indie reggae", "Slightly open, slightly tired", base="hat-rock", len=0.32, sizzle=0.35, tick=0.3)

# ==== toms ========================================================================================================
# f is the middle tom; the six tom notes are spread around it

_s("tom-808", "808", "Machines", "808 electro hiphop trap", "Round, singing, slightly falling", f=122, sweep=4, sweep_t=0.03, snap=0, len=0.42, noise=0.1, click=0.15, strike="tick")
_s("tom-909", "909", "Machines", "909 house techno trance rave", "Punchier, with a bend", f=118, sweep=11, sweep_t=0.035, snap=12, tri=0.3, len=0.34, hold=0.02, curve=1.3, noise=0.15, click=0.3, strike="noise", drive=4)
_s("tom-606", "606", "Machines", "606 acid cr78 retro", "Little boings", f=150, sweep=5, sweep_t=0.02, snap=0, len=0.24, noise=0.05, click=0.2, strike="tick")
_s("tom-linn", "LM-1", "Machines", "linn dmx 80s pop", "Tuned, sampled, famous on a certain purple record", f=112, sweep=5, len=0.3, head=0.6, head_t=0.42, click=0.45, crush=(8, 26000))
_s("tom-simmons", "Hexagon Pads", "Machines", "simmons 80s synthwave", "Pyooo: the eighties in one fill", f=102, sweep=19, sweep_t=0.11, snap=6, len=0.46, hold=0.03, curve=1.3, noise=0.35, noise_t=0.05, click=0.4, strike="noise", drive=3)
_s("tom-gated", "Gated 80s", "Pop", "synthwave 80s rock ballad", "In the air", f=100, sweep=5, len=0.4, head=0.8, head_t=0.7, click=0.5, space="gated", room=0.6, comp=3)
_s("tom-techno", "Techno", "Techno", "techno dark industrial tribal", "Low, short and rolling", f=92, sweep=9, sweep_t=0.02, snap=8, len=0.23, hold=0.025, curve=1.6, noise=0.12, click=0.25, drive=9, space="ware", room=0.18)
_s("tom-club", "Club", "Hard dance", "edm trance pop dnb", "Tight and punchy", f=125, sweep=12, sweep_t=0.022, snap=14, len=0.26, hold=0.03, curve=1.6, head=0.3, head_t=0.2, click=0.5, strike="plastic", drive=6)
_s("tom-boombap", "Sampled", "Hip-hop", "boombap lofi jungle breaks", "Off a record, 12 bits", f=108, sweep=3, len=0.24, head=0.9, head_t=0.28, click=0.4, crush=(12, 24000), drive=5, eq=(("lp", 6500),), space="room", room=0.15)
_s("tom-chip", "8-bit", "Chip", "chiptune", "Triangle channel, falling", f=135, sweep=17, sweep_t=0.06, snap=0, tri=1.0, len=0.17, hold=0.06, curve=2.2, noise=0, click=0, crush=(4, 22000))
_s("tom-rock", "Rock", "Acoustic", "rock metal pop", "Maple, coated heads, a live room", f=108, tone=0.35, sweep=3, snap=0, len=0.38, head=1.0, head_t=0.75, click=0.5, comp=3, eq=((400, -4, 0.9),), space="room", room=0.25)
_s("tom-metal", "Metal", "Acoustic", "metal djent", "Attack first", base="tom-rock", f=100, head_t=0.5, click=0.9, strike="plastic", click_f=3600, comp=6, eq=((420, -7, 0.8), (4200, 4, 1)), space="garage", room=0.2)
_s("tom-jazz", "Jazz", "Acoustic", "jazz swing funk soul country", "Small sizes tuned up, open", f=142, tone=0.1, len=0.3, head=1.0, head_t=0.85, head_drop=0.9, click=0.35, space="wood", room=0.25)
_s("tom-roto", "Roto", "Acoustic", "prog funk rock", "Shell-less, pitched and dry", f=168, tone=0.3, len=0.3, head=1.0, head_t=0.5, head_drop=2.4, click=0.55)
_s("tom-epic", "Epic", "Cinematic", "epic trailer taiko battle", "Big drums in a big place", f=78, tone=0.4, sweep=5, len=0.6, head=1.0, head_t=0.8, head_drop=2.6, noise=0.25, noise_t=0.08, click=0.6, strike="wood", click_f=1500, click_t=0.02, drive=4,
   space="hall", room=0.35)
_s("tom-timpani", "Kettle", "Cinematic", "orchestral drama", "A kettledrum: a fifth and an octave over the note", voice="perc", f=110, ratios=(1, 1.5, 1.99, 2.44, 2.9),
   amps=(1, 0.75, 0.45, 0.25, 0.15), len=1.7, tilt=0.25, drop=0.35, drop_t=0.05, noise=0.25, noise_t=0.05, lo=80, hi=900, click=0.3, strike="felt", click_f=900,
   click_t=0.03, level=6, space="hall", room=0.3)

# ==== cymbals =====================================================================================================

_s("crash-808", "808", "Machines", "808 electro hiphop trap", "The box's cymbal: squares in three bands", machine=1.0, wash=0.15, len=2.4, wash_t=1.1, tick=0.1)
_s("crash-909", "909", "Machines", "909 house techno trance rave", "Six-bit bronze", wash=0.8, len=3.2, count=160, crush=(6, 30000), tick=0.3, seed=2)
_s("crash-linn", "LM-1", "Machines", "linn dmx 80s pop chiptune", "Cut short by the memory chip", len=1.3, wash_t=0.9, count=150, crush=(8, 24000), seed=3)
_s("crash-club", "Club", "House", "house edm trance pop", "White, wide, made to mark the eight bars", wash=1.1, wash_t=2.6, wash_lo=3800, len=3.2, count=150, tick=0.2, seed=4, space="plate", room=0.15)
_s("crash-dark", "Dark", "Techno", "techno dark industrial dub", "Low and rusty", size=1.3, len=3.2, wash=0.5, wash_lo=1500, drive=9, seed=5, eq=(("lp", 9000),), space="ware", room=0.25)
_s("crash-dusty", "Dusty", "Hip-hop", "boombap lofi jungle breaks", "Off a record", len=2.0, wash_t=1.4, crush=(11, 20000), seed=6, eq=(("lp", 7500),))
_s("crash-chip", "8-bit", "Chip", "chiptune", "Noise, let go", count=0, wash=1.0, wash_t=0.6, len=0.6, tick=0, crush=(4, 14000))
_s("crash-rock", "Rock 18", "Acoustic", "rock metal pop", "18-inch, medium: full and quick to open", len=4.6, wash=0.55, rise=0.009, seed=7, space="room", room=0.12)
_s("crash-bright", "Bright 16", "Acoustic", "pop funk metal", "16-inch, thin, splashy", size=0.82, len=3.4, peak=6500, wash=0.6, seed=8, space="room", room=0.1)
_s("crash-jazz", "Thin Dark 18", "Acoustic", "jazz swing ballad", "Hammered and smoky", size=1.15, len=4.4, peak=3600, wash=0.35, rise=0.014, seed=9, space="wood", room=0.15)
_s("crash-orchestral", "Orchestral Pair", "Cinematic", "orchestral epic drama", "Two 20-inch plates, let ring in a hall", size=1.1, len=6.0, wash=0.8, wash_t=3.2, rise=0.02, tick=0.1, seed=10, space="hall", room=0.3)
_s("ride-808", "Machine", "Machines", "808 909 electro techno", "A tight electronic ping", machine=0.8, len=1.1, wash=0.15, wash_t=0.4, ping=0.35, ping_f=4200, bell=dict(bell=0.9, bell_f=900, bell_t=0.5, machine=0.3))
_s("ride-909", "909", "Machines", "909 house techno trance", "The one that lifts the last eight bars", len=2.0, count=140, wash=0.35, wash_t=0.7, ping=0.5, ping_f=3600, crush=(6, 30000), seed=12, bell=dict(bell=0.8, bell_f=860))
_s("ride-rock", "Rock 20", "Acoustic", "rock metal pop country", "20-inch heavy: stick first, wash second", len=3.0, wash=0.18, ping=0.75, ping_f=3300, seed=13, space="room", room=0.1, bell=dict(bell=1.1, bell_f=820, ping=0.3))
_s("ride-jazz", "Jazz 22", "Acoustic", "jazz swing brushes lofi", "22-inch, dark, a dry tick over smoke", size=1.2, len=3.4, peak=3400, wash=0.2, ping=0.6, ping_f=2500, ping_t=0.22, seed=14, space="wood", room=0.15, bell=dict(bell=0.9, bell_f=690, ping=0.2))
_s("ride-dusty", "Dusty", "Hip-hop", "boombap lofi jungle breaks", "A jazz ride on worn vinyl", base="ride-jazz", len=1.8, crush=(11, 20000), eq=(("lp", 6500),))
_s("ride-chip", "8-bit", "Chip", "chiptune", "A ping and a hiss", count=0, wash=0.5, wash_t=0.2, len=0.2, ping=0.8, ping_f=2600, ping_t=0.12, tick=0, crush=(4, 16000), bell=dict(bell=1.0, bell_f=1300, bell_t=0.25))
_s("splash", "Splash 10", "Acoustic", "splash pop funk", "Ten inches, there and gone", size=0.6, len=1.3, peak=7500, wash=0.5, wash_t=0.7, seed=15, space="room", room=0.1)
_s("china", "China 18", "Acoustic", "china metal industrial", "Upside down and angry", size=0.95, len=2.2, peak=3800, wash=0.6, trash=0.5, seed=16, space="room", room=0.12)

# ==== percussion ==================================================================================================

_s("cowbell-808", "808 Cowbell", "Machines", "808 electro phonk", "540 and 800 Hz: you know this one", f=540, ratios=(1, 1.4815), amps=(1, 1), square=1.0, len=0.32, click=0)
_s("cowbell", "Cowbell", "Acoustic", "latin rock funk", "Steel, struck on the mouth", f=562, ratios=(1, 1.51, 2.63, 3.7), amps=(0.8, 1, 0.4, 0.3), len=0.22, click=0.6, strike="wood", space="room", room=0.1)
_s("cowbell-phonk", "Phonk Cowbell", "Hip-hop", "phonk drift", "The cowbell as a lead: play it up and down the keys", base="cowbell-808", drive=16, shape="clip", len=0.5)
_s("tambourine", "Tambourine", "Acoustic", "pop soul folk", "Jingles and a hand", f=0, len=0.02, grains=46, spread_t=0.13, grain_t=0.03, noise=0.5, noise_t=0.1, lo=6500, hi=13500, click=0.15, wide=0.5)
_s("shaker", "Shaker", "Acoustic", "pop latin house", "Seeds in a tube: the push, then the hit", f=0, len=0.02, noise=1.0, attack=0.022, noise_t=0.055, lo=5200, hi=13000, grains=24, spread_t=0.06, grain_t=0.004, click=0)
_s("shaker-808", "808 Maraca", "Machines", "808 electro", "A tick of filtered noise", f=0, len=0.02, noise=1.0, noise_t=0.04, lo=6000, hi=15000, click=0)
_s("cabasa", "Cabasa", "Acoustic", "latin lounge", "Steel beads on a cylinder", f=0, len=0.02, noise=0.8, attack=0.012, noise_t=0.07, lo=6500, hi=14000, grains=40, spread_t=0.08, grain_t=0.003, click=0)
_s("claves", "Claves", "Acoustic", "latin son salsa", "Two sticks of rosewood", f=2480, ratios=(1, 2.01), amps=(1, 0.12), len=0.085, click=0.2)
_s("claves-808", "808 Claves", "Machines", "808 electro minimal", "A pure tick at 2.5 k", f=2500, len=0.045, click=0.05)
_s("woodblock", "Wood Block", "Acoustic", "latin orchestral playful", "Hollow and dry", f=930, ratios=(1, 1.72, 2.85), amps=(1, 0.5, 0.2), len=0.07, click=0.5, strike="wood")
_s("triangle", "Triangle", "Acoustic", "latin orchestral", "Struck and left", f=1240, ratios=(1, 2.63, 4.24, 5.9, 7.4), amps=(0.35, 0.7, 1, 0.7, 0.4), len=1.3, tilt=0.12, click=0.15, space="room", room=0.12)
_s("conga", "Congas", "Acoustic", "latin salsa funk afro", "Skin over a barrel", f=232, ratios=(1, 1.59, 2.14, 2.9), amps=(1, 0.35, 0.22, 0.12), len=0.26, tilt=0.7, drop=1.6, drop_t=0.02, noise=0.22, noise_t=0.02, lo=900, hi=5000, click=0.45,
   strike="felt", click_f=3000, space="room", room=0.14)
_s("conga-808", "808 Congas", "Machines", "808 electro", "Toms, but higher", f=230, len=0.2, drop=1.5, click=0.12)
_s("bongo", "Bongos", "Acoustic", "latin beat afro", "Small, high and quick", f=395, ratios=(1, 1.59, 2.3, 3.1), amps=(1, 0.4, 0.25, 0.12), len=0.13, tilt=0.6, drop=1.2, noise=0.2, noise_t=0.012, lo=1500, hi=7000, click=0.5, strike="felt",
   click_f=4200, space="room", room=0.12)
_s("timbale", "Timbales", "Acoustic", "latin salsa reggae", "Steel shells, thin heads", f=330, ratios=(1, 1.59, 2.14, 2.65, 3.6, 4.9), amps=(1, 0.6, 0.5, 0.4, 0.35, 0.25), len=0.34, tilt=0.25, drop=0.8, click=0.7, strike="stick", click_f=4000,
   space="room", room=0.18)
_s("agogo", "Agogô", "Acoustic", "latin samba", "Two cones of iron", f=910, ratios=(1, 1.56, 2.41, 3.3), amps=(1, 0.5, 0.35, 0.2), len=0.3, tilt=0.4, click=0.4, strike="wood")
_s("guiro", "Güiro", "Acoustic", "latin cumbia", "A stick down a notched gourd", f=0, len=0.02, grains=17, rasp=1.0, spread_t=0.13, grain_t=0.006, lo=2200, hi=4800, click=0)
_s("vibraslap", "Vibraslap", "Acoustic", "latin western spooky", "Teeth rattling in a box", f=0, len=0.02, grains=26, rasp=1.0, fade=1.6, spread_t=0.8, grain_t=0.014, lo=2300, hi=3300, click=0.3, strike="wood")
_s("perc-chip", "8-bit Percussion", "Chip", "chiptune", "One pulse, any pitch", f=700, square=1.0, len=0.06, click=0, crush=(4, 16000))
_s("perc-metal", "Pipe", "Techno", "industrial techno", "A length of scaffolding", f=430, ratios=(1, 2.76, 5.4, 8.93), amps=(1, 0.8, 0.5, 0.3), len=0.4, tilt=0.5, click=0.7, strike="wood", drive=8, space="ware", room=0.3)

PERC_NAMES = ("tambourine", "cowbell", "shaker", "cabasa", "claves", "woodblock", "triangle", "conga", "bongo", "timbale", "agogo",
              "guiro", "vibraslap")

# ==== kits ========================================================================================================

_PERC = {  # the percussion a kit comes with unless it says otherwise: real things, a machine's, a console's
    "hand": {n: n for n in PERC_NAMES},
    "box": {**{n: n for n in PERC_NAMES}, "cowbell": "cowbell-808", "shaker": "shaker-808", "claves": "claves-808", "conga": "conga-808"},
    "chip": {**{n: ("perc-chip", {"tune": t}) for n, t in zip(PERC_NAMES, (12, 4, 12, 12, 12, 7, 12, -7, 0, -3, 5, 9, 2))},
             "shaker": "hat-chip", "cabasa": "hat-chip", "tambourine": "hat-chip"},
}


def _k(id: str, name: str, style: str, about: str, perc: str = "hand", all: dict | None = None, **slots) -> None:
    KITS[id] = {"name": name, "style": style, "about": about, "all": all or {}, "slots": {**_PERC[perc], **slots}}


_BOX = dict(splash="splash", china="china")
_MACHINE = dict(_BOX, rim="rim-808", crash="crash-808", ride="ride-808")

# machines
_k("808", "808", "Machines", "The classic box: hip-hop, electro, pop", "box", kick="kick-808", snare="snare-808", clap="clap-808", hat="hat-808", tom="tom-808", **_MACHINE)
_k("909", "909", "Machines", "House and techno's drum machine", "box", kick="kick-909", snare="snare-909", clap="clap-909", hat="hat-909", tom="tom-909", **{**_MACHINE, "rim": "rim-909", "crash": "crash-909", "ride": "ride-909"})
_k("606", "606", "Machines", "Small and silver: acid, electro, indie", "box", kick="kick-606", snare="snare-606", clap="clap-808", hat="hat-606", tom="tom-606", **_MACHINE)
_k("cr78", "CR-78", "Machines", "Seventies preset box", "box", kick="kick-cr78", snare="snare-cr78", clap="clap-707", hat="hat-cr78", tom="tom-606", **_MACHINE)
_k("lm1", "LM-1", "Machines", "Early sampled drums: eighties pop and funk", kick="kick-linn", snare="snare-linn", clap="clap-707", hat="hat-linn", tom="tom-linn", crash="crash-linn", ride="ride-909", rim="rim-cross", **_BOX)
_k("dmx", "DMX", "Machines", "Early hip-hop and dancehall", kick="kick-dmx", snare="snare-dmx", clap="clap-808", hat="hat-linn", tom="tom-linn", crash="crash-linn", ride="ride-909", rim="rim-cross", **_BOX)
_k("707", "707", "Machines", "Chicago's digital box", "box", kick="kick-707", snare="snare-707", clap="clap-707", hat="hat-linn", tom="tom-linn", crash="crash-linn", ride="ride-909", rim="rim-909", **_BOX)
_k("hexagon", "Hexagon Pads", "Machines", "Eighties electronic pads", "box", kick="kick-simmons", snare="snare-simmons", clap="clap-80s", hat="hat-linn", tom="tom-simmons", crash="crash-linn", ride="ride-909", rim="rim-909", **_BOX)
# house
_k("deep-house", "Deep House", "House", "Round kick, silky hats, claps over snares", kick="kick-house-deep", kick2="kick-909", snare="snare-house", clap="clap-house", hat="hat-house", tom="tom-909", crash="crash-club", ride="ride-909", rim="rim-wood", **_BOX)
_k("tech-house", "Tech House", "House", "Dry, tight and knocking", "box", kick="kick-house-tech", kick2="kick-909-tight", snare="snare-909-tight", clap="clap-tight", hat="hat-tech", tom="tom-techno", crash="crash-club", ride="ride-909", rim="rim-wood", **_BOX)
_k("french-house", "Filter House", "House", "Disco records through a compressor", kick="kick-house-french", snare="snare-disco", clap="clap-909", hat="hat-house", tom="tom-909", crash="crash-909", ride="ride-909", rim="rim-909", **_BOX)
_k("afro-house", "Afro House", "House", "Skins, wood and a low kick", kick="kick-house-afro", kick2="kick-house-deep", snare="rim-shot", clap="clap-tight", hat="hat-house", tom="tom-jazz", crash="crash-club", ride="ride-jazz", rim="rim-wood", **_BOX)
_k("uk-garage", "UK Garage", "House", "Bouncing two-step", kick="kick-garage", snare="snare-garage", clap="clap-tight", hat="hat-tech", tom="tom-club", crash="crash-club", ride="ride-909", rim="rim-wood", **_BOX)
_k("disco", "Disco", "House", "Close, damped and driving", kick="kick-disco", snare="snare-disco", clap="clap-hands", hat="hat-funk", tom="tom-roto", crash="crash-bright", ride="ride-rock", rim="rim-cross", **_BOX)
# techno
_k("warehouse", "Warehouse Techno", "Techno", "Heavy, dark, in a concrete room", "box", kick="kick-techno-warehouse", kick2="kick-techno-minimal", snare="snare-techno", clap="clap-techno", hat="hat-techno", tom="tom-techno", crash="crash-dark", ride="ride-909", rim="rim-909", **_BOX)
_k("rumble-techno", "Rumble Techno", "Techno", "The kick brings its own bassline", "box", kick="kick-techno-rumble", kick2="kick-techno-minimal", snare="snare-techno", clap="clap-techno", hat="hat-909", tom="tom-techno", crash="crash-dark", ride="ride-909", rim="rim-909", **_BOX)
_k("peak-techno", "Peak Time", "Techno", "Dense and loud", "box", kick="kick-techno-peak", kick2="kick-techno-hard", snare="snare-909", clap="clap-909", hat="hat-909", tom="tom-909", crash="crash-909", ride="ride-909", rim="rim-909", **_BOX)
_k("minimal", "Minimal", "Techno", "Small, exact sounds", "box", kick="kick-techno-minimal", snare="snare-606", clap="clap-tight", hat="hat-tech", tom="tom-606", crash="crash-808", ride="ride-808", rim="rim-808", **_BOX)
_k("industrial", "Industrial", "Techno", "Metal, fuzz and gates: EBM, darkwave, boss fights", kick="kick-industrial", kick2="kick-techno-hard", snare="snare-industrial", clap="clap-techno", hat="hat-industrial", tom="tom-techno", crash="crash-dark", ride="ride-808",
   rim="rim-909", splash="splash", china="china", cowbell="perc-metal")
# hard dance
_k("trance", "Trance", "Hard dance", "Bright, wide, built to roll", "box", kick="kick-trance", snare="snare-trance", clap="clap-909", hat="hat-trance", tom="tom-club", crash="crash-club", ride="ride-909", rim="rim-909", **_BOX)
_k("psytrance", "Psytrance", "Hard dance", "A zap of a kick, thin sharp tops", "box", kick="kick-psy", snare="snare-909-tight", clap="clap-tight", hat="hat-trance", tom="tom-club", crash="crash-club", ride="ride-909", rim="rim-808", **_BOX)
_k("festival", "Festival", "Hard dance", "Stacked snares and claps for the drop", kick="kick-trance", kick2="kick-techno-peak", snare="snare-edm", clap="clap-festival", hat="hat-trance", tom="tom-club", crash="crash-club", ride="ride-909", rim="rim-909", **_BOX)
_k("hardstyle", "Hardstyle", "Hard dance", "The screaming kick", "box", kick="kick-hardstyle", kick2="kick-rawstyle", snare="snare-edm", clap="clap-festival", hat="hat-trance", tom="tom-club", crash="crash-club", ride="ride-909", rim="rim-909", **_BOX)
_k("hardcore", "Hardcore", "Hard dance", "Gabber: everything clipped", "box", kick="kick-gabber", kick2="kick-rawstyle", snare="snare-hardcore", clap="clap-909", hat="hat-909", tom="tom-909", crash="crash-909", ride="ride-909", rim="rim-909", **_BOX)
# bass music
_k("dnb", "Drum & Bass", "Bass music", "Punchy two-step at 174", kick="kick-dnb", snare="snare-dnb", snare2="snare-jungle", clap="clap-tight", hat="hat-dnb", tom="tom-club", crash="crash-bright", ride="ride-rock", rim="rim-shot", **_BOX)
_k("neuro", "Neuro", "Bass music", "Drum & bass, clipped and cold", kick="kick-neuro", snare="snare-neuro", clap="clap-trap", hat="hat-dnb", tom="tom-club", crash="crash-dark", ride="ride-rock", rim="rim-shot", **_BOX)
_k("jungle", "Jungle", "Bass music", "One old break, taken apart", kick="kick-jungle", snare="snare-jungle", snare2="snare-funk", clap="clap-boombap", hat="hat-break", tom="tom-boombap", crash="crash-dusty", ride="ride-dusty", rim="rim-dusty", **_BOX)
_k("dubstep", "Dubstep", "Bass music", "Half-time, enormous", kick="kick-dubstep", snare="snare-dubstep", clap="clap-festival", hat="hat-dnb", tom="tom-club", crash="crash-club", ride="ride-rock", rim="rim-shot", **_BOX)
_k("big-beat", "Big Beat", "Bass music", "A rock kit in a sampler, too loud", kick="kick-bigbeat", snare="snare-bigbeat", clap="clap-boombap", hat="hat-break", tom="tom-boombap", crash="crash-dusty", ride="ride-dusty", rim="rim-shot", **_BOX)
# hip-hop
_k("boom-bap", "Boom Bap", "Hip-hop", "Twelve bits of dust", kick="kick-boombap", kick2="kick-boombap-hard", snare="snare-boombap", snare2="snare-boombap-crack", clap="clap-boombap", hat="hat-boombap", tom="tom-boombap", crash="crash-dusty", ride="ride-dusty",
   rim="rim-dusty", **_BOX)
_k("lofi", "Lo-fi", "Hip-hop", "Soft, dark, a little worn", kick="kick-lofi", snare="snare-lofi", snare2="snare-brush", clap="clap-snap", hat="hat-lofi", tom="tom-boombap", crash="crash-dusty", ride="ride-dusty", rim="rim-dusty", **_BOX)
_k("trap", "Trap", "Hip-hop", "Hard kick over a long 808 (note 35), tiny hats", "box", kick="kick-trap", kick2="kick-808-trap", snare="snare-trap", clap="clap-trap", hat="hat-trap", tom="tom-808", crash="crash-808", ride="ride-808", rim="rim-808", **_BOX)
_k("drill", "Drill", "Hip-hop", "Hollow snares, sliding 808 on note 35", "box", kick="kick-trap", kick2="kick-808-drill", snare="snare-drill", clap="clap-trap", hat="hat-trap", tom="tom-808", crash="crash-808", ride="ride-808", rim="rim-wood", **_BOX)
_k("phonk", "Phonk", "Hip-hop", "Clipped 808s and that cowbell", "box", kick="kick-808-phonk", kick2="kick-boombap-hard", snare="snare-phonk", clap="clap-808", hat="hat-808", tom="tom-808", crash="crash-808", ride="ride-808", rim="rim-808",
   cowbell="cowbell-phonk", splash="splash", china="china")
_k("rnb", "R&B", "Hip-hop", "Deep, late and polite", kick="kick-rnb", kick2="kick-808", snare="snare-rnb", clap="clap-snap", hat="hat-lofi", tom="tom-808", crash="crash-jazz", ride="ride-jazz", rim="rim-cross", **_BOX)
# pop
_k("pop", "Modern Pop", "Pop", "Everything in its place", kick="kick-pop", snare="snare-pop", clap="clap-house", hat="hat-pop", tom="tom-club", crash="crash-bright", ride="ride-rock", rim="rim-cross", **_BOX)
_k("electropop", "Electropop", "Pop", "Plastic, bright and quick", "box", kick="kick-electropop", snare="snare-electropop", clap="clap-909", hat="hat-pop", tom="tom-909", crash="crash-club", ride="ride-909", rim="rim-909", **_BOX)
_k("synthwave", "Synthwave", "Pop", "Gated snare, hexagon toms, neon", kick="kick-synthwave", snare="snare-synthwave", snare2="snare-synthwave-short", clap="clap-80s", hat="hat-linn", tom="tom-simmons", crash="crash-bright", ride="ride-909", rim="rim-909", **_BOX)
_k("arena-80s", "Arena 80s", "Pop", "Power ballads", kick="kick-arena80", snare="snare-synthwave", clap="clap-80s", hat="hat-rock", tom="tom-gated", crash="crash-rock", ride="ride-rock", rim="rim-shot", **_BOX)
# chip
_k("8-bit", "8-bit Console", "Chip", "Triangle, noise and four bits", "chip", kick="kick-chip", snare="snare-chip", clap="clap-chip", hat="hat-chip", tom="tom-chip", crash="crash-chip", ride="ride-chip", rim="rim-chip", splash="crash-chip", china="crash-chip")
_k("handheld", "Handheld", "Chip", "Smaller speaker, bigger attitude", "chip", kick="kick-chip-pulse", snare="snare-chip-short", clap="clap-chip", hat="hat-chip", tom="tom-chip", crash="crash-chip", ride="ride-chip", rim="rim-chip", splash="crash-chip", china="crash-chip")
# acoustic, modelled
_k("rock", "Rock", "Acoustic", "A modelled kit in a live room", kick="kick-rock", snare="snare-rock", clap="clap-crowd", hat="hat-rock", tom="tom-rock", crash="crash-rock", crash2="crash-bright", ride="ride-rock", rim="rim-shot", **_BOX)
_k("metal", "Metal", "Acoustic", "Click, crack and china", kick="kick-metal", snare="snare-metal", clap="clap-crowd", hat="hat-metal", tom="tom-metal", crash="crash-rock", crash2="crash-bright", ride="ride-rock", rim="rim-shot", **_BOX)
_k("funk", "Funk", "Acoustic", "Tight, dry and high", kick="kick-funk", snare="snare-funk", clap="clap-hands", hat="hat-funk", tom="tom-roto", crash="crash-bright", ride="ride-rock", rim="rim-cross", **_BOX)
_k("jazz", "Jazz", "Acoustic", "Small drums, big cymbals; brush taps on note 40", kick="kick-jazz", snare="snare-jazz", snare2="snare-brush", clap="clap-snap", hat="hat-jazz", tom="tom-jazz", crash="crash-jazz", ride="ride-jazz", rim="rim-cross", **_BOX)
_k("dead-70s", "Dead 70s", "Acoustic", "Tea towels on everything", kick="kick-dead70s", snare="snare-dead70s", clap="clap-hands", hat="hat-funk", tom="tom-roto", crash="crash-jazz", ride="ride-jazz", rim="rim-cross", **_BOX)
_k("arena-rock", "Arena Rock", "Acoustic", "The rock kit from the back row", kick="kick-arena", snare="snare-arena", clap="clap-crowd", hat="hat-rock", tom="tom-rock", crash="crash-rock", crash2="crash-bright", ride="ride-rock", rim="rim-shot", all={"room": 0.1}, **_BOX)
_k("reggae", "Reggae", "Acoustic", "One drop, high snare, timbales near", kick="kick-reggae", snare="snare-piccolo", clap="clap-hands", hat="hat-country", tom="tom-roto", crash="crash-jazz", ride="ride-rock", rim="rim-cross", **_BOX)
_k("country", "Barn", "Acoustic", "Train beats on a wooden floor", kick="kick-country", snare="snare-country", snare2="snare-brush", clap="clap-crowd", hat="hat-country", tom="tom-jazz", crash="crash-jazz", ride="ride-rock", rim="rim-cross", **_BOX)
# cinematic
_k("epic", "Epic", "Cinematic", "Taikos, field drum, big cymbals: battles", kick="kick-taiko", kick2="kick-gran-cassa", snare="snare-march", clap="clap-crowd", hat="hat-rock", tom="tom-epic", crash="crash-orchestral", ride="ride-jazz", rim="rim-shot", **_BOX)
_k("trailer", "Trailer", "Cinematic", "Impacts: bosses, titles, the end of the world", kick="kick-trailer", kick2="kick-taiko", snare="snare-trailer", clap="clap-techno", hat="hat-industrial", tom="tom-epic", crash="crash-orchestral", ride="ride-jazz", rim="rim-shot", **_BOX)
_k("orchestral", "Orchestral", "Cinematic", "Gran cassa, field drum, cymbal pair", kick="kick-gran-cassa", snare="snare-march", clap="clap-hands", hat="hat-jazz", tom="tom-timpani", crash="crash-orchestral", ride="ride-jazz", rim="rim-cross", **_BOX)
_k("tension", "Tension", "Cinematic", "Heartbeat, pipes, dark air: horror and stealth", kick="kick-heart", kick2="kick-gran-cassa", snare="snare-brush", clap="clap-snap", hat="hat-lofi", tom="tom-epic", crash="crash-dark", ride="ride-jazz", rim="rim-wood",
   splash="splash", china="china", cowbell="perc-metal")

DEFAULT_KIT = "909"
