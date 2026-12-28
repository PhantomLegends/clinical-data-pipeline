"""Only released counts and server-generated explanations can reach the speech service."""
import json
import os
import re
from functools import lru_cache
from http.client import HTTPSConnection
from pipeline import ROOT


def settings():
    values = {}
    path = ROOT / ".env"
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            values[name.strip()] = value.strip().strip("'\"")
    return tuple(os.getenv(k, values.get(k, "")).strip() for k in
                 ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID"))


class SpeechError(Exception):
    pass


def request(path, payload=None):
    key, _ = settings()
    if not key:
        raise SpeechError("missing key")
    conn = HTTPSConnection("api.elevenlabs.io", timeout=12)
    try:
        conn.request("POST" if payload else "GET", path,
                     body=json.dumps(payload) if payload else None,
                     headers={"xi-api-key": key, "Content-Type": "application/json"})
        res = conn.getresponse()
        if res.status != 200:
            raise SpeechError({401: "check key or permissions", 403: "check permissions",
                               429: "rate limit"}.get(res.status, "speech unavailable"))
        data = res.read(2000001)
        if not data or len(data) > 2000000:
            raise SpeechError("invalid response")
        return data
    finally:
        conn.close()


@lru_cache(maxsize=1)
def voices():
    _, preferred = settings()
    options = {}
    if preferred and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", preferred):
        options[preferred] = "Configured voice"
    try:
        for item in json.loads(request("/v2/voices?page_size=100"))["voices"]:
            key = item["voice_id"]
            if re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", key):
                options[key] = str(item["name"])[:80]
    except Exception:
        if not options:
            raise
    if not options:
        raise SpeechError("no voices")
    return options


@lru_cache(maxsize=32)
def render(total, voice, narration=None):
    if type(total) is not int or total < 10 or voice not in voices():
        raise SpeechError("invalid request")
    return request("/v1/text-to-speech/" + voice + "?output_format=mp3_44100_128",
                   {"text": narration or f"{total} patients match your question.",
                    "model_id": "eleven_multilingual_v2"})
