from ...part import Loop, Part, any_of, check, env


def table():
    from ... import standby

    return standby.is_standby()


PART = Part(
    id="standby",
    title="Standby hub",
    order=120,
    needs=(
        any_of(env("DIABLO_STANDBY_URL"), check("standby", table, "a [standby] table in config.toml"), label="DIABLO_STANDBY_URL, or a [standby] table on the standby"),
    ),
    loops=(Loop("standby mirror", "...standby:run", where="standby", always=True),),
    doc="docs/standby.md",
)
