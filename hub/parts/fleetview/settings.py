from ... import localenv

SETTINGS = {
    "fleet.url": lambda: localenv.get("DIABLO_FLEET_URL"),
}
