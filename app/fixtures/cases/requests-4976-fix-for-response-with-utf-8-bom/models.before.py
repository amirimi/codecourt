class Response(object):

    @property
    def text(self):
        # [17 lines not shown]

        # Fallback to auto-detected encoding.
        if self.encoding is None:
            encoding = self.apparent_encoding

        # Decode unicode from given encoding.
        try:
            content = str(self.content, encoding, errors='replace')
            # [10 lines not shown]
