"""event_id: the id of one GridState and its Nats-Msg-Id (design doc › Mac mini › NATS path › Identity).

    event_id = uuid5(NAMESPACE_URL, f"{node_id}:{id}:{frame_seq}")

NAMESPACE_URL is the RFC 4122 URL namespace, 6ba7b811-9dad-11d1-80b4-00c04fd430c8. The name string
is node_id, id and the decimal frame_seq joined by ":". Pi160's publisher passes its SessionId as id.
The result is the canonical lowercase 36-character form, as GridState.event_id and Nats-Msg-Id carry it.
The recorder reads it from the Nats-Msg-Id header and never derives it.
"""

import uuid

NAMESPACE = uuid.NAMESPACE_URL
SEPARATOR = ":"


def event_id(node_id: str, id: str, frame_seq: int) -> str:
    # A ":" inside node_id or id would let two different triples share one name string.
    for label, part in (("node_id", node_id), ("id", id)):
        if not isinstance(part, str) or not part or SEPARATOR in part:
            raise ValueError(f"{label} must be a non-empty str without {SEPARATOR!r}: {part!r}")
    if isinstance(frame_seq, bool) or not isinstance(frame_seq, int) or frame_seq < 0:
        raise ValueError(f"frame_seq must be an int >= 0: {frame_seq!r}")
    return str(uuid.uuid5(NAMESPACE, f"{node_id}{SEPARATOR}{id}{SEPARATOR}{frame_seq}"))
