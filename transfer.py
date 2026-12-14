# transfer.py (called from bridge_server)
import os
from twilio.rest import Client

twilio = Client(os.environ["TWILIO_SID"], os.environ["TWILIO_TOKEN"])
HUMAN_NUMBER = os.environ["HUMAN_AGENT_NUMBER"]
PUBLIC_HOST = os.environ["PUBLIC_HOST"]  # your https/wss host

CONTEXT_CARDS = {}  # conference_name -> summary, read by the human's screen


def start_warm_transfer(call_sid: str, args: dict):
    conference = f"handoff-{call_sid}"
    CONTEXT_CARDS[conference] = {
        "reason": args.get("reason"),
        "summary": args.get("summary"),
        "callback": args.get("callback_number"),
    }

    # 1. Redirect the caller into a conference, and fork both audio tracks
    #    to our transcript server with <Start><Stream>.
    caller_twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Start>
    <Stream url="wss://{PUBLIC_HOST}/transcript-stream/{conference}"
            track="both_tracks" />
  </Start>
  <Dial>
    <Conference startConferenceOnEnter="false"
                waitUrl="https://twimlets.com/holdmusic?Bucket=com.twilio.music.classical">{conference}</Conference>
  </Dial>
</Response>"""
    twilio.calls(call_sid).update(twiml=caller_twiml)

    # 2. Dial the human into the same conference. They enter and the
    #    conference starts; the caller comes off hold automatically.
    twilio.calls.create(
        to=HUMAN_NUMBER,
        from_=os.environ["TWILIO_FROM"],
        twiml=f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Dial>
    <Conference startConferenceOnEnter="true"
                endConferenceOnExit="true">{conference}</Conference>
  </Dial>
</Response>""",
    )
