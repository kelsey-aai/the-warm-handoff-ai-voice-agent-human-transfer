# transcript_server.py — keep the transcript live with Universal-3 Pro Streaming.
#
# The forked audio (from <Start><Stream>) lands on /transcript-stream. We open
# a standalone Universal-3 Pro Streaming session and relay a speaker-labeled
# transcript to the human's dashboard. This is a DIFFERENT endpoint from the
# Voice Agent API: the standalone Streaming API at wss://streaming.assemblyai.com/v3/ws.
#
#   - `speech_model` is required (no default). Use `u3-rt-pro`.
#   - `speaker_labels: true` tags each turn with a speaker (A, B).
#   - Auth is the RAW API key in the Authorization header — no "Bearer" prefix.
#
# Codec note: Twilio's forked audio is 8 kHz G.711 mu-law, but the standalone
# Streaming API examples stream 16-bit PCM. We decode mu-law to PCM16 with
# audioop.ulaw2lin and declare the true sample rate (sample_rate=8000). Don't
# upsample to 16 kHz hoping for accuracy — you can't invent detail telephony
# already discarded.
import asyncio
import base64
import json
from urllib.parse import urlencode

import websockets
from fastapi import WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

# `audioop` was removed in Python 3.13. On 3.13+ install the drop-in backport:
#     pip install audioop-lts
import audioop  # noqa: E402

from config import ASSEMBLYAI_KEY, CONTEXT_CARDS, STREAMING_WS, SUBSCRIBERS, app


@app.websocket("/transcript-stream")
async def transcript_stream(twilio_ws: WebSocket):
    await twilio_ws.accept()
    room = twilio_ws.query_params.get("room", "default")

    params = urlencode({
        "speech_model": "u3-rt-pro",     # Universal-3 Pro Streaming
        "sample_rate": 8000,             # match the telephony source — don't upsample
        "speaker_labels": "true",        # who said what across the handoff
        "max_speakers": 2,               # caller + human
        "format_turns": "true",
    })
    async with websockets.connect(
        f"{STREAMING_WS}?{params}",
        additional_headers={"Authorization": ASSEMBLYAI_KEY},  # raw key, no "Bearer"
    ) as aai_ws:

        async def forward_audio():
            async for raw in twilio_ws.iter_text():
                event = json.loads(raw)
                if event.get("event") == "media":
                    mulaw = base64.b64decode(event["media"]["payload"])
                    pcm16 = audioop.ulaw2lin(mulaw, 2)  # mu-law -> 16-bit PCM
                    await aai_ws.send(pcm16)

        async def relay_transcript():
            async for raw in aai_ws:
                msg = json.loads(raw)
                if msg.get("type") == "Turn":
                    line = {
                        "speaker": msg.get("speaker_label", "?"),
                        "text": msg.get("transcript", ""),
                        "final": msg.get("end_of_turn", False),
                    }
                    for ws in list(SUBSCRIBERS.get(room, [])):
                        await ws.send_text(json.dumps(line))

        await asyncio.gather(forward_audio(), relay_transcript())


# --- Minimal human dashboard ------------------------------------------------
# The human's screen renders the context card from CONTEXT_CARDS[room] the
# moment the page loads, then appends each Turn line as it arrives over the
# dashboard websocket. By the time they say "Hi Maria," they've read the
# summary and watched the last few exchanges scroll by.
_DASHBOARD_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>Handoff — {room}</title>
<style>
  body {{ font: 16px system-ui, sans-serif; margin: 2rem; }}
  #card {{ background: #fff7e6; border: 1px solid #f0c36d; padding: 1rem;
           border-radius: 8px; margin-bottom: 1rem; }}
  .line {{ margin: .25rem 0; }} .spk {{ font-weight: 600; }}
</style></head><body>
<div id="card"><strong>Context</strong><div id="summary">(loading…)</div></div>
<div id="transcript"></div>
<script>
  const card = {card_json};
  document.getElementById("summary").textContent =
    (card.summary || "(no summary)") + (card.callback ? "  ·  callback: " + card.callback : "");
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(proto + "://" + location.host + "/dashboard/{room}/ws");
  ws.onmessage = (e) => {{
    const m = JSON.parse(e.data);
    const div = document.createElement("div");
    div.className = "line";
    div.innerHTML = '<span class="spk">' + m.speaker + ':</span> ' + m.text;
    document.getElementById("transcript").appendChild(div);
  }};
</script></body></html>"""


@app.get("/dashboard/{room}")
async def dashboard_page(room: str):
    card = CONTEXT_CARDS.get(room, {})
    html = _DASHBOARD_HTML.format(room=room, card_json=json.dumps(card))
    return HTMLResponse(html)


@app.websocket("/dashboard/{room}/ws")
async def dashboard_ws(ws: WebSocket, room: str):
    await ws.accept()
    SUBSCRIBERS.setdefault(room, set()).add(ws)
    try:
        while True:
            # We only push to the human; keep the socket open until they leave.
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        SUBSCRIBERS.get(room, set()).discard(ws)
