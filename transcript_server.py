# transcript_server.py
import asyncio, base64, json, os
from urllib.parse import urlencode

import websockets
from fastapi import APIRouter, WebSocket

ASSEMBLYAI_KEY = os.environ["ASSEMBLYAI_API_KEY"]
STT_URL = "wss://streaming.assemblyai.com/v3/ws?" + urlencode({
    "speech_model": "assemblyai-stt-3-7-realtime",
    "sample_rate": 8000,              # match the telephony source — don't upsample
    "encoding": "pcm_mulaw",          # Twilio's format, no conversion
})
LABELS = {"inbound": "Caller", "outbound": "Staff"}

router = APIRouter()

# room -> set of human dashboard websockets subscribed to this call
SUBSCRIBERS = {}


@router.websocket("/transcript-stream/{room}")
async def transcript_stream(twilio_ws: WebSocket, room: str):
    await twilio_ws.accept()
    auth = {"Authorization": ASSEMBLYAI_KEY}

    async with websockets.connect(STT_URL, additional_headers=auth) as caller_ws, \
               websockets.connect(STT_URL, additional_headers=auth) as staff_ws:
        sockets = {"inbound": caller_ws, "outbound": staff_ws}
        buffers = {"inbound": bytearray(), "outbound": bytearray()}

        async def forward_audio():
            async for raw in twilio_ws.iter_text():
                event = json.loads(raw)
                if event.get("event") == "media":
                    track = event["media"]["track"]
                    buffer = buffers[track]
                    buffer += base64.b64decode(event["media"]["payload"])
                    if len(buffer) >= 800:        # 100 ms of 8 kHz μ-law
                        await sockets[track].send(bytes(buffer))
                        buffer.clear()
                elif event.get("event") == "stop":
                    return

        async def relay_transcript(track: str):
            async for raw in sockets[track]:
                msg = json.loads(raw)
                if msg.get("type") == "Turn" and msg.get("transcript"):
                    line = {
                        "speaker": LABELS[track],
                        "turn": msg["turn_order"],
                        "text": msg["transcript"],
                        "final": msg.get("end_of_turn", False),
                    }
                    for ws in list(SUBSCRIBERS.get(room, [])):
                        await ws.send_text(json.dumps(line))

        tasks = [asyncio.create_task(forward_audio()),
                 asyncio.create_task(relay_transcript("inbound")),
                 asyncio.create_task(relay_transcript("outbound"))]
        _, pending = await asyncio.wait(
            tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
