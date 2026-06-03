# transfer.py — execute the warm transfer (conferenced bridge).
#
# We redirect the caller's live call into a conference, fork the conference
# audio to our transcript server, and dial the human in. The caller never
# hears a disconnect — the AI's voice fades into hold audio, then the human
# joins.
from config import CONTEXT_CARDS, HUMAN_NUMBER, PUBLIC_HOST, TWILIO_FROM, twilio


async def start_warm_transfer(call_sid: str, args: dict):
    conference = f"handoff-{call_sid}"
    CONTEXT_CARDS[conference] = {
        "reason": args.get("reason"),
        "summary": args.get("summary"),
        "callback": args.get("callback_number"),
    }

    # 1. Redirect the caller into a conference, and fork the leg audio
    #    to our transcript server with <Start><Stream>.
    #    <Start><Stream> is a one-way fork that runs ALONGSIDE <Dial>, unlike
    #    <Connect><Stream>, which takes over the call.
    caller_twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Start>
    <Stream url="wss://{PUBLIC_HOST}/transcript-stream?room={conference}" />
  </Start>
  <Dial>
    <Conference startConferenceOnEnter="false"
                waitUrl="https://twimlets.com/holdmusic">{conference}</Conference>
  </Dial>
</Response>"""
    # Inline TwiML on an in-progress call abandons the current <Connect><Stream>
    # and runs the new TwiML. (Twilio supports `twiml=` directly; max ~4000 chars.)
    twilio.calls(call_sid).update(twiml=caller_twiml)

    # 2. Dial the human into the same conference. They enter and the
    #    conference starts; the caller comes off hold automatically.
    twilio.calls.create(
        to=HUMAN_NUMBER,
        from_=TWILIO_FROM,
        twiml=f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Dial>
    <Conference startConferenceOnEnter="true"
                endConferenceOnExit="true">{conference}</Conference>
  </Dial>
</Response>""",
    )
