> **Archived.** This repo is archived and no longer maintained. It is built on the deprecated Voice Agent API. For the current approach, see [how to transfer a voice agent call to a human](https://www.assemblyai.com/blog/voice-agent-transfer-to-human).

# The warm handoff: transferring an AI voice agent to a human without dropping context

Companion code for the tutorial **"The warm handoff: transferring an AI voice agent to a human without dropping context."**

Almost every "build an AI receptionist" tutorial ends the moment the AI picks up. Production agents fail at the part those tutorials skip: handing the call to a human without making the caller repeat themselves. This repo builds a **warm handoff** — the human takes over already knowing who's on the line, why they called, and what's been said — on the [AssemblyAI Voice Agent API](https://www.assemblyai.com/products/voice-agent-api) for the conversation and Twilio for the telephony.

> **The Voice Agent API has no native "transfer to human" primitive.** It's a conversation engine (STT + LLM + TTS + turn detection + tool calling over one WebSocket); it doesn't own the PSTN connection, so it can't route a call. The agent's job is to *decide* a transfer should happen and *package the context* via a `transfer_to_human` tool. Your code and Twilio do the routing.

## Architecture

```
  Caller ──PSTN──> Twilio number
                      │
            ┌─────────┴───────── AI phase ──────────┐
            │  <Connect><Stream> (bidirectional)     │
            ▼                                         │
     bridge_server.py ──ws──> Voice Agent API         │
            │                   STT + LLM + TTS        │
            │   tool.call: transfer_to_human(summary)  │
            └──────────────────┬───────────────────────┘
                               ▼
                    redirect caller → <Conference>
                    + <Start><Stream> forks leg audio
                               │
              ┌────────────────┼─────────────────────┐
              ▼                ▼                      ▼
        Human dialed     transcript_server.py    Human's screen
        into conference  Universal-3 Pro          • context card
        (caller ↔ human) Streaming (u3-rt-pro)    • LIVE transcript
                         speaker_labels: true
```

## Files

| File | Article section | What it does |
|---|---|---|
| `tools.py` | Step 1 | The `transfer_to_human` tool definition (carries the one-line `summary`). |
| `bridge_server.py` | Step 2 | Bridges Twilio Media Streams ↔ Voice Agent API. Fires the transfer on `reply.done` (not on `tool.call`) so the agent's handoff line isn't clipped. |
| `transfer.py` | Step 3 | `start_warm_transfer`: redirects the caller into a `<Conference>`, forks the audio with `<Start><Stream>`, dials the human in. |
| `transcript_server.py` | Step 4 | Runs standalone Universal-3 Pro Streaming on the forked audio and relays a speaker-labeled transcript to a minimal dashboard. |
| `prompts.py` | Step 5 | The dental-office receptionist system prompt. |
| `config.py` | — | Shared clients/endpoints/state (small refactor so the article's modules can import shared objects). |
| `main.py` | — | Mounts all routes on one FastAPI app. |

## Two transfer mechanisms

- **Conferenced bridge** (built here): you stay in the media path, so a live Universal-3 Pro Streaming transcript keeps running across the handoff. Costs more (you hold the legs) but it's the only way to give the human a transcript that's still updating.
- **SIP REFER** (the cheaper alternative): the carrier re-bridges the legs and you drop out of the media path — so the live transcript ends at transfer. Deliver context *before* you release (a CRM/PBX screen-pop).

## Two auth schemes (don't mix them up)

| API | Endpoint | Authorization header |
|---|---|---|
| Voice Agent API | `wss://agents.assemblyai.com/v1/ws` | `Bearer <API_KEY>` |
| Streaming STT (Universal-3 Pro) | `wss://streaming.assemblyai.com/v3/ws` | `<API_KEY>` (raw, **no** `Bearer`) |

Copy-pasting the `Bearer` version into a Streaming connection is the most common cause of a 401 when bridging the two.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in your keys/numbers
uvicorn main:app --port 8000
```

Expose the server publicly (e.g. `ngrok http 8000`), set `PUBLIC_HOST` to that host, and point your Twilio number's **Voice webhook** at `https://<host>/twilio/voice`. The human dashboard for a call lives at `https://<host>/dashboard/handoff-<callSid>`.

## Notes

- On **Python 3.13+**, `audioop` was removed from the stdlib; `requirements.txt` pulls in the `audioop-lts` drop-in backport automatically.
- The code talks to live third-party services (Twilio, AssemblyAI) and is meant as a working reference, not a turnkey deployment — wire in your own persistence, auth, and error handling before production.

## License

MIT
