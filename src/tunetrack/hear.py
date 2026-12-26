"""hear(): a listening model's opinion of the rendered audio.

listen() measures (loudness, masking, probe renders); this asks an audio-capable model (Qwen3-Omni, Gemini, GPT-4o
audio - anything behind an OpenAI-compatible chat endpoint that takes `input_audio`) the questions only a listener
answers: does it fit the brief, does it sound generic, which version is better and why.

Set up in library/config.json:
    "ears": {"provider": "openrouter", "model": "google/gemini-2.5-flash"}
    "ears": {"provider": "dashscope", "model": "qwen3-omni-flash"}
    "ears": {"base_url": "http://localhost:8000/v1", "model": "Qwen/Qwen3-Omni-30B-A3B-Instruct"}  # vLLM etc.
The key comes from the environment variable the provider names (api_key_env overrides), never from the file.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from math import gcd
from pathlib import Path

import numpy as np

from . import config

CLIP_SR = 16000          # what omni audio encoders take in; also keeps the upload small
MAX_SECONDS = 180.0      # per version; longer asks cost a lot and models skim them anyway
TIMEOUT = 180

PROVIDERS = {
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY",
                   "audio_data": "raw", "stream": False},
    "dashscope": {"base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
                  "api_key_env": "DASHSCOPE_API_KEY", "audio_data": "data_url", "stream": True},
    "openai": {"base_url": "https://api.openai.com/v1", "api_key_env": "OPENAI_API_KEY",
               "audio_data": "raw", "stream": False},
}

BLIND_SPOTS = ("The model hears a 16 kHz mono copy: nothing above 8 kHz (cymbal air, harshness, sibilance) and no "
               "stereo. Its BPM, key, chord and timing claims are guesses; listen() and score() are the facts.")

SYSTEM = """You are a demanding music producer listening to a work-in-progress game cue. Judge only what you hear.
Be specific: give times (m:ss from the start of the clip) and name the instrument or part. No praise for its own
sake; if something works, say why in a few words. Do not state BPM, key or chord names as facts.
Answer with one JSON object and nothing else:
{"verdict": "one sentence", "fits_brief": 0-10, "generic_risk": 0-10,
 "problems": [{"at": "m:ss", "what": "...", "fix": "..."}], "strongest_moment": {"at": "m:ss", "why": "..."},
 "answer": "your answer to the question asked"%s}"""

COMPARE = ',\n "winner": "A|B|...", "why_winner": "..."'


def settings() -> dict | None:
    """The configured listening model, or None when hear() is not set up."""
    ears = config.load_config().get("ears")
    if not isinstance(ears, dict) or not ears.get("model"):
        return None
    s = dict(PROVIDERS.get(str(ears.get("provider", "")).lower(), {"audio_data": "raw", "stream": False,
                                                                    "api_key_env": "EARS_API_KEY"}))
    s.update({k: v for k, v in ears.items() if v is not None})
    if not s.get("base_url"):
        return None
    return s


def ready() -> bool:
    return settings() is not None


# ---- audio --------------------------------------------------------------------------------------------------------

def clip_wav(audio: np.ndarray, sr: int, start_s: float = 0.0, end_s: float | None = None,
             gain_db: float = 0.0) -> tuple[bytes, float]:
    """audio (channels, n) -> a 16-bit mono WAV at CLIP_SR of [start_s, end_s), and its length in seconds."""
    import soundfile as sf
    from scipy.signal import resample_poly
    a = np.atleast_2d(np.asarray(audio, dtype=np.float64))
    if a.shape[0] > a.shape[1]:  # (n, channels) from soundfile
        a = a.T
    n0 = max(0, int(start_s * sr))
    n1 = a.shape[1] if end_s is None else min(a.shape[1], int(end_s * sr))
    n1 = min(n1, n0 + int(MAX_SECONDS * sr))
    mono = a[:, n0:n1].mean(axis=0) * 10 ** (gain_db / 20)
    if sr != CLIP_SR:
        g = gcd(int(sr), CLIP_SR)
        mono = resample_poly(mono, CLIP_SR // g, int(sr) // g)
    peak = float(np.max(np.abs(mono))) if mono.size else 0.0
    if peak > 0.99:  # never hand the model clipping the mix does not have
        mono = mono * (0.99 / peak)
    buf = io.BytesIO()
    sf.write(buf, mono.astype(np.float32), CLIP_SR, format="WAV", subtype="PCM_16")
    return buf.getvalue(), round(mono.size / CLIP_SR, 2)


# ---- the request --------------------------------------------------------------------------------------------------

def _audio_part(wav: bytes, how: str) -> dict:
    b64 = base64.b64encode(wav).decode("ascii")
    return {"type": "input_audio",
            "input_audio": {"data": f"data:audio/wav;base64,{b64}" if how == "data_url" else b64, "format": "wav"}}


def build_messages(question: str, clips: list[tuple[str, bytes]], brief: dict | None, context: str,
                   audio_data: str = "raw") -> list[dict]:
    compare = len(clips) > 1
    parts: list[dict] = []
    lines = []
    if brief:
        lines.append("Brief: " + json.dumps(brief, ensure_ascii=False))
    if context:
        lines.append(context)
    if compare:
        lines.append(f"{len(clips)} versions of the same passage follow, labelled "
                     + ", ".join(lbl for lbl, _ in clips) + ". Compare them.")
    lines.append("Question: " + question)
    parts.append({"type": "text", "text": "\n".join(lines)})
    for lbl, wav in clips:
        if compare:
            parts.append({"type": "text", "text": f"Version {lbl}:"})
        parts.append(_audio_part(wav, audio_data))
    return [{"role": "system", "content": SYSTEM % (COMPARE if compare else "")},
            {"role": "user", "content": parts}]


def _post(s: dict, messages: list[dict]) -> str:
    key = os.environ.get(s.get("api_key_env") or "", "") or ""
    if not key and "localhost" not in s["base_url"] and "127.0.0.1" not in s["base_url"]:
        raise RuntimeError(f"hear(): set the {s.get('api_key_env')} environment variable to the listening model's "
                           "API key (the key is never read from config.json)")
    body = {"model": s["model"], "messages": messages, "temperature": float(s.get("temperature", 0.3))}
    if s.get("stream"):
        body.update({"stream": True, "modalities": ["text"]})
    req = urllib.request.Request(s["base_url"].rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {key}"} if key else {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 - configured endpoint
            if not s.get("stream"):
                return json.loads(r.read())["choices"][0]["message"]["content"] or ""
            out = []
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line == "data: [DONE]":
                    continue
                for ch in json.loads(line[5:]).get("choices", []):
                    out.append((ch.get("delta") or {}).get("content") or "")
            return "".join(out)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"hear(): {s['model']} answered HTTP {e.code}: "
                           f"{e.read()[:400].decode('utf-8', 'replace')}") from e


def parse_answer(text: str) -> dict:
    """The model's JSON object; models wrap it in fences or prose now and then."""
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    for cand in (t, t[t.find("{"): t.rfind("}") + 1] if "{" in t else ""):
        try:
            v = json.loads(cand)
            if isinstance(v, dict):
                return v
        except (json.JSONDecodeError, ValueError):
            pass
    return {"answer": text.strip(), "unparsed": True}


