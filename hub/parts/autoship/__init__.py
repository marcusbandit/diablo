import os

from ...part import Loop, Part, Row, check, env


def under_systemd():
    return bool(os.environ.get("INVOCATION_ID"))


PART = Part(
    id="autoship",
    title="Updates after a merge",
    order=270,
    needs=(
        env("DIABLO_REPO", "DIABLO_REPO, the GitHub repo to follow"),
        check("systemd", under_systemd, "the hub running as a systemd unit"),
    ),
    loops=(Loop("autoship", "...autoship:run", where="both"),),
    switch="DIABLO_AUTOSHIP",
    offers={"autoship": "...autoship"},
    doc="docs/api.md",
    page=(
        Row("autoship.enabled", "himself", "Updates himself"),
    ),
    keys=("autoship",),
)
