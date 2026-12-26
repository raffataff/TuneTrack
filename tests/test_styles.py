"""Genre style sheets (skill/styles/*.md): each seat's brief carries its section of the session's style."""
import re

import pytest

from tunetrack import api, mcp_server, roles, styles
from tunetrack.crew import briefs, floor


def test_every_sheet_has_a_title_genre_words_and_only_real_seats():
    all_ = styles.styles()
    assert {"chiptune", "lofi", "orchestral", "epic", "synthwave", "electronic", "rock", "metal", "jazz",
            "hiphop", "celtic", "western", "eastasian", "funk", "pop", "latin", "reggae", "blues", "anime", "house",
            "techno", "trance", "dnb", "dubstep", "ukgarage", "idm", "folk", "triphop", "dreampop", "industrial",
            "nordic", "balkan", "middleeastern", "indian", "afro"} <= set(all_)
    for name, s in all_.items():
        assert s["title"] and s["about"] and s["match"] + s["loose"], name
        assert set(s["sections"]) <= set(roles.ORDER), (name, set(s["sections"]) - set(roles.ORDER))
        assert {"producer", "composer", "mix", "review"} <= set(s["sections"]), name


def test_a_sheet_names_only_tools_its_seat_has():
    """Like craft text: a line that sends a seat to a tool it was not given costs a failed call every run."""
    for name, s in styles.styles().items():
        for seat, text in s["sections"].items():
            named = {w for w in re.findall(r"\b([a-z_]+)\(", text) if w in mcp_server.TOOLS}
            assert named <= roles.get(seat).tools, (name, seat, sorted(named - roles.get(seat).tools))


def test_a_sheet_names_only_sounds_and_effects_that_exist():
    """A [synth], a kit:<name>, a builtin:<effect> and a written-out rhythm have to work when a seat types them."""
    from tunetrack import drumkits, generators, synths
    kits, fx = {k["id"] for k in drumkits.kits()}, set(synths.FX)
    for name, s in styles.styles().items():
        for seat, text in s["sections"].items():
            where = (name, seat)
            assert set(re.findall(r"\[([a-z_]+)\]", text)) <= set(synths.SYNTHS) | fx, where
            assert set(re.findall(r"\bkit:([a-z0-9-]+)", text)) <= kits, where
            assert set(re.findall(r"\bbuiltin:([a-z]+)", text)) <= fx, where
            for grid in re.findall(r'"([xXo.]{6,})"', text):
                assert len(grid) in (8, 12, 16), (*where, grid)
            for r in re.findall(r'rhythm="([^"]+)"', text):
                assert sum(c[1] for c in generators.parse_rhythm(r, 4)) == 4, (*where, r)


def test_every_guide_goes_into_detail():
    """The thin first sheets held about 330 words; a guide has something to say to each seat."""
    for name, s in styles.styles().items():
        assert sum(len(t.split()) for t in s["sections"].values()) > 400, name
        assert set(s["sections"]) >= {"producer", "composer", "arranger", "rhythm", "sound", "mix", "review"}, name


def test_the_producers_craft_lists_every_style():
    from tunetrack.crew import craft
    for name in styles.names():
        assert name in craft.PRODUCER, name


