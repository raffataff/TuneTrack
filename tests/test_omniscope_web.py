from starlette.testclient import TestClient

from tunetrack import server


def _client():
    return TestClient(server.app, base_url=f"http://127.0.0.1:{server.PORT}")


def test_omniscope_page_and_scripts_are_served():
    c = _client()
    r = c.get("/web/omniscope/index.html")
    assert r.status_code == 200 and "audio-analyzer.js" in r.text
    js = c.get("/web/omniscope/audio-analyzer.js")
    assert js.status_code == 200 and "TuneTrack's addition" in js.text
    assert c.get("/web/omniscope/loudness-meter.js").status_code == 200
    assert c.get("/web/omniscope-link.js").status_code == 200
    assert "/web/omniscope-link.js" in c.get("/").text


def test_omniscope_route_refuses_paths_outside_its_folder():
    c = _client()
    for bad in ("../server.py", "..%2Fapp.js", "%2E%2E/%2E%2E/server.py", "nope.js", ""):
        assert c.get("/web/omniscope/" + bad).status_code == 404, bad
