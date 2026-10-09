class Session:
    def prepare_request(self, request):
        """Constructs a PreparedRequest for transmission, merging this session's settings."""
        # If the Authentication tuple/object and the Authorization header have
        # not been set and the environment settings are trusted, then try to
        # create the Authentication tuple from .netrc.
        if (
            not (auth := request.auth)
            and not self.auth
            and ("authorization" not in {header.lower() for header in request.headers})
            and ("authorization" not in {header.lower() for header in self.headers})
            and self.trust_env
        ):
            auth = get_netrc_auth(request.url)

        p = PreparedRequest()
        p.prepare(
            method=request.method.upper(),
            url=request.url,
            headers=merge_setting(request.headers, self.headers, dict_class=CaseInsensitiveDict),
            auth=merge_setting(auth, self.auth),
        )
        return p
