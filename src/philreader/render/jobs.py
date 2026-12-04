"""In-process render queue (filled in by T055)."""


class JobManager:
    def __init__(self, state):
        self.state = state

    async def shutdown(self) -> None:
        return None
