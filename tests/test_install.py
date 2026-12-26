"""install-claude: the skill reaches Claude Code whole, and again over an older copy."""
import shutil
from pathlib import Path

from tunetrack import cli, config


def _files(root: Path) -> dict:
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file()}


def test_install_claude_copies_the_skill_with_its_guides(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(shutil, "which", lambda _name: None)  # never touches the real Claude Code
    dest = tmp_path / ".claude" / "skills" / "tunetrack"
    cli.install_claude()
    want = _files(config.ROOT / "skill")
    assert _files(dest) == want and any(f.startswith("styles/") for f in want)
    (dest / "SKILL.md").write_text("an older copy", encoding="utf-8")
    cli.install_claude()
    assert _files(dest) == want
    assert "Register manually" in capsys.readouterr().out
