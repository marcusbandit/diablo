def needed(text, machine, state):
    """The Japanese rules come with a [japanese] note and while coach mode is on."""
    return ["japanese"] if state.get("nihongo") or state.get("coaching") else []
