import threading


class Connection:

    def __init__(self, hostname='localhost', userid=None,
                 password=None, virtual_host=None, port=None, insist=False,
                 ssl=False, transport=None, connect_timeout=5,
                 transport_options=None, login_method=None, uri_prefix=None,
                 heartbeat=0, failover_strategy='round-robin',
                 alternates=None, credential_provider=None, **kwargs):
        # [69 lines not shown]
        if uri_prefix:
            self.uri_prefix = uri_prefix

        self.declared_entities = set()
        self._default_channel_lock = threading.Lock()

    def revive(self, new_channel):
        """Revive connection after connection re-established."""
        with self._default_channel_lock:
            default_channel, self._default_channel = self._default_channel, None
        if default_channel and new_channel is not default_channel:
            self.maybe_close_channel(default_channel)

    def _info(self, resolve=True):
        transport_cls = self.transport_cls
        if resolve:
            transport_cls = self.resolve_aliases.get(
                transport_cls, transport_cls)
        D = self.transport.default_connection_params

        if not self.hostname and D.get('hostname'):
            logger.warning(
                "No hostname was supplied. "
                f"Reverting to default '{D.get('hostname')}'")
            hostname = D.get('hostname')
        else:
            hostname = self.hostname

        if self.uri_prefix:
            hostname = f'{self.uri_prefix}+{hostname}'

        info = (
            ('hostname', hostname),
            ('userid', self.userid or D.get('userid')),
            ('password', self.password or D.get('password')),
            ('virtual_host', self.virtual_host or D.get('virtual_host')),
            ('port', self.port or D.get('port')),
            ('insist', self.insist),
            ('ssl', self.ssl),
            ('transport', transport_cls),
            ('connect_timeout', self.connect_timeout),
            ('transport_options', self.transport_options),
            ('login_method', self.login_method or D.get('login_method')),
            ('uri_prefix', self.uri_prefix),
            ('heartbeat', self.heartbeat),
            ('failover_strategy', self._failover_strategy),
            ('alternates', self.alt),
            ('credential_provider', self.credential_provider),
        )
        return info

    def info(self):
        """Get connection info."""
        return dict(self._info())

    def as_uri(self, include_password=False, mask='**',
               getfields=itemgetter('port', 'userid', 'password',
                                    'virtual_host', 'transport')) -> str:
        """Convert connection parameters to URL form."""
        hostname = self.hostname or 'localhost'
        if self.transport.can_parse_url:
        # [12 lines not shown]
        if self.uri_prefix:
            connection_as_uri = f'{self.uri_prefix}+{hostname}'
            if not include_password:
                connection_as_uri = maybe_sanitize_url(connection_as_uri)
            return connection_as_uri
        fields = self.info()
        port, userid, password, vhost, transport = getfields(fields)
        if not include_password:
            password = mask
        elif callable(password):
            password = password()

        return as_url(
            transport, hostname, port, userid, password, quote(vhost),
            sanitize=not include_password, mask=mask,
        )

    def __repr__(self):
        return f'<Connection: {self.as_uri()} at {id(self):#x}>'

    @property
    def default_channel(self) -> Channel:
        # [13 lines not shown]
        self._ensure_connection(**conn_opts)

        if self._default_channel is None:
            with self._default_channel_lock:
                if self._default_channel is None:
                    self._default_channel = self.channel()
        return self._default_channel
