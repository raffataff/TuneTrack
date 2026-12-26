"""A rough mix in one go: how loud each part should sit against the lead, measured and set on the faders.

Every part gets a place in dB under the front of the mix (0 = the lead): the caller's, or the usual one for its role.
Its level is measured where it plays (gated loudness of what its strip sends to the master, group bus included), and
the faders move by what is missing. Nothing but faders changes: a bus effect or a compressor keyed by another track
does what it did. The tracks are rendered once; each pass only runs the mix again. Called through api.balance.
"""
from __future__ import annotations

import math
import re

import numpy as np

from . import analysis, listening, mixdesk, styles
from .engine import Renderer, outputs_of
from .model import Project, Track

PLACES = {"front": 0.0, "near": -3.0, "mid": -6.0, "behind": -9.0, "far": -14.0}
# dB under the lead by role, from finished songs. First match wins; the role is read before the name.
ROLES = [("fx", r"\bs?fx\b|noise|hiss|crackle|riser|\batmos|ambien|texture|drone", -14.0),
         ("hats", r"\b(hi-?)?hats?\b|cymbal|\bride\b|shaker|tamb", -12.0),
         ("percussion", r"perc|\btoms?\b|conga|bongo|taiko|timpani|snare|\bclaps?\b", -6.0),
         ("kick", r"\bkick|bass drum", -3.0),
         ("bass", r"bass(?!oon)|\bsub\b|\b808\b", -5.0),
         ("pad", r"\bpads?\b|choir", -8.0),
         ("arp", r"\barp|ostinato|sequence", -7.0),
         ("chords", r"chord|\bkeys\b|piano|rhodes|organ|guitar|comp\b|strum", -6.0)]
OTHER = ("part", -5.0)
KIT, SOFT_KIT = ("drums", -2.0), ("drums", -6.0)
SOFT = {"ambient", "celtic", "cozy", "folk", "horror", "jazz", "orchestral"}  # styles whose drums sit back (styles.pick)
BEFORE = "before balance"  # the scene the old mix is kept in; the next balance reuses it
FADER = (-60.0, 12.0)
CLOSE = 0.3  # dB from its place that is near enough
PASSES = 3


def place(v) -> float:
    """-6, "-6 dB" or a word from PLACES -> dB against the lead."""
    if isinstance(v, str):
        s = v.strip().lower()
        if s in PLACES:
            return PLACES[s]
        try:
            v = float(re.sub(r"\s*db$", "", s))
        except ValueError:
            raise ValueError(f"A place is dB against the lead (-6) or {', '.join(PLACES)}, not {v!r}") from None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not -40 <= v <= 6:
        raise ValueError(f"A place is -40 to 6 dB against the lead (0), not {v!r}")
    return float(v)


def usual(t: Track, leads: set[str], kit: tuple[str, float] = KIT) -> tuple[str, float]:
    """(what the part is taken for, its usual place)."""
    if t.name in leads:
        return "lead", 0.0
    drums = listening._is_drum_track(t, None)
    for text in ((t.name,) if drums else (t.role or "", t.name)):
        for what, words, db in ROLES:
            if re.search(words, text.lower()) and not (drums and what == "bass"):
                return ("hats", -12.0) if drums and what == "fx" else (what, db)
    return kit if drums else OTHER


class _Part:
    """One thing that gets a place: a track, a bus, or a whole drum kit. strips are measured together, movers are
    the faders that set its level."""

    def __init__(self, name: str, what: str, db: float, strips: list[str], movers: list[str]):
        self.name, self.what, self.db, self.strips, self.movers = name, what, db, strips, movers
        self.was = self.now = -200.0


def _kit_part(p: Project, t: Track, kit: tuple[str, float]) -> _Part:
    """A split kit moves as one, its own balance kept: on its bus when only the kit plays there, else piece by piece."""
    outs = outputs_of(p, t)
    ids = {t.id, *(o.id for o in outs)}
    to = {o.output for o in outs}
    bus = next((b for b in p.tracks if b.kind == "bus" and to == {b.id}), None)
    shared = bus is not None and any(x.id not in ids and (x.output == bus.id or any(s.get("to") == bus.id for s in x.sends))
                                     for x in p.tracks)
    if bus is not None and not shared and t.output in (bus.id, "master"):
        return _Part(t.name, *kit, [bus.id], [bus.id])
    return _Part(t.name, *kit, sorted(ids), sorted(ids))


