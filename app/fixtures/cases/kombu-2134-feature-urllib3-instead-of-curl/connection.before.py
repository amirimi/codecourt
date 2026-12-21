from kombu.asynchronous.aws.ext import AWSRequest, get_response


class AsyncHTTPSConnection:

    def getrequest(self):
        headers = Headers(self.headers)
        return self.Request(self.path, method=self.method, headers=headers,
                            body=self.body, connect_timeout=self.timeout,
                            request_timeout=self.timeout, validate_cert=False)
