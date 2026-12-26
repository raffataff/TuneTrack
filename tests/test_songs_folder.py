"""Where songs are kept: the environment, then config.json, then projects/ beside the program."""
import json
import os
import subprocess
import sys
from pathlib import Path

from tunetrack import config


def _where(home, **env):
    """The folder a freshly started TuneTrack uses, and where a song made in it lands."""
    code = "from tunetrack import api, config; print(config.PROJECTS_DIR); print(api.project_new('Tide Pool')['project'])"
    clean = {k: v for k, v in os.environ.items() if not k.startswith("TUNETRACK_")}
    got = subprocess.run([sys.executable, "-c", code], env={**clean, "TUNETRACK_HOME": str(home), **env}, capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return [Path(line) for line in got.stdout.split("\n") if line.strip()]


def test_songs_go_where_the_config_says(tmp_path):
    songs, other = tmp_path / "My Songs", tmp_path / "other"
    (tmp_path / "config.json").write_text(json.dumps({"projects_dir": str(songs), "render_workers": 1}))
    assert _where(tmp_path) == [songs, songs / "tide-pool"] and (songs / "tide-pool" / "project.json").is_file()
    assert _where(tmp_path, TUNETRACK_PROJECTS=str(other)) == [other, other / "tide-pool"]


def test_without_a_setting_they_stay_beside_the_program(tmp_path, monkeypatch):
    monkeypatch.delenv("TUNETRACK_PROJECTS")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    beside = config.ROOT / "projects"
    assert config.projects_dir() == beside                       # no config.json yet
    for text in ("{}", '{"projects_dir": ""}', '{"projects_dir": 3}', "not json"):
        config.CONFIG_FILE.write_text(text)
        assert config.projects_dir() == beside, text
    config.CONFIG_FILE.write_text('{"projects_dir": "~/Songs"}')
    assert config.projects_dir() == Path.home() / "Songs"


def test_saving_other_settings_keeps_the_songs_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    config.CONFIG_FILE.write_text(json.dumps({"projects_dir": "D:/Songs"}))
    config.save_config({**config.load_config(), "render_workers": 2})
    assert config.load_config()["projects_dir"] == "D:/Songs"
