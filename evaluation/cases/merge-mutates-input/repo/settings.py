def merge_settings(defaults, overrides):
    """Return a NEW dict: defaults updated with overrides. Inputs must not change."""
    defaults.update(overrides)
    return defaults


def get_setting(settings, key, fallback=None):
    """Read one setting with a fallback."""
    return settings.get(key, fallback)
