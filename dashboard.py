# dashboard.py: a minimal screen for the human who takes the call.
#
# GET /dashboard/{room} serves a page that shows the context card from
# transfer.CONTEXT_CARDS the moment it loads. The page then opens a websocket
# on the same path and subscribes to transcript_server.SUBSCRIBERS[room], so
# Turn lines appear as they arrive. Each line is keyed by speaker and turn
# number and overwritten as updates come in, because every Turn message
# carries the whole turn so far.
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

from transcript_server import SUBSCRIBERS
from transfer import CONTEXT_CARDS

router = APIRouter()

_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Handoff</title>
<style>
  body { font: 16px system-ui, sans-serif; margin: 2rem; max-width: 48rem; }
  #card { background: #fff7e6; border: 1px solid #f0c36d; padding: 1rem;
          border-radius: 8px; margin-bottom: 1rem; }
  .line { margin: .25rem 0; } .partial { color: #777; }
  .spk { font-weight: 600; margin-right: .4rem; }
</style></head><body>
<div id="card"><strong>Context</strong><div id="summary"></div></div>
<div id="transcript"></div>
<script>
  const card = __CARD__;
  const parts = [card.summary || "(no summary yet: reload once the transfer starts)"];
  if (card.reason) parts.push("reason: " + card.reason);
  if (card.callback) parts.push("callback: " + card.callback);
  document.getElementById("summary").textContent = parts.join("  ·  ");

  const lines = {};
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(proto + "://" + location.host + location.pathname);
  ws.onmessage = (event) => {
    const m = JSON.parse(event.data);
    const key = m.speaker + ":" + m.turn;
    let div = lines[key];
    if (!div) {
      div = document.createElement("div");
      div.className = "line";
      div.innerHTML = '<span class="spk"></span><span class="text"></span>';
      div.querySelector(".spk").textContent = m.speaker + ":";
      document.getElementById("transcript").appendChild(div);
      lines[key] = div;
    }
    div.querySelector(".text").textContent = m.text;
    div.classList.toggle("partial", !m.final);
  };
</script></body></html>"""


@router.get("/dashboard/{room}")
async def dashboard_page(room: str):
    card = json.dumps(CONTEXT_CARDS.get(room, {})).replace("<", "\\u003c")
    return HTMLResponse(_PAGE.replace("__CARD__", card))


@router.websocket("/dashboard/{room}")
async def dashboard_ws(ws: WebSocket, room: str):
    await ws.accept()
    SUBSCRIBERS.setdefault(room, set()).add(ws)
    try:
        while True:
            # The server only pushes; keep the socket open until the human leaves.
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        SUBSCRIBERS.get(room, set()).discard(ws)