def _parts(p: Project, levels: dict, roles: bool) -> tuple[list[_Part], list[str]]:
    how: list[str] = []
    leads, found = listening.find_leads(p)
    if found != "named":
        leads = set()  # the highest line is a guess: not worth pushing a glockenspiel over the whole mix
    kit = SOFT_KIT if styles.pick(p.brief) in SOFT else KIT
    kits = {t.id: _kit_part(p, t, kit) for t in p.tracks if t.kind == "midi" and outputs_of(p, t)}
    parts: dict[tuple, _Part] = {}
    named: set[tuple] = set()

    def of(t: Track) -> _Part:
        if t.id in kits:
            return kits[t.id]
        on_bus = next((k for k in kits.values() if k.movers == [t.id]), None)
        return on_bus or _Part(t.name, *(("bus", 0.0) if t.kind == "bus" else usual(t, leads, kit)), [t.id], [t.id])

    for ref, v in levels.items():
        part = of(p.track(ref))
        part.db, part.what = place(v), "set"
        key = tuple(part.movers)
        if key in named:
            raise ValueError(f"'{ref}' is the same fader as another part you placed: give it one place")
        named.add(key)
        parts[key] = part
    if roles:
        held = {i for k in named for i in k if any(t.id == i and t.kind == "bus" for t in p.tracks)}
        rest = []
        for t in p.tracks:
            if t.kind in ("bus", "output"):
                continue  # returns follow their sends, a group bus its tracks, a kit's pieces the kit
            part = of(t)
            if tuple(part.movers) in parts or t.id not in kits and t.output in held:
                continue  # a bus that was placed carries its tracks as they are
            parts[tuple(part.movers)] = part
            rest.append(part)
        # parts of one kind that play together add up: each a little lower
        bars = {id(x): _bars(p, x) for x in rest}
        for part in rest:
            mine = bars[id(part)]
            if part.what != "lead" and mine:
                n = sum(len(mine & bars[id(x)]) for x in rest if x.what == part.what) / len(mine)
                part.db -= round(5 * math.log10(n), 1)
        if not leads and not any(x.db >= 0 for x in parts.values()):
            how.append('no part is named or has a role as the lead, so none is in front: levels={"<track>": "front"}')
    return list(parts.values()), how


