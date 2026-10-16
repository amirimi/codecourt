class SessionRedirectMixin(object):

    def resolve_redirects(self, resp, req, stream=False, timeout=None,
                          verify=True, cert=None, proxies=None, yield_requests=False, **adapter_kwargs):
        """Receives a Response. Returns a generator of Responses or Requests."""
        url = self.get_redirect_target(resp)
        while url:
            prepared_request = req.copy()
            prepared_request.url = to_native_string(url)

            # Rebuild auth and proxy information.
            proxies = self.rebuild_proxies(prepared_request, proxies)
            self.rebuild_auth(prepared_request, resp)

            resp = self.send(prepared_request, stream=stream, timeout=timeout, verify=verify,
                             cert=cert, proxies=proxies, allow_redirects=False, **adapter_kwargs)
            url = self.get_redirect_target(resp)