@pytest.mark.parametrize("genre, style", [
    ("lo-fi hip hop", "lofi"), ("8-bit chiptune", "chiptune"), ("NES 8bit", "chiptune"),
    ("Orchestral fantasy", "orchestral"), ("epic orchestral battle", "epic"), ("dark synthwave", "synthwave"),
    ("dark ambient", "ambient"), ("cozy village", "cozy"), ("drum and bass", "dnb"),
    ("survival horror", "horror"), ("quirky puzzle", "playful"), ("polka", "balkan"), ("", None),
    ("hard rock", "rock"), ("pop punk", "rock"), ("thrash metal", "metal"), ("doom", "metal"),
    ("big band swing", "jazz"), ("dark jazz noir", "jazz"), ("bossa nova", "jazz"), ("boom bap", "hiphop"),
    ("dark trap", "hiphop"), ("cyberpunk", "synthwave"), ("beat em up", None),
    ("medieval tavern", "celtic"), ("irish jig", "celtic"), ("spaghetti western", "western"), ("bluegrass", "western"),
    ("feudal japan samurai", "eastasian"), ("wuxia", "eastasian"), ("disco", "funk"), ("g-funk", "hiphop"),
    ("k-pop", "pop"), ("pop punk", "rock"), ("dance pop", "pop"), ("jazz ballad", "jazz"),
    ("salsa", "latin"), ("reggaeton", "latin"), ("bossa nova", "jazz"), ("latin jazz", "jazz"), ("tango", "latin"),
    ("roots reggae", "reggae"), ("ska punk", "reggae"), ("dubstep", "dubstep"), ("12 bar blues", "blues"),
    ("blues rock", "blues"), ("boogie woogie", "blues"), ("disco boogie", "funk"),
    ("anime opening", "anime"), ("j-pop", "anime"), ("japanese city pop", "anime"), ("jrpg battle", "anime"),
    ("k-pop", "pop"), ("feudal japan", "eastasian"),
    # the last genre word of a phrase is the genre, a mood or a place is not one
    ("space rock", "rock"), ("dark techno", "techno"), ("acoustic guitar pop", "pop"), ("energetic rock", "rock"),
    ("uk garage", "ukgarage"), ("haunted house", "horror"), ("calm menu music", "ambient"), ("dark", "horror"),
    # nothing fits: no sheet rather than a wrong one
    ("barbershop", None), ("dark barbershop", None), ("gregorian chant", None),
    # the guides added 2026-12-26
    ("folk", "folk"), ("sea shanty", "folk"), ("dark polka", "balkan"), ("indian classical", "indian"),
    ("shoegaze", "dreampop"), ("dream pop", "dreampop"), ("trip hop", "triphop"), ("deep house", "house"),
    ("haunted house techno", "techno"), ("psytrance", "trance"), ("liquid dnb", "dnb"), ("jungle", "dnb"),
    ("jungle adventure", "orchestral"), ("future bass", "dubstep"), ("glitch hop", "idm"), ("festival edm", "electronic"),
    ("electronic", "electronic"), ("industrial", "industrial"), ("industrial metal", "metal"), ("darkwave", "industrial"),
    ("industrial techno", "techno"), ("arabian nights", "middleeastern"), ("desert town", "western"),
    ("viking battle", "nordic"), ("afrobeats", "afro"), ("afro house", "house"), ("afro cuban", "latin"),
    ("celtic folk", "celtic"), ("acid jazz", "funk"), ("klezmer", "balkan"), ("folk metal", "metal"),
])
def test_the_genre_picks_a_style(genre, style):
    assert styles.pick({"genre": genre}) == style


@pytest.mark.parametrize("genre, main, second", [
    ("film score, synthwave, rock", "orchestral", "synthwave"), ("synthwave / rock", "synthwave", "rock"),
    ("orchestral rock with electronic", "rock", "orchestral"), ("slow art-rock / ambient", "rock", "ambient"),
    ("spacey downtempo electronic / ambient chillout", "triphop", "ambient"), ("celtic punk", "rock", "celtic"),
    ("epic synthwave / cinematic electronic", "synthwave", "epic"), ("swung lounge/acid-jazz groove", "jazz", "funk"),
    ("lo-fi hip hop / jazzhop", "lofi", None), ("8-bit metal", "chiptune", "metal"), ("lo-fi jazz", "lofi", "jazz"),
    ("synthwave, no rock", "synthwave", None), ("space rock", "rock", None), ("drum & bass", "dnb", None),
    ("cozy fantasy adventure", "cozy", "orchestral"), ("barbershop", None, None), ("folk rock", "rock", "folk"),
    ("industrial synthwave", "synthwave", "industrial"), ("house / techno", "house", "techno"),
    ("pirate adventure", "folk", "orchestral"),
])
def test_a_blend_gets_a_main_and_a_second_style(genre, main, second):
    assert styles.blend({"genre": genre}) == (main, second)


def test_no_genre_word_belongs_to_two_sheets():
    seen = {}
    for name, s in styles.styles().items():
        for w in (w for lv in styles.LEVELS for w in s[lv]):
            assert seen.setdefault(tuple(styles._tokens(w)), name) == name, w