def _bars(p: Project, x: _Part) -> set[int]:
    """The bars a part plays in."""
    out: set[int] = set()
    for t in p.tracks:
        if t.id in x.strips or outputs_of(p, t) and {o.id for o in outputs_of(p, t)} & set(x.strips):
            spans = [(s, s + n.dur) for s, n in listening._track_notes(t)]
            spans += [(c.start, c.start + c.length) for c in t.clips if not c.muted and c.kind != "midi"]
            for a, b in spans:
                out.update(range(int(a // p.beats_per_bar), int(max(a, b - 1e-6) // p.beats_per_bar) + 1))
    return out


class _Mix:
    """The project's mix, run again with each set of faders, and what each part comes to at the master."""

    def __init__(self, p: Project, span: tuple[float, float] | None):
        self.p, self.by = p, {t.id: t for t in p.tracks}
        self.r = Renderer(p)
        self.report = self.r.run()
        sr, tm, end = self.r.sr, self.r.tm, max(p.end, p.beats_per_bar)
        a, b = span or (0.0, end)
        self.cut = slice(int(tm.sec(a) * sr), int(round(tm.sec(min(b, end)) * sr)))

    def again(self) -> None:
        self.r.master, self.r.post = self.r.mix(self.r.pre)

    def close(self) -> None:
        self.r.close()

    def _lufs(self, sig: np.ndarray) -> float:
        return analysis.lufs(sig[:, self.cut], self.r.sr)

    def loudness(self) -> float:
        return self._lufs(self.r.master)

    def peak(self, ids) -> float:
        top = max((float(np.abs(self.r.post[i]).max(initial=0)) for i in ids if i in self.r.post), default=0.0)
        return 20 * math.log10(max(top, 1e-10))

    def above(self, tid: str) -> list[str]:
        """The buses a strip plays through on its way to the master, in order."""
        out, cur = [], self.by.get(self.by[tid].output)
        while cur is not None and cur.id not in out:
            out.append(cur.id)
            cur = self.by.get(cur.output)
        return out

    def feeds(self, tid: str) -> set[str]:
        """Every bus the strip's fader reaches, through outputs and sends."""
        seen, todo = set(), [tid]
        while todo:
            t = self.by[todo.pop()]
            for b in (t.output, *(s.get("to") for s in t.sends)):
                if b in self.by and b not in seen:
                    seen.add(b)
                    todo.append(b)
        return seen

    def _bus_gain(self, bid: str, memo: dict) -> float:
        """What a bus does to the level of what comes in (dB), or -inf when it is muted."""
        if bid not in memo:
            post, came = self.r.post, None
            for t in self.p.tracks:
                if t.id not in post:
                    continue
                g = float(t.output == bid)
                for s in t.sends:
                    if s.get("to") == bid and not s.get("pre"):
                        g += 10 ** (float(s.get("db", -12)) / 20)
                if g:
                    came = post[t.id] * g if came is None else came + post[t.id] * g
            out = self._lufs(post[bid]) if bid in post else -200.0
            into = self._lufs(came) if came is not None else -200.0
            memo[bid] = out - into if out > -100 and into > -100 else -math.inf
        return memo[bid]

    def level(self, part: _Part, memo: dict) -> float:
        total = None
        for i in part.strips:
            if i not in self.r.post:
                continue
            g = sum(self._bus_gain(b, memo) for b in self.above(i))
            sig = self.r.post[i] * np.float32(10 ** (g / 20) if g > -math.inf else 0.0)
            total = sig if total is None else total + sig
        return self._lufs(total) if total is not None else -200.0


def _move(t: Track, by: float) -> float:
    """Moves the fader, and its curve with it. Returns how far it went."""
    was = t.volume_db
    v = round(min(FADER[1], max(FADER[0], was + by)), 2)
    mixdesk.shift_lane(t, "volume_db", v)
    t.volume_db = v
    return v - was


def work_out(p: Project, levels: dict | None, roles: bool, span: tuple[float, float] | None) -> tuple[dict, dict]:
    """Moves p's faders (p is a loaded copy; nothing is saved). Returns ({track id: new fader}, report)."""
    if not roles and not levels:
        raise ValueError('rest="keep" needs levels: the parts to place')
    for t in p.tracks:
        t.solo = False  # the balance is of the whole mix, whatever is soloed to listen to
    start = {t.id: t.volume_db for t in p.tracks}
    parts, notes = _parts(p, levels or {}, roles)
    mix = _Mix(p, span)
    try:
        notes += [w for w in mix.report["warnings"] if w.startswith("TRACK MISSING")]
        memo: dict = {}
        for x in parts:
            x.was = x.now = mix.level(x, memo)
        # a strip straight to the master moves as far as its fader: only what plays through a bus is measured again
        reach = {i: mix.feeds(i) for x in parts for i in x.movers}
        through = {id(x) for x in parts if len(x.movers) > 1 or any(mix.above(i) for i in x.strips)
                   or any(set(x.strips) & reach[i] for y in parts if y is not x for i in y.movers)}
        here = set(range(int(span[0] // p.beats_per_bar), math.ceil(span[1] / p.beats_per_bar - 1e-9))) if span else None
        silent = [x for x in parts if x.was <= -70  # or only the tail of what it played before
                  or here and (bars := _bars(p, x)) and not bars & here]
        parts = [x for x in parts if x not in silent]
        if not parts:
            raise ValueError("none of these parts sounds here: nothing to balance")
        if roles:
            zero = float(np.median([x.was - x.db for x in parts]))
        else:  # the rest stays, so 0 is where the lead is now
            leads, how = listening.find_leads(p)
            front = [mix.level(_Part(t.name, "", 0, [t.id], [t.id]), memo) for t in p.tracks
                     if t.name in leads and t.kind != "bus"] if how == "named" else []
            if not front or max(front) <= -70:
                raise ValueError('rest="keep" measures against the lead, and no track that sounds here is named or has a '
                                 'role as one: track_update(role="... lead") on it')
            zero = max(front)
        top = max(x.db for x in parts)
        ref = max(x.was for x in parts if x.db == top) - top if roles else zero
        loud = mix.loudness()
        home = {i: x for x in parts for i in x.movers}
        for _ in range(PASSES):
            want = {id(x): zero + x.db - x.now for x in parts}
            if all(abs(v) <= CLOSE for v in want.values()):
                break
            for x in parts:
                for i in x.movers:  # a bus above that moves too has done part of it
                    went = _move(mix.by[i], want[id(x)] - sum(want[id(home[b])] for b in mix.above(i) if b in home))
                x.now += went
            mix.again()
            memo = {}
            for x in parts:
                if id(x) in through:
                    x.now = mix.level(x, memo)
        if roles:  # as loud as before, so the master chain does what it did, and no strip over -1 dBFS
            by = loud - mix.loudness() if loud > -70 else 0.0
            by = min(by, -1.0 - mix.peak(home))
            for i in home:
                if not any(b in home for b in mix.above(i)):
                    _move(mix.by[i], by)
            zero += by
            for x in parts:
                x.now += by
    finally:
        mix.close()
    moved = {t.id: round(t.volume_db, 1) for t in p.tracks if abs(t.volume_db - start[t.id]) >= 0.05}
    rows = {}
    for x in sorted(parts, key=lambda x: -x.db):
        now = x.now - zero
        rows[x.name] = {"as": x.what, "was": round(x.was - ref, 1), "now": round(now, 1) + 0.0,
                        "fader": [round(start[x.movers[0]], 1), round(mix.by[x.movers[0]].volume_db, 1)]
                        if len(x.movers) == 1 else f"{len(x.movers)} strips"}
        if now < x.db - 1:
            notes.append(f"{x.name}: its fader is at the top and it is still {x.db - now:.0f} dB short: raise its "
                         f"instrument, velocities or an insert's output")
    out = {"parts": rows}
    if silent:
        out["not_playing"] = [x.name for x in silent]
        if roles and any(x.what == "lead" for x in silent) and not any(x.what == "lead" for x in parts):
            notes.append("the lead does not play here and was not moved: these parts are placed against each other only")
    if notes:
        out["notes"] = notes
    return moved, out


def keep_before(p: Project) -> str | None:
    """Store the mix as it is in the scene the last balance used, else in a free slot (from H down)."""
    slot = next((s for s in mixdesk.SLOTS if (p.scenes.get(s) or {}).get("name") == BEFORE), None) \
        or next((s for s in reversed(mixdesk.SLOTS) if s not in p.scenes), None)
    if slot:
        mixdesk.scene(p, "save", slot, BEFORE)
    return slot
