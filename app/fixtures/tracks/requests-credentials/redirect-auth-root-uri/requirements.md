# What a redirect does to Authorization

Gathered from issue 4716, the PR's review and the Requests documentation.

1. Authorization never follows a redirect to another origin. An origin is the scheme, the host and the port.
2. One exception stays for compatibility: the same host, from `http` on its default port to `https` on its default port. Earlier releases allowed it and callers rely on it.
3. A redirect that stays on the same origin keeps Authorization. The documentation says Authorization headers "will be removed if you get redirected off-host", and nothing more.

`urlparse` reports a port written in the URL, such as `:443`, as that number, and a port left out as `None`.