def ask(question: str, clips: list[tuple[str, bytes]], brief: dict | None = None, context: str = "",
        votes: int = 1) -> dict:
    """Send the clips and the question; votes > 1 asks again and keeps the problems that came up more than once."""
    s = settings()
    if not s:
        raise RuntimeError('hear() is not set up: add "ears": {"provider": "openrouter", "model": "..."} '
                           "to library/config.json (see tunetrack/hear.py)")
    msgs = build_messages(question, clips, brief, context, s.get("audio_data", "raw"))
    t0 = time.time()
    answers = [parse_answer(_post(s, msgs)) for _ in range(max(1, min(int(votes), 3)))]
    res = dict(answers[0])
    if len(answers) > 1:
        res["votes"] = len(answers)
        for k in ("fits_brief", "generic_risk"):
            vals = [a[k] for a in answers if isinstance(a.get(k), (int, float))]
            if vals:
                res[k] = round(float(np.median(vals)), 1)
        if len(clips) > 1:
            wins = [str(a.get("winner", "")).strip().upper() for a in answers if a.get("winner")]
            if wins:
                top = max(set(wins), key=wins.count)
                res["winner"], res["winner_votes"] = top, f"{wins.count(top)}/{len(answers)}"
        res["others"] = [{k: a.get(k) for k in ("verdict", "problems") if k in a} for a in answers[1:]]
    res["model"] = s["model"]
    res["seconds"] = round(time.time() - t0, 1)
    return res


def read_audio(path: str | Path) -> tuple[np.ndarray, int]:
    import soundfile as sf
    a, sr = sf.read(str(path), always_2d=True)
    return a.T, int(sr)
