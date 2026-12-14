# bridge_server.py
import asyncio, base64, json, os
from urllib.parse import urlencode

import httpx
import websockets
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import Response

from prompts import SYSTEM_PROMPT
from tools import TRANSFER_TOOL
from transcript_server import router as transcript_router
from transfer import start_warm_transfer

ASSEMBLYAI_KEY = os.environ["ASSEMBLYAI_API_KEY"]
AUTH = {"Authorization": ASSEMBLYAI_KEY}

STT_URL = "wss://streaming.assemblyai.com/v3/ws?" + urlencode({
    "speech_model": "assemblyai-stt-3-7-realtime-agent",
    "sample_rate": 8000,
    "encoding": "pcm_mulaw",          # Twilio's format, no conversion
})
TTS_URL = "wss://tts.us.assemblyai.com/v1/ws?" + urlencode({
    "voice_id": "aai-kyla",
    "model_id": "assemblyai-tts-1-1",
    "language": "english",
    "sample_rate": 8000,
    "encoding": "pcm_mulaw",          # ready to hand to Twilio
    "word_boundaries": "false",
})
LLM_URL = "https://llm-gateway.assemblyai.com/v1/chat/completions"
LLM_MODEL = "claude-sonnet-4-6"

GREETING = "Thanks for calling Bright Smile Dental. How can I help?"
HANDOFF_LINE = "Let me get one of our team members for you. One moment."

app = FastAPI()
app.include_router(transcript_router)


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
    state = {"stream_sid": None, "call_sid": None, "speaking": False,
             "dropping": False, "transfer": None, "reply": None}
    messages = [{"role": "system", "content": SYSTEM_PROMPT
                 + f'\n\nYou have already greeted the caller with: "{GREETING}"'}]

    async with websockets.connect(STT_URL, additional_headers=AUTH) as stt_ws, \
               websockets.connect(TTS_URL, additional_headers=AUTH) as tts_ws, \
               httpx.AsyncClient(timeout=30) as http:

        # The TTS server speaks first: Begin, or Error for a bad key or parameter.
        first = json.loads(await tts_ws.recv())
        if first["type"] == "Error":
            raise RuntimeError(f"TTS: {first['error']}")

        async def to_twilio(payload: dict):
            payload["streamSid"] = state["stream_sid"]
            await twilio_ws.send_text(json.dumps(payload))

        async def speak(text: str):
            state["speaking"] = True
            await tts_ws.send(json.dumps({"type": "Generate", "text": text}))
            await tts_ws.send(json.dumps({"type": "Flush"}))

        async def respond(user_text: str):
            messages.append({"role": "user", "content": user_text})
            resp = await http.post(
                LLM_URL,
                headers={"authorization": ASSEMBLYAI_KEY},
                json={"model": LLM_MODEL, "messages": messages,
                      "tools": [TRANSFER_TOOL], "max_tokens": 200},
            )
            resp.raise_for_status()

            text, transfer_args = "", None
            for choice in resp.json()["choices"]:
                message = choice["message"]
                text += message.get("content") or ""
                for call in message.get("tool_calls") or []:
                    if call["function"]["name"] == "transfer_to_human":
                        transfer_args = json.loads(call["function"]["arguments"])

            if transfer_args:
                # Stash the transfer. It fires after the handoff line has played.
                state["transfer"] = transfer_args
                text = text or HANDOFF_LINE
            if not text:
                return

            messages.append({"role": "assistant", "content": text})
            # Tell the speech model what the agent just said. It helps on short
            # answers such as "yes" or a spelled-out name.
            await stt_ws.send(json.dumps(
                {"type": "UpdateConfiguration", "agent_context": text}))
            await speak(text)

        async def from_twilio():
            buffer = bytearray()
            async for raw in twilio_ws.iter_text():
                event = json.loads(raw)
                kind = event.get("event")
                if kind == "start":
                    state["stream_sid"] = event["start"]["streamSid"]
                    state["call_sid"] = event["start"]["callSid"]
                    await speak(GREETING)
                elif kind == "media":
                    buffer += base64.b64decode(event["media"]["payload"])
                    if len(buffer) >= 800:        # 100 ms of 8 kHz μ-law
                        await stt_ws.send(bytes(buffer))
                        buffer.clear()
                elif kind == "mark":
                    # Twilio echoes a mark once the audio before it has played.
                    state["speaking"] = False
                    if event["mark"]["name"] == "transfer":
                        await asyncio.to_thread(
                            start_warm_transfer,
                            state["call_sid"], state["transfer"])
                elif kind == "stop":
                    return

        async def from_stt():
            async for raw in stt_ws:
                msg = json.loads(raw)
                kind = msg.get("type")
                if kind == "SpeechStarted":
                    # Barge-in: the caller spoke over the agent.
                    if state["speaking"] and not state["transfer"]:
                        state["dropping"] = True
                        state["speaking"] = False
                        await tts_ws.send(json.dumps({"type": "Cancel"}))
                        await to_twilio({"event": "clear"})
                elif kind == "Turn" and msg.get("end_of_turn"):
                    if msg.get("transcript") and not state["transfer"]:
                        state["reply"] = asyncio.create_task(
                            respond(msg["transcript"]))

        async def from_tts():
            async for raw in tts_ws:
                msg = json.loads(raw)
                kind = msg.get("type")
                if kind == "Audio" and not state["dropping"]:
                    # Base64 μ-law at 8 kHz, the payload Twilio expects.
                    await to_twilio({"event": "media",
                                     "media": {"payload": msg["audio"]}})
                elif kind == "FlushDone" and not state["dropping"]:
                    name = "transfer" if state["transfer"] else "reply"
                    await to_twilio({"event": "mark", "mark": {"name": name}})
                elif kind == "Cancelled":
                    state["dropping"] = False
                elif kind == "Error":
                    raise RuntimeError(f"TTS: {msg['error']}")

        tasks = [asyncio.create_task(job())
                 for job in (from_twilio, from_stt, from_tts)]
        _, pending = await asyncio.wait(
            tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
