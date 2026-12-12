async def test_shutdown_during_request(http_protocol_cls: type[HTTPProtocol]):
    app = Response(b"", status_code=204)

    protocol = get_connected_protocol(app, http_protocol_cls)
    protocol.data_received(SIMPLE_GET_REQUEST)
    protocol.shutdown()  # type: ignore[attr-defined]
    await protocol.loop.run_one()
    assert b"HTTP/1.1 204 No Content" in protocol.transport.buffer
    assert protocol.transport.is_closing()


async def test_shutdown_during_streaming_sends_disconnect(http_protocol_cls: type[HTTPProtocol]):
    """When the server shuts down during an SSE/streaming response,
    receive() should return http.disconnect so the ASGI app can stop."""
    got_disconnect_event = False

    async def app(scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable):
        nonlocal got_disconnect_event

        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/event-stream")],
            }
        )
        await send({"type": "http.response.body", "body": b"data: hello\n\n", "more_body": True})

        # This simulates an SSE app waiting for disconnect
        message = await receive()
        if message["type"] == "http.disconnect":
            got_disconnect_event = True

    protocol = get_connected_protocol(app, http_protocol_cls)
    protocol.data_received(SIMPLE_GET_REQUEST)
    # Trigger server shutdown while the app is streaming
    protocol.shutdown()  # type: ignore[attr-defined]
    await protocol.loop.run_one()
    assert got_disconnect_event
    assert b"HTTP/1.1 200 OK" in protocol.transport.buffer
    assert b"data: hello" in protocol.transport.buffer
    assert protocol.transport.is_closing()


async def test_shutdown_during_streaming_allows_send_before_exit(http_protocol_cls: type[HTTPProtocol]):
    """During server shutdown, the app should still be able to send() data
    (e.g., a farewell SSE event) before returning."""
    farewell_sent = False

    async def app(scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable):
        nonlocal farewell_sent

        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"content-type", b"text/event-stream"),
                    (b"transfer-encoding", b"chunked"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": b"data: hello\n\n", "more_body": True})

        # Wait for disconnect
        message = await receive()
        assert message["type"] == "http.disconnect"

        # Send a farewell event — this should still work since the transport is open
        await send({"type": "http.response.body", "body": b"data: goodbye\n\n", "more_body": True})
        farewell_sent = True

    protocol = get_connected_protocol(app, http_protocol_cls)
    protocol.data_received(SIMPLE_GET_REQUEST)
    protocol.shutdown()  # type: ignore[attr-defined]
    await protocol.loop.run_one()
    assert farewell_sent
    assert b"data: hello" in protocol.transport.buffer
    assert b"data: goodbye" in protocol.transport.buffer
