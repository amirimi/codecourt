class Session:
    def prepare_request(self, request):
        """Constructs a PreparedRequest for transmission, merging this session's settings."""
        # Set environment's basic authentication if not explicitly set.
        auth = request.auth
        if self.trust_env and not auth and not self.auth:
            auth = get_netrc_auth(request.url)

        p = PreparedRequest()
        p.prepare(
            method=request.method.upper(),
            url=request.url,
            headers=merge_setting(request.headers, self.headers, dict_class=CaseInsensitiveDict),
            auth=merge_setting(auth, self.auth),
        )
        return p
