from ...part import Loop, Part, any_of, check, env


def table():
    from ... import duty

    return duty.is_standby()


PART = Part(
    id="standby",
    title="Standby hub",
    order=120,
    needs=(
        any_of(env("DIABLO_STANDBY_URL"), check("standby", table, "a [standby] table in config.toml"), label="DIABLO_STANDBY_URL, or a [standby] table on the standby"),
    ),
    loops=(Loop("standby mirror", ".standby:run", where="standby", always=True),),
    doc="docs/standby.md",
    keys=("handover",),
    routes=".routes:router",
    always_open=("/v1/standby/status", "/v1/proof"),
    open_routes=".routes:opened",
    setup=("/v1/standby/status", "/v1/standby/snapshot", "/v1/standby/changes", "/v1/standby/replay"),
)
