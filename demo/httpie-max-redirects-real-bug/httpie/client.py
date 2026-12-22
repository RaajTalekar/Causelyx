"""Small reproduction of HTTPie's get_response session setup."""


class RequestSession:
    """Tiny test double for the Requests session used by HTTPie."""

    def __init__(self):
        self.max_redirects = 30

    def request(self):
        # In the original program, this is where the HTTP request is sent.
        return self.max_redirects


def get_requests_session():
    return RequestSession()


def get_response(args, config_dir):
    """Create a session and send a request using the CLI options."""
    requests_session = get_requests_session()

    # BUG: args.max_redirects is not copied onto requests_session.
    return requests_session.request()
