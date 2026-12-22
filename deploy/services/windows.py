"""Windows: the Service Control Manager or a scheduled task at logon would run them. Nothing is written yet."""

NAME = "windows"
WHY = "Diablo cannot install services on Windows yet; run the command of the service by hand"


def files(service):
    raise NotImplementedError(WHY)


def active(run, name):
    return False


def install(run, service, folder, fill, start=True):
    raise NotImplementedError(WHY)
