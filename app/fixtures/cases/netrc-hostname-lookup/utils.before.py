def get_netrc_auth(url, raise_errors=False):
    """Returns the Requests tuple auth for a given url from netrc."""

    netrc_path = find_netrc_file()
    if netrc_path is None:
        return

    ri = urlparse(url)

    # Strip port numbers from netloc. This weird `if...encode`` dance is
    # used for Python 3.2, which doesn't support unicode literals.
    splitstr = b":"
    if isinstance(url, str):
        splitstr = splitstr.decode("ascii")
    host = ri.netloc.split(splitstr)[0]

    try:
        _netrc = netrc(netrc_path).authenticators(host)
        if _netrc:
            # Return with login / password
            login_i = 0 if _netrc[0] else 1
            return (_netrc[login_i], _netrc[2])
    except (NetrcParseError, OSError):
        if raise_errors:
            raise
