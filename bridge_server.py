# bridge_server.py — the AI phase: bridge Twilio Media Streams <-> Voice Agent API.
#
# Twilio sends G.711 mu-law at 8 kHz; the Voice Agent API accepts it natively
# when you set the encoding to `audio/pcmu`. Endpoint specifics:
#   - Auth header is `Authorization: Bearer <key>` (the Bearer prefix is unique
#     to the Voice Agent API; the standalone Streaming API uses the raw key).
#   - The first message is a `session.update` with all config nested under a
#     `session` object. There is no `session.start`.
#   - Wait for `session.ready` before sending any `input.audio` frames.
import asyncio
import json

import websockets
from fastapi import Request, WebSocket
from fastapi.responses import Response

from config import ASSEMBLYAI_KEY, VOICE_AGENT_WS, app
from prompts import SYSTEM_PROMPT
from tools import TRANSFER_TOOL
from transfer import start_warm_transfer


@app.post("/twilio/voice")
async def twilio_voice(request: Request):
    host = request.url.hostname
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Connect>
    <Stream url="wss://{host}/media-stream" />
  </Connect>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


@app.websocket("/media-stream")
async def media_stream(twilio_ws: WebSocket):
    await twilio_ws.accept()
    call_sid = {"value": None}
    stream_sid = {"value": None}

    session_config = {
        "type": "session.update",
        "session": {
            "system_prompt": SYSTEM_PROMPT,
            "tools": [TRANSFER_TOOL],
            "input": {"format": {"encoding": "audio/pcmu"}},
            "output": {"voice": "sophie", "format": {"encoding": "audio/pcmu"}},
        },
    }

    async with websockets.connect(
        VOICE_AGENT_WS,
        additional_headers={"Authorization": f"Bearer {ASSEMBLYAI_KEY}"},
    ) as va_ws:
        await va_ws.send(json.dumps(session_config))
        ready = asyncio.Event()
        transferring = asyncio.Event()
        pending_transfer = {"args": None}

        async def pump_twilio_to_va():
            async for raw in twilio_ws.iter_text():
                event = json.loads(raw)
                kind = event.get("event")
                if kind == "start":
                    stream_sid["value"] = event["start"]["streamSid"]
                    call_sid["value"] = event["start"]["callSid"]
                elif kind == "media" and ready.is_set():
                    await va_ws.send(json.dumps({
                        "type": "input.audio",
                        "audio": event["media"]["payload"],
                    }))
                elif kind == "stop":
                    return

        async def pump_va_to_twilio():
            async for raw in va_ws:
                event = json.loads(raw)
                t = event.get("type")
                if t == "session.ready":
                    ready.set()
                elif t == "reply.audio" and stream_sid["value"]:
                    await twilio_ws.send_text(json.dumps({
                        "event": "media",
                        "streamSid": stream_sid["value"],
                        "media": {"payload": event["data"]},
                    }))
                elif t == "tool.call" and event["name"] == "transfer_to_human":
                    # Stash the transfer; fire it on the next reply.done so the
                    # agent's "one moment" line finishes playing before we move
                    # the call. Acting here would clip the handoff line.
                    pending_transfer["args"] = event.get("arguments", {})
                elif t == "reply.done":
                    if pending_transfer["args"] and not transferring.is_set():
                        transferring.set()
                        asyncio.create_task(
                            start_warm_transfer(call_sid["value"],
                                                pending_transfer["args"])
                        )

        await asyncio.gather(pump_twilio_to_va(), pump_va_to_twilio())
