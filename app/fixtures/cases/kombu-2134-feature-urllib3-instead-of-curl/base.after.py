__all__ = ('Headers', 'Response', 'Request', 'BaseClient')


class BaseClient:
    """Base class for HTTP clients.

    This class provides the basic structure and functionality for HTTP clients.
    Subclasses should implement specific HTTP client behavior.
    """

    Headers = Headers
