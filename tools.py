# tools.py — the single tool the agent needs for handoff.
#
# Its job is to signal *that* a transfer should happen and to package the
# context. The `summary` argument makes the LLM write the one-line context
# card as part of the call, so the human gets a clean summary instead of a
# raw transcript dump.
TRANSFER_TOOL = {
    "type": "function",
    "name": "transfer_to_human",
    "description": (
        "Transfer the caller to a human staff member. Call this when the "
        "caller explicitly asks for a person, when the request is clinical, "
        "a billing dispute, or an emergency, or when you cannot resolve the "
        "request after two attempts. Always write a clear one-line summary "
        "of who is calling and why before transferring."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "reason": {
                "type": "string",
                "enum": ["asked_for_human", "clinical", "billing_dispute",
                         "emergency", "unresolved"],
            },
            "summary": {
                "type": "string",
                "description": "One sentence: who is calling and what they need. "
                               "Example: 'Maria Lopez, existing patient, crown fell "
                               "out, flying tomorrow, wants an urgent appointment.'",
            },
            "callback_number": {"type": "string"},
        },
        "required": ["reason", "summary"],
    },
}
