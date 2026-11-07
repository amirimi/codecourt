"""How a model stage can fail. The services decide what each failure does to the case."""


class ModelTimedOut(Exception):
    """The stage ran past the seconds it was allowed."""


class ModelSilent(Exception):
    """The stream sent nothing for 15 seconds."""


class ModelRefused(Exception):
    """The model declined the request, and no fallback model took it."""


class ModelOutputInvalid(Exception):
    """The reply did not match its schema, or stopped before it was complete."""
