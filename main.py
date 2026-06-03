# main.py — wire the app together and run.
#
# Importing the two server modules registers their routes on the shared
# FastAPI `app` defined in config.py:
#   - bridge_server:     POST /twilio/voice, WS /media-stream
#   - transcript_server: WS /transcript-stream, GET /dashboard/{room},
#                        WS /dashboard/{room}/ws
#
# Run with:  uvicorn main:app --port 8000
# Then expose it publicly (e.g. ngrok) and point your Twilio number's Voice
# webhook at  https://<your-host>/twilio/voice  and set PUBLIC_HOST to that host.
import bridge_server  # noqa: F401  (registers routes on the shared app)
import transcript_server  # noqa: F401  (registers routes on the shared app)
from config import app  # noqa: F401  (exported for `uvicorn main:app`)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
