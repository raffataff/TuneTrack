import base64
import hashlib
import re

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


def test_only_the_pages_own_scripts_may_run():
    c = _client()
    for page in ("/", "/web/omniscope/index.html"):
        r = c.get(page)
        policy = dict(d.strip().split(" ", 1) for d in r.headers["content-security-policy"].split(";"))
        inline = re.findall(r"<script>(.*?)</script>", r.text, re.S)
        assert len(inline) == 1 and "'unsafe-inline'" not in policy["script-src"]
        sha = base64.b64encode(hashlib.sha256(inline[0].encode()).digest()).decode()
        assert f"'sha256-{sha}'" in policy["script-src"], page
        assert not re.search(r"\son\w+=\"", r.text), page  # the policy would switch an inline handler off
        assert policy["object-src"] == policy["base-uri"] == policy["frame-ancestors"] == "'none'"
