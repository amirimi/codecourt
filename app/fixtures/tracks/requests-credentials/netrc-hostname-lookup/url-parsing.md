# How a URL is read

`urlparse` splits a URL into parts. For `https://user:secret@api.example.com:8443/v1`:

| Part | Value |
| --- | --- |
| `netloc` | `user:secret@api.example.com:8443` |
| `username` | `user` |
| `password` | `secret` |
| `hostname` | `api.example.com` |
| `port` | `8443` |

urllib3 opens the connection to the `hostname`. `.netrc` names hosts in `machine` lines and has no ports.
