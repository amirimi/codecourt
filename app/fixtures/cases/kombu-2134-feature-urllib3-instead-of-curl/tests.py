class test_AsyncHTTPSConnection(AWSCase):

    def test_request_with_cert_path_https(self):
        x = AsyncHTTPSConnection("https://example.com")
        request = x.getrequest()
        assert request.validate_cert is True
        assert request.ca_certs is not None
        assert request.ca_certs.endswith('.pem')
