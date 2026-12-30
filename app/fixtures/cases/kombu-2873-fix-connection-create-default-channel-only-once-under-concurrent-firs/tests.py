class test_Connection:

    def test_auto_reconnect_default_channel(self):
        # tests GH issue: #1208
        # Tests that default_channel automatically reconnects when connection
        # closed
        c = Connection('memory://')
        c._closed = True
        with patch.object(
            c, '_connection_factory', side_effect=c._connection_factory
        ) as cf_mock:
            c.default_channel
            cf_mock.assert_called_once_with()

    def test_default_channel_created_once_under_concurrency(self):
        # Tests GH issue: #2869
        # Concurrent first access to default_channel must create
        # exactly one channel; the second caller reuses it instead
        # of creating (and orphaning) a second one.
        conn = Connection('memory://')
        created = []
        orig_channel = Connection.channel

        def counting_channel(self):
            # Widen the race window so both threads are inside
            # channel() before either one assigns _default_channel.
            time.sleep(0.2)
            chan = orig_channel(self)
            created.append(chan)
            return chan

        with patch.object(Connection, 'channel', counting_channel):
            threads = [
                threading.Thread(target=lambda: conn.default_channel)
                for _ in range(2)
            ]
            [t.start() for t in threads]
            [t.join() for t in threads]

        assert len(created) == 1
        assert conn.default_channel is created[0]

    def test_revive_when_default_channel(self):
        conn = self.conn
        defchan = conn._default_channel = Mock()
        conn.revive(Mock())

        defchan.close.assert_called_with()
        assert conn._default_channel is None

    def test_SimpleQueue(self):
        conn = self.conn
        q = conn.SimpleQueue('foo')
        assert q.channel is conn.default_channel
        chan = conn.channel()
        q2 = conn.SimpleQueue('foo', channel=chan)
        assert q2.channel is chan

    def test_SimpleBuffer(self):
        conn = self.conn
        q = conn.SimpleBuffer('foo')
        assert q.channel is conn.default_channel
        chan = conn.channel()
        q2 = conn.SimpleBuffer('foo', channel=chan)
        assert q2.channel is chan

    def test_Producer(self):
        conn = self.conn
        assert isinstance(conn.Producer(), Producer)
        assert isinstance(conn.Producer(conn.default_channel), Producer)

    def test_Consumer(self):
        conn = self.conn
        assert isinstance(conn.Consumer(queues=[]), Consumer)
        assert isinstance(
            conn.Consumer(queues=[], channel=conn.default_channel),
            Consumer)
