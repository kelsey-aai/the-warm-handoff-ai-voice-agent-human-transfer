# main.py: load .env, then serve everything from one FastAPI app.
#
# bridge_server.app already carries the Twilio routes and the transcript
# router (see the article). This file adds the human dashboard and loads the
# environment before the modules read it.
#
# Run with:  uvicorn main:app --port 8000
from dotenv import load_dotenv

load_dotenv()

from bridge_server import app  # noqa: E402
from dashboard import router as dashboard_router  # noqa: E402

app.include_router(dashboard_router)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
