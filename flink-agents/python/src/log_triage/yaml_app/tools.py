"""Function Tools referenced by agent.yaml. The docstring becomes the Tool description."""


def lookup_known_issue(request: str) -> str:
    """Look up known issues related to a log event.

    Parameters
    ----------
    request : str
        Description of the log event to look up.
    """
    # TODO(user): define the request/result contract (opaque strings are placeholders),
    # the backing store or service, authentication, and the not-found / error behaviour.
    raise NotImplementedError("TODO(user): connect the known-issue lookup backend")
