>>> from urllib.parse import urlparse
>>> ri = urlparse("https://user:secret@api.example.com:8443/v1")
>>> ri.netloc
'user:secret@api.example.com:8443'
>>> ri.username
'user'
>>> ri.password
'secret'
>>> ri.hostname
'api.example.com'
>>> ri.port
8443
