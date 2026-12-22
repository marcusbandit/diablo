from ... import fleet

SETTINGS = {
    "t3.environments": lambda: ",".join(fleet.t3_hosts()),
    "t3.auto_settle": "on",
}
