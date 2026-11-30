"""MODO DRUM kit presets (.mdrp) as plugin states.

DawDreamer can't load MODO's own preset files. MODO DRUM's VST3 component state is a VST2-style bank chunk
('VstW' header, 'CcnK'/'FBCh') whose payload is a JUCE ValueTree SESSION_STATE with three children: PROJECT (the
kit: exactly the .mdrp XML as a ValueTree), GUIState and MIDI_MAP. A kit state is a default state with its PROJECT
swapped for the preset's, so the MIDI map stays the default (GM-like) one.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

# Kit packs live here as "MODO DRUM <Name>.pak"; the Studio kit comes with the plugin.
CONTENT_DIR = Path(r"C:\Users\Public\Documents\IK Multimedia\MODO DRUM")
BUILT_IN = {"studio"}
# The drum (shell) models; kit pieces name theirs as a suffix: 'Kick_RockCustom', 'Tom2_Bubinga'.
DRUM_MODELS = {"blackoyster", "britcustom", "bubinga", "djentleman", "extreme", "grungy", "jazzy", "metal", "plexi",
               "reference", "rockcustom", "silver", "studio"}

_B64 = ".ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+"
_BANK_HEADER = 16 + 8 + 152  # VstW block, CcnK + size, FBCh header up to and including the chunk size


def _b64_decode(text: str) -> bytes:
    """JUCE MemoryBlock::fromBase64Encoding: '<size>.' then 6-bit groups, least significant bit first."""
    size, enc = text.split(".", 1)
    acc, nbits, out = 0, 0, bytearray()
    for ch in enc:
        acc |= _B64.index(ch) << nbits
        nbits += 6
        while nbits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nbits -= 8
    return bytes(out[: int(size)])


def _b64_encode(data: bytes) -> str:
    acc, nbits, out = 0, 0, []
    for b in data:
        acc |= b << nbits
        nbits += 8
        while nbits >= 6:
            out.append(_B64[acc & 63])
            acc >>= 6
            nbits -= 6
    if nbits:
        out.append(_B64[acc & 63])
    return f"{len(data)}." + "".join(out)


def _read_cint(b: bytes, i: int) -> tuple[int, int]:
    n = b[i] & 0x7F
    v = int.from_bytes(b[i + 1:i + 1 + n], "little")
    return (-v if b[i] & 0x80 else v), i + 1 + n


def _cint(v: int) -> bytes:
    """JUCE OutputStream::writeCompressedInt for v >= 0."""
    if not v:
        return b"\0"
    raw = v.to_bytes((v.bit_length() + 7) // 8, "little")
    return bytes([len(raw)]) + raw


def _read_str(b: bytes, i: int) -> tuple[str, int]:
    j = b.index(b"\0", i)
    return b[i:j].decode("utf-8"), j + 1


def _read_tree(b: bytes, i: int = 0) -> tuple[tuple, int]:
    """A JUCE ValueTree stream as (type, [(name, raw var bytes)], [children]); properties stay raw."""
    typ, i = _read_str(b, i)
    n, i = _read_cint(b, i)
    props = []
    for _ in range(n):
        name, i = _read_str(b, i)
        size, j = _read_cint(b, i)
        props.append((name, b[i:j + size]))
        i = j + size
    n, i = _read_cint(b, i)
    kids = []
    for _ in range(n):
        kid, i = _read_tree(b, i)
        kids.append(kid)
    return (typ, props, kids), i


def _write_tree(t: tuple) -> bytes:
    typ, props, kids = t
    out = typ.encode("utf-8") + b"\0" + _cint(len(props))
    for name, raw in props:
        out += name.encode("utf-8") + b"\0" + raw
    return out + _cint(len(kids)) + b"".join(_write_tree(k) for k in kids)


def _str_var(s: str) -> bytes:
    data = s.encode("utf-8")
    return _cint(len(data) + 2) + b"\x05" + data + b"\0"


def _from_xml(e: ET.Element) -> tuple:
    return e.tag, [(k, _str_var(v)) for k, v in e.attrib.items()], [_from_xml(c) for c in e]


def read_preset(path: str | Path) -> ET.Element:
    """The PROJECT element of a .mdrp file (they end in padding bytes after the XML)."""
    raw = Path(path).read_bytes()
    root = ET.fromstring(raw[: raw.rindex(b">") + 1])
    if root.tag != "PROJECT":
        raise ValueError(f"{path} is not a MODO DRUM kit preset (root <{root.tag}>)")
    return root


def kit_model(path: str | Path) -> str:
    """The drum model a preset is built on ('RockCustom', 'Jazzy', ...)."""
    return read_preset(path).get("drumModelId", "")


def _key(model: str) -> str:
    return model.replace(" ", "").lower()


def installed_models(content_dir: Path = CONTENT_DIR) -> set[str]:
    """Drum models whose sound content is installed, lowercased without spaces ('rockcustom')."""
    paks = {_key(p.stem.removeprefix("MODO DRUM ")) for p in content_dir.glob("MODO DRUM *.pak")}
    return paks | BUILT_IN


def missing_models(path: str | Path, content_dir: Path = CONTENT_DIR) -> list[str]:
    """Drum models the kit needs whose pack isn't installed. Custom kits borrow single drums from other models
    ('Kick_Jazzy' in a Studio kit), and a drum from a missing pack plays silence. Cymbals (Common Elements) are
    not checked here: listen() catches a silent one."""
    root = read_preset(path)
    needed = [root.get("drumModelId", "")]
    for slot in root:
        el = slot.find("ELEMENT")
        if el is not None and slot.get("isEnabled") != "0":
            suffix = el.get("referencedElementId", "").rpartition("_")[2]
            if _key(suffix) in DRUM_MODELS:
                needed.append(suffix)
    have = installed_models(content_dir)
    return list(dict.fromkeys(m for m in needed if m and _key(m) not in have))


def is_installed(path: str | Path, content_dir: Path = CONTENT_DIR) -> bool:
    return not missing_models(path, content_dir)


def kit_state(default_state: bytes, preset: str | Path) -> bytes:
    """A DawDreamer VST3 state (VC2! + XML) for MODO DRUM with the kit from `preset` in place of the default one."""
    if default_state[:4] != b"VC2!":
        raise ValueError("not a DawDreamer VST3 state")
    xml = default_state[8:default_state.rindex(b">") + 1].decode("utf-8")
    m = re.search(r"<IComponent>(.*?)</IComponent>", xml, re.S)
    if not m:
        raise ValueError("state has no IComponent block")
    comp = _b64_decode(m.group(1))
    if comp[:4] != b"VstW" or comp[16:20] != b"CcnK" or comp[24:28] != b"FBCh":
        raise ValueError("MODO DRUM state layout not recognised (expected a VstW/CcnK/FBCh bank chunk)")
    size = int.from_bytes(comp[_BANK_HEADER - 4:_BANK_HEADER], "big")
    chunk, rest = comp[_BANK_HEADER:_BANK_HEADER + size], comp[_BANK_HEADER + size:]
    tree, end = _read_tree(chunk)
    if tree[0] != "SESSION_STATE" or not any(k[0] == "PROJECT" for k in tree[2]):
        raise ValueError(f"MODO DRUM state layout not recognised (root {tree[0]})")
    project = _from_xml(read_preset(preset))
    new_chunk = _write_tree((tree[0], tree[1], [project if k[0] == "PROJECT" else k for k in tree[2]])) + chunk[end:]
    bank = comp[24:_BANK_HEADER - 4] + len(new_chunk).to_bytes(4, "big") + new_chunk
    new_comp = comp[:16] + b"CcnK" + len(bank).to_bytes(4, "big") + bank + rest
    body = (xml[:m.start(1)] + _b64_encode(new_comp) + xml[m.end(1):]).encode("utf-8")
    return b"VC2!" + len(body).to_bytes(4, "little") + body + b"\0"
