# urllib3/util/ssl_.py, urllib3 2.x


def ssl_wrap_socket(sock, keyfile=None, certfile=None, cert_reqs=None, ca_certs=None,
                    server_hostname=None, ssl_version=None, ciphers=None, ssl_context=None,
                    ca_cert_dir=None, key_password=None, ca_cert_data=None, tls_in_tls=False):
    context = ssl_context
    if context is None:
        # Note: This branch of code and all the variables in it are only used in tests.
        context = create_urllib3_context(ssl_version, cert_reqs, ciphers=ciphers)

    if ca_certs or ca_cert_dir or ca_cert_data:
        context.load_verify_locations(ca_certs, ca_cert_dir, ca_cert_data)

    if certfile:
        if key_password is None:
            context.load_cert_chain(certfile, keyfile)
        else:
            context.load_cert_chain(certfile, keyfile, key_password)

    return _ssl_wrap_socket_impl(sock, context, tls_in_tls, server_hostname)
