class Response(object):

    def __init__(self):
        # [48 lines not shown]
        self._error = None

    def iter_content(self, chunk_size=1, decode_unicode=False):
        # [16 lines not shown]
        def generate():
            # Special case for urllib3.
            if hasattr(self.raw, 'stream'):
                # [13 lines not shown]
                finally:
                    # if we had an error - throw the saved error
                    if self._error:
                    # [27 lines not shown]

    @property
    def content(self):
        # [14 lines not shown]
        if self._error is not None:
            raise self._error

        self._content_consumed = True
        # don't need to release the connection; that's been handled by urllib3
        # since we exhausted the data.
        return self._content

    @property
    def text(self):
        # [17 lines not shown]

        # Fallback to auto-detected encoding.
        if self.encoding is None:
            encoding = self.apparent_encoding
        # Forcefully remove BOM from UTF-8
        elif self.encoding.lower() == 'utf-8':
            encoding = 'utf-8-sig'

        # Decode unicode from given encoding.
        try:
            content = str(self.content, encoding, errors='replace')
            # [10 lines not shown]
