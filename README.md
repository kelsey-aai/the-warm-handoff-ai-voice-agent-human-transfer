# The warm handoff: transfer an AI voice agent to a human without losing context

Companion code for [The Warm Handoff: How to Transfer an AI Voice Agent to a Human Without Losing Context](https://hackernoon.com/the-warm-handoff-how-to-transfer-an-ai-voice-agent-to-a-human-without-losing-context).

Most "build an AI receptionist" tutorials end when the AI picks up the phone. This repo covers the part they skip: handing the call to a human so the caller never repeats themselves. The human takes over already knowing who is calling, why, and what has been said, and watches a live transcript while they talk.

The stack:

- **Twilio** for the phone call: Media Streams for the AI phase, a `<Conference>` for the handoff.
- **AssemblyAI-STT-3.7-Realtime-Agent** (`assemblyai-stt-3-7-realtime-agent`) to listen during the AI phase.
- **An LLM through AssemblyAI's LLM Gateway** with one tool, `transfer_to_human`, to decide when to hand off and write the context card.
- **AssemblyAI-TTS-1.1** (`assemblyai-tts-1-1`, voice `aai-kyla`) to speak, at 8 kHz `pcm_mulaw` so its audio goes straight to Twilio.
- **AssemblyAI-STT-3.7-Realtime** (`assemblyai-stt-3-7-realtime`) for the live transcript after the handoff, one session per call track.

Nothing in the speech stack can transfer a call. The LLM decides that a transfer should happen and packages the context; this code and Twilio do the routing.

## Architecture

```
  Caller ──PSTN──> Twilio number
                      │
            ┌─────────┴───────── AI phase ───────────────────┐
            │  <Connect><Stream> (bidirectional, 8 kHz μ-law) │
            ▼                                                 │
     bridge_server.py                                         │
        ├─ws──> AssemblyAI-STT-3.7-Realtime-Agent  (listens)  │
        ├─http─> LLM + transfer_to_human tool      (decides)  │
        └─ws──> AssemblyAI-TTS-1.1                 (speaks)   │
            │                                                 │
            │   tool call: transfer_to_human(summary)         │
            └──────────────────┬──────────────────────────────┘
                               ▼
                    redirect caller → <Conference>
                    + <Start><Stream> forks both tracks
                               │
              ┌────────────────┼─────────────────────┐
              ▼                ▼                      ▼
        Human dialed     transcript_server.py    Human's screen
        into conference  AssemblyAI-STT-3.7-      • context card
        (caller ↔ human) Realtime, one session    • LIVE transcript
                         per track                 (updates in real time)
```

## Files

| File | Article section | What it does |
|---|---|---|
| `tools.py` | Step 1 | The `transfer_to_human` tool in the OpenAI chat-completions format. Its `summary` argument is the context card. |
| `bridge_server.py` | Step 2 | Bridges Twilio Media Streams to AssemblyAI-STT-3.7-Realtime-Agent, the LLM and AssemblyAI-TTS-1.1. Handles barge-in, and fires the transfer when Twilio echoes the `mark` placed after the handoff line, so the line is never cut off. |
| `transfer.py` | Step 3 | `start_warm_transfer`: stores the context card, redirects the caller into a `<Conference>`, forks both audio tracks with `<Start><Stream track="both_tracks">`, and dials the human in. |
| `transcript_server.py` | Step 4 | Runs one AssemblyAI-STT-3.7-Realtime session per track and relays "Caller" and "Staff" lines to the dashboard. |
| `prompts.py` | Step 5 | The dental-office receptionist system prompt. |
| `dashboard.py` | Step 4 | A minimal page for the human: the context card on load, then the live transcript, one line per speaker and turn. |
| `main.py` | | Loads `.env`, adds the dashboard to the app from `bridge_server.py`, and is what you run. |

The five article files are identical to the listings in the article.

## Prerequisites

- Python 3.11+
- An [AssemblyAI API key](https://www.assemblyai.com/dashboard/signup). One key covers speech-to-text, text-to-speech and LLM Gateway.
- A Twilio account with a voice-capable number
- A phone number for the human who takes transferred calls
- A public HTTPS host for Twilio to reach, for example [ngrok](https://ngrok.com)

## Quick start

```bash
git clone https://github.com/kelsey-aai/the-warm-handoff-ai-voice-agent-human-transfer.git
cd the-warm-handoff-ai-voice-agent-human-transfer

python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Fill in your AssemblyAI key, Twilio credentials and numbers, and PUBLIC_HOST

uvicorn main:app --port 8000
```

In a second terminal, expose the server:

```bash
ngrok http 8000
```

Set `PUBLIC_HOST` in `.env` to the ngrok host without the scheme (for example `your-subdomain.ngrok.app`) and restart the server. In the Twilio console, set your number's Voice webhook ("A call comes in") to `https://<PUBLIC_HOST>/twilio/voice`, method POST.

Call the number. Ask a routine question, talk over the agent once to check barge-in, then say something that needs a person, such as "my crown just fell out." The human's phone rings, and their dashboard is at `https://<PUBLIC_HOST>/dashboard/handoff-<CallSid>`, with the call's SID from the Twilio console or logs.

## Configuration

| Variable | What it is |
|---|---|
| `ASSEMBLYAI_API_KEY` | Your AssemblyAI API key |
| `TWILIO_SID`, `TWILIO_TOKEN` | Twilio Account SID and Auth Token |
| `TWILIO_FROM` | Your Twilio number, used as caller ID when dialing the human |
| `HUMAN_AGENT_NUMBER` | Where transferred calls ring |
| `PUBLIC_HOST` | Your public host, no scheme |

The LLM model is `LLM_MODEL` in `bridge_server.py` (`claude-sonnet-4-6`). Any LLM Gateway model with tool calling works.

## Costs and limits

- **LLM Gateway is paid.** The free credits cover speech-to-text and text-to-speech, not LLM Gateway usage.
- **New streaming sessions are rate limited per minute:** 5 per minute on a free account and 200 per minute on a paid account. Concurrency is not capped. Each call opens two sessions in the AI phase (speech-to-text and text-to-speech) and two more when it is transferred (one per track), so plan for that if many calls arrive at once. See [Rate limits](https://www.assemblyai.com/docs/streaming/rate-limits).
- A conferenced transfer keeps your server and Twilio legs on the call until it ends, which is what keeps the transcript live. If you do not need a live transcript, a SIP REFER or `<Dial><Number>` transfer is cheaper; deliver the summary to the human's CRM or PBX before you release the call.

## Production notes

- The LLM call waits for the full reply to keep the code short. For lower latency, stream the completion and send each sentence to TTS as it completes, with one `Flush` per sentence.
- `CONTEXT_CARDS` and `SUBSCRIBERS` are in-process dictionaries, so run a single worker. Move them to a shared store such as Redis before you scale out.
- The dashboard has no authentication. Put it behind your own login before real calls go through it.
- `transfer_to_human` is a terminal tool: the redirect ends the AI conversation, so no tool result goes back to the LLM. Tools that are not terminal (booking a slot, looking up a patient) need the usual `tool` message and a second LLM call.

## Resources

- [AssemblyAI streaming speech-to-text](https://www.assemblyai.com/docs/streaming/label-speakers-and-separate-channels)
- [AssemblyAI TTS quickstart](https://www.assemblyai.com/docs/tts/getting-started/quickstart)
- [AssemblyAI LLM Gateway tool calling](https://www.assemblyai.com/docs/llm-gateway/tool-calling)
- [Twilio `<Stream>`](https://www.twilio.com/docs/voice/twiml/stream)
- [Twilio `<Conference>`](https://www.twilio.com/docs/voice/twiml/conference)

## License

MIT
