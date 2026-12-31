"""Work out in the background how long a run takes."""

from ebx_studio.core.timeline import timeline
from ebx_studio.ui.context import Context
from ebx_studio.ui.live_store import RunInfo


def register_run(context: Context, run_id: int, info: RunInfo) -> None:
    context.store.register_run(run_id, info)
    context.background.run(
        lambda: timeline(info.program),
        lambda result: context.store.set_timeline(run_id, result),
        lambda error: None,  # already in the log; the run itself is fine
    )
