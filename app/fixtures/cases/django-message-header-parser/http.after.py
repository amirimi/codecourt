from email.message import Message
from email.utils import collapse_rfc2231_value, formatdate
from urllib.parse import quote


MAX_HEADER_LENGTH = 10_000


def parse_header_parameters(line, max_length=MAX_HEADER_LENGTH):
    """
    Parse a Content-type like header.
    Return the main content-type and a dictionary of options.

    If `line` is longer than `max_length`, `ValueError` is raised.
    """
    if max_length is not None and line and len(line) > max_length:
        raise ValueError("Unable to parse header parameters (value too long).")

    m = Message()
    m["content-type"] = line
    params = m.get_params()

    pdict = {}
    key = params.pop(0)[0].lower()
    for name, value in params:
        if not name:
            continue
        if isinstance(value, tuple):
            value = collapse_rfc2231_value(value)
        pdict[name] = value
    return key, pdict


