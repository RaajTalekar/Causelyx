from types import SimpleNamespace

from httpie.client import get_response


def test_max_redirects_option_is_applied_to_request_session():
    args = SimpleNamespace(max_redirects=1)

    actual_limit = get_response(args, config_dir=None)

    assert actual_limit == 1
