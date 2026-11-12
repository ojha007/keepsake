"""The run's progress, shown on the account card in the app ("Batch 3 of 40: uploading ...")."""
from archiving.logs import log


class Progress:
    def __init__(self, st):
        self.st = st
        self.done = 0
        self.total = 0

    def say(self, message: str) -> None:
        try:
            self.st.run_fields(progress_done=self.done, progress_total=self.total, message=message)
        except Exception as e:  # noqa: BLE001 - status is nice to have
            log.warning("couldn't update status: %s", e)
