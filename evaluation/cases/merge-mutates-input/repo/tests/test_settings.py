from settings import merge_settings, get_setting


def test_merged_values():
    merged = merge_settings({"theme": "light", "size": 12}, {"size": 14})
    assert merged == {"theme": "light", "size": 14}


def test_defaults_not_modified():
    defaults = {"theme": "light"}
    merge_settings(defaults, {"theme": "dark"})
    assert defaults == {"theme": "light"}


def test_overrides_not_modified():
    overrides = {"size": 9}
    merge_settings({"size": 1}, overrides)
    assert overrides == {"size": 9}


def test_get_setting_fallback():
    assert get_setting({}, "x", 5) == 5
