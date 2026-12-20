"""io/boards: request framing, reply lines to BoardReplied, admission and loss over loopback TCP."""

import asyncio
import json
import socket
import struct

import pytest

from tests.conftest import WIRE
from topst_nav.core.protocol import HEADER_FORMAT, HEADER_SIZE, MAX_JPEG
from topst_nav.io.boards import TcpBoards, encode_request, reply_event


def test_request_matches_the_golden_bytes(golden_request):
    seq, jpeg = golden_request
    assert encode_request(seq, jpeg) == (WIRE / "aig_request.bin").read_bytes()


@pytest.mark.parametrize("length", [0, MAX_JPEG + 1])
def test_request_refuses_bad_lengths(length):
    with pytest.raises(ValueError):
        encode_request(1, b"\x00" * length)


def test_reply_event_takes_the_seq_and_strips_the_newline():
    line = (WIRE / "aig_reply_golden.jsonl").read_bytes().splitlines(keepends=True)[0]
    event = reply_event("aig", line, last_sent=7)
    assert (event.board, event.seq) == ("aig", 7)
    assert event.raw == line.rstrip(b"\n") and not event.raw.endswith(b"\n")


def test_bad_jpeg_reply_is_passed_on_with_its_own_seq():
    # AI-G answers a JPEG it cannot decode with an error line and no boxes; step() rejects it.
    event = reply_event("aig", b'{"seq":12,"crc":5,"error":"BAD_JPEG"}\n', last_sent=12)
    assert event.seq == 12 and b"BAD_JPEG" in event.raw


@pytest.mark.parametrize("line", [b"not json\n", b'{"seq":"7"}\n', b"[1,2]\n", b'{"seq":-1}\n', b'{"seq":true}\n'])
def test_reply_without_a_readable_seq_answers_the_request_in_flight(line):
    assert reply_event("d3", line, last_sent=41).seq == 41


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_tcp_exchange_admission_and_loss():
    async def scenario():
        replies, lost = [], []
        port = free_port()
        boards = TcpBoards({"aig": "127.0.0.1", "d3": "::1"}, host=["127.0.0.1", "::1"], port=port)
        await boards.open(replies.append, lost.append)

        aig_r, aig_w = await asyncio.open_connection("127.0.0.1", port)
        # A second connection from AI-G's address while AI-G is connected is refused.
        dup_r, dup_w = await asyncio.open_connection("127.0.0.1", port)
        assert await dup_r.read() == b""
        d3_r, d3_w = await asyncio.open_connection("::1", port)
        await asyncio.wait_for(boards.connected(), 2)

        boards.send(7, b"\xff\xd8jpeg\xff\xd9")
        for reader in (aig_r, d3_r):
            header = await reader.readexactly(HEADER_SIZE)
            assert struct.unpack(HEADER_FORMAT, header) == (7, 8)
            assert await reader.readexactly(8) == b"\xff\xd8jpeg\xff\xd9"

        aig_w.write(json.dumps({"seq": 7, "crc": 1, "boxes": []}).encode() + b"\n")
        d3_w.write(b'{"seq": 7}\n')
        await asyncio.sleep(0.1)
        assert sorted((e.board, e.seq) for e in replies) == [("aig", 7), ("d3", 7)]
        assert lost == []

        d3_w.close()  # a board that goes away is the crash path
        await asyncio.sleep(0.1)
        assert lost and lost[0].startswith("d3")
        await boards.close()
        aig_w.close()

    asyncio.run(scenario())


def test_unknown_address_is_not_admitted():
    async def scenario():
        boards = TcpBoards({"aig": "192.0.2.1", "d3": "192.0.2.2"}, host="127.0.0.1", port=0)
        await boards.open(lambda e: None, lambda why: None)
        r, w = await asyncio.open_connection("127.0.0.1", boards.port)
        assert await asyncio.wait_for(r.read(), 2) == b""
        await boards.close()

    asyncio.run(scenario())
