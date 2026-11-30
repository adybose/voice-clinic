"""End-to-end interpreter check: acts like the doctor app (RTVI over a 'chat'
data channel), speaks a recorded English question and Hindi answer, and prints
each turn with its timings. Run via scripts/check-interpreter.sh, which starts a
separate API on a copy of the database.

    uv run python -m clinic_api.interpreter.e2e_check <api base url> <email> <password> <appointment id>
"""
import asyncio
import json
import sys
import tempfile
import time
import urllib.request
import uuid
import wave
from pathlib import Path

from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.contrib.media import MediaPlayer

from clinic_api.ai.sarvam import SarvamClient
from clinic_api.config import get_settings

BASE, EMAIL, PASSWORD, APPOINTMENT = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
# (language, text, silence after in seconds). The last doctor line has a short
# mid-sentence pause, to check that it is not split into two turns.
CLIPS = [
    ("en-IN", "What is the problem? Since when do you have it?", 9),
    ("hi-IN", "मुझे दो दिन से गले में दर्द है।", 9),
    ("en-IN", "So take this tablet,", 0.5),
    ("en-IN", "twice a day after food.", 9),
]


async def make_conversation(folder: Path) -> Path:
    """Sarvam TTS clips joined with silences (time for the translations to play)."""
    client = SarvamClient(get_settings())
    paths = []
    for i, (lang, text, _) in enumerate(CLIPS):
        paths.append(await client.tts_to_file(text, lang, folder / f"clip{i}.wav"))
    clips = [wave.open(str(p), "rb") for p in paths]
    params = clips[0].getparams()
    silence = lambda s: b"\x00" * int(params.framerate * s) * params.sampwidth * params.nchannels
    out_path = folder / "conversation.wav"
    with wave.open(str(out_path), "wb") as out:
        out.setparams(params)
        out.writeframes(silence(4))
        for clip, (_, _, pause) in zip(clips, CLIPS):
            out.writeframes(clip.readframes(clip.getnframes()))
            out.writeframes(silence(pause))
    return out_path


def call(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"null")

async def main(wav: Path) -> int:
    t0 = time.monotonic()
    stamp = lambda: f"{time.monotonic() - t0:5.1f}s"
    token = call("POST", "/api/auth/login", {"email": EMAIL, "password": PASSWORD})["token"]
    start = call("POST", f"/api/appointments/{APPOINTMENT}/sessions", {"kind": "consultation"}, token)
    print(stamp(), "session", start["session_id"])

    pc = RTCPeerConnection()
    player = MediaPlayer(str(wav))
    pc.addTrack(player.audio)
    got_audio = {"frames": 0, "at_turn": 0}

    @pc.on("track")
    def on_track(track):
        async def drain():
            while True:
                try:
                    await track.recv()
                    got_audio["frames"] += 1
                except Exception:
                    return
        asyncio.ensure_future(drain())

    dc = pc.createDataChannel("chat", ordered=True)
    bot_ready = asyncio.Event()

    @dc.on("open")
    def on_open():
        print(stamp(), "data channel open -> client-ready")
        dc.send(json.dumps({"label": "rtvi-ai", "type": "client-ready", "id": uuid.uuid4().hex[:8],
                            "data": {"version": "2.4.0", "about": {"library": "e2e-script"}}}))

    @dc.on("message")
    def on_message(raw):
        try:
            msg = json.loads(raw)
        except Exception:
            return
        kind = msg.get("type")
        if kind == "bot-ready":
            print(stamp(), "bot-ready")
            bot_ready.set()
        elif kind == "server-message":
            d = msg.get("data") or {}
            if d.get("type") == "turn":
                got_audio["at_turn"] = got_audio["frames"]
                print(stamp(), f"TURN {d['role']}: {d['source_text']!r} -> {d['translated_text']!r} voice={d.get('voice')} "
                               f"unsure={d['unsure']} stt={d['stt_ms']}ms translate={d['translate_ms']}ms")
            elif d.get("type") == "turn_timing":
                print(stamp(), f"  timing: tts_first_audio={d['tts_first_audio_ms']}ms total={d['total_ms']}ms")
            elif d.get("type") == "status":
                if d["status"].startswith("listening") and got_audio["frames"] > got_audio["at_turn"]:
                    print(stamp(), f"  audio frames played for that turn: {got_audio['frames'] - got_audio['at_turn']}")
                    got_audio["at_turn"] = got_audio["frames"]
                print(stamp(), "  status:", d["status"])
        elif kind in ("error", "error-response"):
            print(stamp(), "RTVI error:", msg.get("data"))

    await pc.setLocalDescription(await pc.createOffer())
    answer = call("POST", start["connection_url"], {"sdp": pc.localDescription.sdp, "type": "offer"})
    await pc.setRemoteDescription(RTCSessionDescription(sdp=answer["sdp"], type=answer["type"]))
    print(stamp(), "answer set; waiting for bot-ready")
    try:
        await asyncio.wait_for(bot_ready.wait(), timeout=15)
    except asyncio.TimeoutError:
        print(stamp(), "NO bot-ready after 15 s; pc state:", pc.connectionState, "dc:", dc.readyState)
    await asyncio.sleep(42)
    print(stamp(), "translated audio frames received:", got_audio["frames"])
    stop = call("POST", f"/api/sessions/{start['session_id']}/stop", token=token)
    for t in stop["turns"]:
        print("saved:", t["role"], t["source_text"], "->", t["translated_text"], "| stt", t["stt_ms"], "translate", t["translate_ms"], "tts", t["tts_first_audio_ms"], "total", t["total_ms"])
    await pc.close()
    ok = bot_ready.is_set() and len(stop["turns"]) >= 3 and got_audio["frames"] > 0
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        wav = asyncio.run(make_conversation(Path(tmp)))
        sys.exit(asyncio.run(main(wav)))
