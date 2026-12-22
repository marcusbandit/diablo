"""Which language he practises now: the setting practice.language, ja when it is unset or unknown. The languages are hub/lang's."""

from ... import lang, settings

SETTING = "practice.language"


def active(get_setting=None):
    """The profile of the language practised now: practice.language, or Japanese when it is unset,
    unknown or the settings cannot be read."""
    try:
        code = (get_setting or settings.get)(SETTING)
    except Exception:
        code = None
    return lang.get(code) or lang.PROFILES[lang.DEFAULT]


def code():
    return active().code


def is_active(code, get_setting=None):
    return active(get_setting).code == code
