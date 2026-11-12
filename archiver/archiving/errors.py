"""How a run ends: exit codes (the alert emails explain them) and the two ways out."""

EXIT_RECONNECT = 2   # Apple wants a new sign-in
EXIT_ICLOUD = 3      # listing or downloading from iCloud failed
EXIT_UPLOAD = 4      # an upload didn't verify
EXIT_INCOMPLETE = 5  # some old items couldn't be archived (the rest were)
EXIT_DELETE = 6      # removing from iCloud failed
EXIT_PREVIEWS = 7    # preview generation crashed
EXIT_STOPPED = 143   # SIGTERM

STOPPED_MESSAGE = "The run was stopped before it finished. Everything archived so far is kept; the next run carries on."


class Fail(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


class Stopped(BaseException):
    """The task was stopped (SIGTERM). A BaseException, so the "skip one bad photo and carry on" handlers
    (which catch Exception) let it through and the run ends straight away."""


def stopped(_signum, _frame):
    """SIGTERM handler: ECS sends it when a task is stopped (console, CLI, a deploy, Spot taking the machine back)."""
    raise Stopped()