def test_the_two_styles_can_be_set_by_hand():
    g = {"genre": "film score, synthwave, rock"}
    assert styles.blend({**g, "style": "synthwave"}) == ("synthwave", "orchestral")
    assert styles.blend({**g, "style": "synthwave", "style2": "rock"}) == ("synthwave", "rock")
    assert styles.blend({**g, "style2": "none"}) == ("orchestral", None)
    assert styles.blend({**g, "style": "none"}) == (None, None)
    assert styles.blend({"style": "rock", "style2": "rock"}) == ("rock", None)
    assert styles.blend({"genre": "chill electronic", "style": "lofi"}) == ("lofi", None)  # "electronic" is too vague
    assert styles.label({**g, "style2": "none"}) == "Orchestral"


def test_the_dialogs_are_told_what_a_genre_came_to():
    m = styles.style_match("space rock / synthwave")
    assert m["main"] == {"name": "rock", "title": "Rock"} and m["second"]["name"] == "synthwave"
    assert m["note"] == 'Rock (from "rock"), with touches of Synthwave (from "synthwave").'
    m = styles.style_match("rock", style="jazz")
    assert m["main"]["name"] == "jazz" and m["auto"]["name"] == "rock" and m["auto2"]["name"] == "rock"
    assert "No guide fits \"barbershop\"" in styles.style_match("barbershop")["note"]
    assert styles.style_match("rock", style="none")["note"].startswith("No guide:")
    assert styles.style_match()["main"] is None


def test_a_chosen_style_wins_over_the_genre():
    assert styles.pick({"genre": "lo-fi", "style": "orchestral"}) == "orchestral"
    assert styles.pick({"genre": "lo-fi", "style": "no-such"}) == "lofi"


def test_project_set_keeps_a_known_style_and_refuses_others(tmp_path):
    api.project_new("Styled", folder=str(tmp_path / "s"), tempo=90, key="C major", brief={"genre": "lo-fi"})
    try:
        api.project_set(brief={"style": "Chiptune"})
        assert api.project_info()["brief"]["style"] == "chiptune"
        with pytest.raises(ValueError, match="one of .*lofi"):
            api.project_set(brief={"style": "polka"})
        out = api.project_set(brief={"style": "auto", "mood": "sunny"})
        br = out["brief"]
        assert "style" not in br and br["mood"] == "sunny" and br["genre"] == "lo-fi"
        assert out["style_sheets"] == "Lo-fi" and "style_sheets" not in api.project_set(brief={"mood": "calm"})
        assert api.project_set(brief={"style": "none", "style2": "rock"})["brief"]["style"] == "none"
        with pytest.raises(ValueError):
            api.project_new("Bad", folder=str(tmp_path / "b"), brief={"style2": "polka"})
        assert not (tmp_path / "b").exists()
    finally:
        api.set_default_project(None)


def test_a_seats_brief_carries_its_section_of_the_style():
    plain = briefs.system("composer", True)
    styled = briefs.system("composer", True, style="chiptune")
    assert "Style: Chiptune." in styled and "Style:" not in plain
    assert styles.styles()["chiptune"]["sections"]["composer"] in styled
    assert briefs.system("sound", True, style="horror").count("Style:") == 1
    both = briefs.system("composer", True, style="rock", style2="synthwave")
    assert both.index("Style: Rock.") < both.index("Blended with Synthwave") and "Rock wins" in both
    assert styles.styles()["synthwave"]["sections"]["composer"] in both
    assert styles.section(None, "composer", "rock") == ""
    # the longest brief with the longest sheet still fits the bound the craft test keeps; a blend adds one more sheet
    sizes = sorted(len(briefs.system("producer", False, style=n)) for n in styles.names())
    assert sizes[-1] < 19000
    assert len(briefs.system("producer", False, style="anime", style2="latin")) < 20500


def test_the_floor_reads_the_sessions_style_at_launch(tmp_path):
    api.project_new("Floor style", folder=str(tmp_path / "f"), tempo=90, key="C major", brief={"genre": "synthwave"})
    try:
        f = floor.Floor(str(tmp_path / "f"))
        assert f._style() == ("synthwave", None)
        api.project_set(brief={"style": "epic", "style2": "rock"})
        assert f._style() == ("epic", "rock")
    finally:
        api.set_default_project(None)
