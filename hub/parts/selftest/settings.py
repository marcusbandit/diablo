from ... import localenv

SETTINGS = {
    "selftest.enabled": "on",
    "selftest.every_min": "45",
    "selftest.units": lambda: localenv.get("DIABLO_SELFTEST_UNITS") or (
        "system:diablo-hub,diablo-door,diablo-reminders,mail-code-monitor,diablo-standby,diablo-ears,diablo-presence,"
        "diablo-fast,diablo-pool,diablo-stt,diablo-stagehand,pushup,fleet-web,vitals-agent"
    ),
    "selftest.repeat": "3",
    "selftest.retest_s": "90",
    "selftest.disk_pct": "90",
    "selftest.mem_pct": "8",
    "selftest.phone_stale_h": "24",
    "selftest.fix": "on",
    "selftest.fix_envs": lambda: localenv.get("DIABLO_SELFTEST_FIX_ENVS"),
    "selftest.fix_model": "claude-opus-5-6",
    "selftest.fix_effort": "high",
    "selftest.fix_backoff_h": "6",
    "selftest.fix_attempts": "3",
    "selftest.quiet_h": "6",
    "selftest.speak": "on",
}
