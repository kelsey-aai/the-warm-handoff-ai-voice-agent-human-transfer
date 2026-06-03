# config.py — shared clients, endpoints, and in-process state.
#
# The article splits the code across bridge_server.py, transfer.py, and
# transcript_server.py. Those modules share a few objects (the FastAPI app,
# the Twilio client, and two dicts). To keep the snippets in the article
# verbatim while making the repo runnable, those shared objects live here and
# the other modules import them.
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from twilio.rest import Client

load_dotenv()

# --- Endpoints ---------------------------------------------------------------
# Voice Agent API (all-in-one STT + LLM + TTS). Auth = "Bearer <key>".
VOICE_AGENT_WS = "wss://agents.assemblyai.com/v1/ws"
# Standalone Universal-3 Pro Streaming STT. Auth = raw API key, NO "Bearer".
STREAMING_WS = "wss://streaming.assemblyai.com/v3/ws"

# --- Credentials / config (from environment; see .env.example) ---------------
ASSEMBLYAI_KEY = os.environ["ASSEMBLYAI_API_KEY"]
TWILIO_SID = os.environ["TWILIO_SID"]
TWILIO_TOKEN = os.environ["TWILIO_TOKEN"]
TWILIO_FROM = os.environ["TWILIO_FROM"]            # your Twilio caller ID
HUMAN_NUMBER = os.environ["HUMAN_AGENT_NUMBER"]    # where the human is dialed
PUBLIC_HOST = os.environ["PUBLIC_HOST"]            # your public https/wss host

# --- Shared objects ----------------------------------------------------------
twilio = Client(TWILIO_SID, TWILIO_TOKEN)
app = FastAPI()

# conference_name -> context card, read by the human's dashboard on page load
CONTEXT_CARDS: dict = {}
# room -> set of human dashboard websockets subscribed to this call's transcript
SUBSCRIBERS: dict = {}
