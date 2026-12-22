"""macOS: launchd would run the same services from a property list each. Nothing is written yet."""

NAME = "launchd"
WHY = "Diablo cannot install services on macOS yet; run the command of the service by hand"


def files(service):
    raise NotImplementedError(WHY)


def active(run, name):
    return False


def install(run, service, folder, fill, start=True):
    raise NotImplementedError(WHY)
