from ...part import Part, setting

PART = Part(
    id="fleetview",
    title="Fleet viewer",
    order=30,
    needs=(
        setting("fleet.url", "DIABLO_FLEET_URL or the fleet.url setting, the fleet viewer's address"),
    ),
    modules=("machines",),
    tools=("fleet_where", "fleet_power"),
    packs=("fleet",),
    keys=("fleet",),
)
