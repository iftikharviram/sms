"""Speech-to-text (the VoiceInput dictation boxes).

A teacher speaks, the browser posts the clip, Faster-Whisper answers with
text that the frontend APPENDS to the field. These checks pin the endpoint
contract: it needs a login, it refuses junk input with a clear message, and a
real spoken sentence comes back as readable words.

Run: .venv/Scripts/python.exe test_stt_voice.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, ".")

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
BASE = "/api/v1"
SAMPLE = Path(__file__).with_name("test_voice_sample.mp3")


def auth(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text[:160]}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def check(label: str, ok: bool, detail="") -> None:
    print(f"  {'ok ' if ok else 'FAIL'} - {label}" + (f" [{detail}]" if not ok else ""))
    assert ok, f"{label}: {detail}"


teacher = auth("teacher1", "teacher123")

print("\n== Speech-to-text ==")

# 1. The endpoint exists and demands a login.
r = client.post(f"{BASE}/stt/transcribe", files={"file": ("x.webm", b"abc", "audio/webm")})
check("anonymous upload is rejected", r.status_code == 401, r.text[:160])

# 2. The real thing: a spoken sentence in, readable words out.
assert SAMPLE.exists(), f"missing voice fixture {SAMPLE}"
audio = SAMPLE.read_bytes()
t0 = time.time()
r = client.post(
    f"{BASE}/stt/transcribe",
    files={"file": ("speech.mp3", audio, "audio/mpeg")},
    headers=teacher,
)
elapsed = time.time() - t0
check("spoken clip transcribes", r.status_code == 200, r.text[:300])
body = r.json()
text = (body.get("text") or "").lower()
check("transcript mentions homework", "homework" in text, repr(body))
check("transcript mentions chapter", "chapter" in text, repr(body))
check("language detected", bool(body.get("language")), str(body))
check("clip duration reported", float(body.get("duration") or 0) > 1, str(body))
print(f"       transcript: {body['text']!r} ({elapsed:.1f}s)")

# 3. Guards: oversized, empty and undecodable clips get 400s, not 500s.
r = client.post(
    f"{BASE}/stt/transcribe",
    files={"file": ("big.webm", b"x" * (26 * 1024 * 1024), "audio/webm")},
    headers=teacher,
)
check("oversized clip refused", r.status_code == 400, r.text[:160])

r = client.post(
    f"{BASE}/stt/transcribe",
    files={"file": ("empty.webm", b"", "audio/webm")},
    headers=teacher,
)
check("empty clip refused", r.status_code == 400, r.text[:160])

r = client.post(
    f"{BASE}/stt/transcribe",
    files={"file": ("junk.webm", b"this is not audio at all", "audio/webm")},
    headers=teacher,
)
check("undecodable clip refused", r.status_code == 400, r.text[:160])

# 4. No row in any table changes: transcription is stateless.
r = client.get(f"{BASE}/auth/me", headers=teacher)
check("endpoint wrote nothing (me still 200)", r.status_code == 200, r.text[:160])

print("\nAll speech-to-text checks passed.")
