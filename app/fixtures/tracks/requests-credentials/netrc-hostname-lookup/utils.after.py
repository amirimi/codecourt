def get_netrc_auth(url, raise_errors=False):
    """Returns the Requests tuple auth for a given url from netrc."""

    netrc_path = find_netrc_file()
    if netrc_path is None:
        return

    ri = urlparse(url)
    host = ri.hostname

    try:
        _netrc = netrc(netrc_path).authenticators(host)
        if _netrc:
            # Return with login / password
            login_i = 0 if _netrc[0] else 1
            return (_netrc[login_i], _netrc[2])
    except (NetrcParseError, OSError):
        if raise_errors:
            raise
