"""MODO DRUM .mdrp kits swapped into a plugin state (no plugin needed)."""
import re

import pytest

from tunetrack import modo

PRESET = (b'<?xml version="1.0" encoding="UTF-8"?>\r\n\r\n<PROJECT presetName="Rock &amp; Roll" drumModelId="RockCustom"'
          b' drumRoomId="Venue">\r\n  <Slot8RightKick Tuning="0.25"/>\r\n</PROJECT>\r\n\0')


def _tree(typ, props=(), kids=()):
    return typ, [(k, modo._str_var(v)) for k, v in props], list(kids)


def _default_state(tail=b"\0" * 8 + b"JUCEPrivateData") -> bytes:
    session = _tree("SESSION_STATE", (), [_tree("PROJECT", [("presetName", "STUDIO"), ("drumModelId", "Studio")]),
                                          _tree("GUIState", [("zoom", "1")]),
                                          _tree("MIDI_MAP", (), [_tree("Slot8RightKick", [("MIDINote", "36")])])])
    chunk = modo._write_tree(session) + b"\0" * 4
    bank = b"FBCh" + (2).to_bytes(4, "big") + b"Mdd1" + (0x10500).to_bytes(4, "big") + b"\0" * 4 + b"\0" * 128
    bank += len(chunk).to_bytes(4, "big") + chunk
    comp = b"VstW" + (8).to_bytes(4, "big") + (1).to_bytes(4, "big") + b"\0" * 4 + b"CcnK" \
        + len(bank).to_bytes(4, "big") + bank + tail
    body = ('<?xml version="1.0" encoding="UTF-8"?> <VST3PluginState><IComponent>' + modo._b64_encode(comp)
            + "</IComponent></VST3PluginState>").encode()
    return b"VC2!" + len(body).to_bytes(4, "little") + body + b"\0"


def _component(state: bytes) -> bytes:
    xml = state[8:state.rindex(b">") + 1].decode()
    return modo._b64_decode(re.search(r"<IComponent>(.*?)</IComponent>", xml).group(1))


def test_base64_round_trip():
    for data in (b"", b"a", b"ab", b"abc", bytes(range(256))):
        assert modo._b64_decode(modo._b64_encode(data)) == data


def test_kit_swapped_in_rest_kept(tmp_path):
    preset = tmp_path / "Rock.mdrp"
    preset.write_bytes(PRESET)
    default = _default_state()
    new = modo.kit_state(default, preset)
    assert new[:4] == b"VC2!" and int.from_bytes(new[4:8], "little") == len(new) - 9
    old_c, new_c = _component(default), _component(new)
    assert new_c[:16] == old_c[:16] and new_c.endswith(b"JUCEPrivateData")
    size = int.from_bytes(new_c[modo._BANK_HEADER - 4:modo._BANK_HEADER], "big")
    assert int.from_bytes(new_c[20:24], "big") == len(new_c) - 24 - len(b"\0" * 8 + b"JUCEPrivateData")
    (typ, _, kids), end = modo._read_tree(new_c[modo._BANK_HEADER:])
    assert typ == "SESSION_STATE" and end + 4 == size
    assert [k[0] for k in kids] == ["PROJECT", "GUIState", "MIDI_MAP"]
    assert dict(kids[0][1])["presetName"] == modo._str_var("Rock & Roll")
    assert kids[0][2][0][0] == "Slot8RightKick"
    old_kids = modo._read_tree(old_c[modo._BANK_HEADER:])[0][2]
    assert kids[1:] == old_kids[1:]


def test_rejects_other_files(tmp_path):
    bad = tmp_path / "x.mdrp"
    bad.write_bytes(b"<MIDI_MAP/>")
    with pytest.raises(ValueError):
        modo.read_preset(bad)
    with pytest.raises(ValueError):
        modo.kit_state(b"nope", bad)


def test_installed_models(tmp_path):
    (tmp_path / "MODO DRUM Rock Custom.pak").write_bytes(b"")
    (tmp_path / "MODO DRUM Common Elements.pak").write_bytes(b"")
    preset = tmp_path / "k.mdrp"
    preset.write_bytes(PRESET)
    assert {"rockcustom", "studio"} <= modo.installed_models(tmp_path)
    assert modo.is_installed(preset, tmp_path)
    preset.write_bytes(PRESET.replace(b"RockCustom", b"Jazzy"))
    assert not modo.is_installed(preset, tmp_path)


def test_borrowed_drum_from_missing_pack(tmp_path):
    """A Rock Custom kit with a Jazzy snare plays a silent snare without the Jazzy pack; cymbals aren't checked."""
    (tmp_path / "MODO DRUM Rock Custom.pak").write_bytes(b"")
    preset = tmp_path / "k.mdrp"
    preset.write_bytes(b'<PROJECT drumModelId="RockCustom">'
                       b'<Slot14Snare isEnabled="1"><ELEMENT referencedElementId="Snare_Jazzy"/></Slot14Snare>'
                       b'<Slot18Tom2 isEnabled="0"><ELEMENT referencedElementId="Tom2_Plexi"/></Slot18Tom2>'
                       b'<Slot2Cymbal isEnabled="1"><ELEMENT referencedElementId="Crash16_Elegance"/></Slot2Cymbal>'
                       b'<Slot8RightKick isEnabled="1"><ELEMENT referencedElementId="Kick_Studio"/></Slot8RightKick>'
                       b'</PROJECT>')
    assert modo.missing_models(preset, tmp_path) == ["Jazzy"]
