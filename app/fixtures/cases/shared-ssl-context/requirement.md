# Client certificates

The `cert` argument on a request, or `Session.cert`, is the "SSL client cert file (.pem)" for that request or session.

A client certificate applies only to the request or session that supplies it. A request that passes no `cert` presents no client certificate.
