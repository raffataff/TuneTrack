import os
import tempfile

# isolate the library/state from the user's real one before tunetrack is imported
_HOME = tempfile.mkdtemp(prefix="tunetrack_test_home_")
os.environ["TUNETRACK_HOME"] = _HOME
os.environ["TUNETRACK_PROJECTS"] = os.path.join(_HOME, "projects")


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_export_question(monkeypatch):
    """Tests that run a crew to the end expect nothing on Needs You: the export question is tested on its own."""
    from tunetrack.crew import floor
    monkeypatch.setattr(floor, "ASK_EXPORT", False)
