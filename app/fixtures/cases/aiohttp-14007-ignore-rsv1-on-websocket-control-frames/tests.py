class PatchableWebSocketReader(WebSocketReader):

    def parse_frame(
        self, data: bytes
    ) -> list[tuple[bool, int, bytes | bytearray, int]]:
        # This method is overridden to allow for patching in tests.
        frames: list[tuple[bool, int, bytes | bytearray, int]] = []

        def _handle_frame(
            fin: bool,
            opcode: int,
            payload: bytes | bytearray,
            compressed: int,
        ) -> None:
            # This method is overridden to allow for patching in tests.
            frames.append((fin, opcode, payload, compressed))

        with mock.patch.object(self, "_handle_frame", _handle_frame):
            self._feed_data(data)
        return frames


def test_parse_frame_header_new_data_err(parser: PatchableWebSocketReader) -> None:
    with pytest.raises(WebSocketError) as msg:
        parser._feed_data(struct.pack("!BB", 0b00000000, 0b00000000))
    assert msg.value.code == WSCloseCode.PROTOCOL_ERROR
    assert str(msg.value) == "Continuation frame for non started message"


def test_close_frame_invalid_2(
    out: WebSocketDataQueue, parser: PatchableWebSocketReader
) -> None:
    data = build_close_frame(code=1)

    with pytest.raises(WebSocketError) as ctx:
        parser._feed_data(data)

    assert ctx.value.code == WSCloseCode.PROTOCOL_ERROR


@pytest.mark.parametrize("code", (5000, 9999, 65535))
def test_close_frame_invalid_code_above_range(
    parser: PatchableWebSocketReader, code: int
) -> None:
    data = build_close_frame(code=code)

    with pytest.raises(WebSocketError) as ctx:
        parser._feed_data(data)

    assert ctx.value.code == WSCloseCode.PROTOCOL_ERROR


@pytest.mark.parametrize("opcode", (WSMsgType.PING, WSMsgType.PONG, WSMsgType.CLOSE))
def test_control_frame_with_rsv1(
    out: WebSocketDataQueue, parser: PatchableWebSocketReader, opcode: WSMsgType
) -> None:
    # RSV1 on control frames is ignored for interop.
    # https://datatracker.ietf.org/doc/html/rfc7692#section-6.1
    parser._feed_data(PACK_LEN1(0xC0 | opcode, 0))
    parser._feed_data(build_frame(b"hello", WSMsgType.TEXT, ZLibBackend=ZLibBackend))

    assert out._buffer[0].type is opcode
    assert out._buffer[1] == WSMessageText(data="hello", size=5, extra="")


@pytest.mark.parametrize("opcode", (WSMsgType.PING, WSMsgType.PONG, WSMsgType.CLOSE))
def test_control_frame_with_rsv1_no_compress(
    out: WebSocketDataQueue, opcode: WSMsgType
) -> None:
    # RSV1 is still rejected when compression was not negotiated.
    parser_no_compress = PatchableWebSocketReader(
        out, 0, compress=False, decode_text=True
    )
    with pytest.raises(WebSocketError) as ctx:
        parser_no_compress._feed_data(PACK_LEN1(0xC0 | opcode, 0))

    assert ctx.value.code == WSCloseCode.PROTOCOL_ERROR
