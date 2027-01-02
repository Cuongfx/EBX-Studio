"""Everything that lives from opening the app to closing it."""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from ebx_studio.app.demo import is_demo, open_port
from ebx_studio.app.events import Event
from ebx_studio.app.instance_lock import InstanceLock
from ebx_studio.app.live_feed import FILE_NAME as LIVE_FILE
from ebx_studio.app.live_feed import LiveFeed
from ebx_studio.app.recorder import Recorder
from ebx_studio.app.tester_loop import TesterLoop
from ebx_studio.app.watchdog_link import WatchdogLink
from ebx_studio.app.worker import TesterWorker
from ebx_studio.core.expand import expand
from ebx_studio.core.program import ChargeStep, DischargeStep, Program, Step
from ebx_studio.core.protection import ChannelLimits
from ebx_studio.core.recovery import CellCheck, check_cell
from ebx_studio.core.revision import revise
from ebx_studio.device.port import Transport
from ebx_studio.device.profiles import DeviceProfile
from ebx_studio.storage import run_repository as repository
from ebx_studio.storage.run_repository import RunState, SavedRun
from ebx_studio.storage.writer import DatabaseWriter
from ebx_studio.watchdog.messages import Beat, Release, TakeOver

REQUEST_TIMEOUT_S = 30.0
DELETED_AT_ONCE = 20_000  # samples; new ones are saved in between

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TesterConfig:
    name: str  # chosen by the user and kept, because the port may change
    port: str
    profile: DeviceProfile


@dataclass(frozen=True)
class CloseReport:
    testers_not_confirmed_off: tuple[str, ...]
    all_saved: bool


class Session:
    """``on_event`` is called on tester threads, with the tester's name."""

    def __init__(
        self,
        data_folder: Path,
        testers: list[TesterConfig],
        on_event: Callable[[str, Event], None],
        on_storage_error: Callable[[Exception], None],
        open_transport: Callable[[str], Transport] = open_port,
    ) -> None:
        data_folder.mkdir(parents=True, exist_ok=True)
        self._lock = InstanceLock(data_folder / "app.lock")
        self._on_event = on_event
        self._open_transport = open_transport
        self._writer = DatabaseWriter(data_folder / "runs.sqlite", on_storage_error)
        self._watchdog = WatchdogLink(data_folder / "watchdog.log")
        try:
            self._writer.start()
        except Exception:
            self._lock.release()
            raise
        # Anything still open was cut short: a normal exit closes its runs.
        self._save(partial(_close_runs, state=RunState.INTERRUPTED))
        self._watchdog.start()
        self._feed = LiveFeed(data_folder / LIVE_FILE)
        self._feed.start()
        self._workers: dict[str, TesterWorker] = {}
        self._highest_deleted = 0
        for config in testers:
            self.add_tester(config)

    # Testers

    def add_tester(self, config: TesterConfig) -> None:
        if config.name in self._workers:
            raise ValueError(f"there already is a tester named {config.name}")
        self._feed.add(config.name, config.port)
        self._workers[config.name] = worker = self._make_worker(config)
        worker.start()

    def remove_tester(self, name: str) -> bool:
        """Stops its outputs first. False if they were not confirmed off."""
        confirmed_off = self._workers.pop(name).shutdown()
        self._feed.remove(name)
        return confirmed_off

    # Runs

    def start_run(
        self,
        tester: str,
        channel: int,
        name: str,
        program: Program,
        limits: ChannelLimits,
        typed_name: str = "",
        replace: bool = False,
    ) -> int:
        """``typed_name`` is what the user wants the saved run to be called. With
        ``replace`` an older run of that name is deleted; otherwise both are kept."""
        program = expand(program)
        run_id = self._save(
            lambda db: repository.create_run(
                db,
                tester,
                channel,
                name,
                program,
                limits,
                datetime.now(UTC),
                typed_name,
                same_name_allowed=replace,
                above=self._highest_deleted,
            )
        )
        try:
            self.request(tester, lambda loop: loop.start_program(channel, program, limits, run_id))
        except Exception:
            self._save(lambda db: repository.delete_run(db, run_id))
            raise
        if replace:  # only now, so that a start that fails costs nothing
            self._writer.post(partial(repository.delete_replaced, run_id=run_id))
        return run_id

    def request(self, tester: str, action: Callable[[TesterLoop], object]) -> object:
        """Run something on the tester's own thread and wait for it."""
        return self._workers[tester].submit(action).result(REQUEST_TIMEOUT_S)

    def change_run(
        self,
        tester: str,
        channel: int,
        steps: tuple[Step, ...],
        came_from: tuple[int | None, ...],
        resume_at: int,
    ) -> tuple[int, Program]:
        """Give a paused run other steps, or only another one to go on at. ``came_from`` is as in
        ``revise``. It stays paused. Returns the run and its program."""
        runner = self.request(tester, lambda loop: loop.runner(channel))
        run_id = self.request(tester, lambda loop: loop.run_id(channel))
        before = runner.program
        if steps == before.latest and came_from == tuple(range(len(steps))):
            target = before.first_index(before.latest_start + resume_at)
            self.request(tester, lambda loop: loop.runner(channel).jump_to(target))
            self._save_checkpoint(tester, channel, run_id)
            return run_id, before
        revision = revise(before, steps, came_from)
        program = revision.program
        target = program.first_index(program.latest_start + resume_at)
        # Saved first: the old steps are all still in it, so if the app were cut short here
        # the run could be restored.
        self._save(lambda db: repository.set_program(db, run_id, program))
        try:
            self.request(tester, lambda loop: loop.change_program(channel, revision, target))
        except Exception:
            self._save(lambda db: repository.set_program(db, run_id, before))
            raise
        self._save_checkpoint(tester, channel, run_id)
        return run_id, program

    def _save_checkpoint(self, tester: str, channel: int, run_id: int) -> None:
        """Nothing is saved in a pause otherwise."""
        checkpoint = self.request(tester, lambda loop: loop.runner(channel).checkpoint)
        if checkpoint is not None:
            now = datetime.now(UTC)
            self._save(lambda db: repository.save_checkpoint(db, run_id, now, checkpoint))

    # Resuming

    def interrupted_runs(self) -> list[SavedRun]:
        return self._save(repository.interrupted_runs)

    def load_interrupted(self, run_id: int) -> None:
        """Put the run back on its channel, paused. ``check_cell`` can then be
        asked, and ``resume`` or ``discard`` called."""
        run = self._save(lambda db: repository.get_run(db, run_id))
        if run.state is not RunState.INTERRUPTED or run.checkpoint is None:
            raise ValueError(f"run {run_id} cannot be resumed")
        self._save(lambda db: repository.set_state(db, run_id, RunState.RUNNING, None))
        try:
            self.request(
                run.tester,
                lambda loop: loop.start_program(
                    run.channel, run.program, run.limits, run_id, run.checkpoint
                ),
            )
        except Exception:
            self._save(lambda db: repository.set_state(db, run_id, RunState.INTERRUPTED, None))
            raise

    def check_cell(self, run: SavedRun) -> CellCheck | None:
        """None while there is no contact with the tester."""
        readings = self.request(run.tester, lambda loop: loop.readings)
        if readings is None or run.checkpoint is None:
            return None
        step = run.program.steps[run.checkpoint.step_index]
        active = isinstance(step, ChargeStep | DischargeStep)
        mode = run.program.command_for(step).mode if active else None
        return check_cell(run.checkpoint, mode, readings[run.channel].voltage_v)

    def resume(self, tester: str, channel: int) -> None:
        self.request(tester, lambda loop: loop.runner(channel).resume())

    def discard(self, run_id: int) -> None:
        self._save(
            lambda db: repository.set_state(db, run_id, RunState.STOPPED_BY_USER, datetime.now(UTC))
        )

    def delete_runs(self, run_ids: list[int]) -> None:
        """For good, with all their data. Runs that have not ended are kept."""
        self._highest_deleted = max(self._highest_deleted, *run_ids)
        for run_id in run_ids:
            part = partial(repository.delete_part, run_id=run_id, samples=DELETED_AT_ONCE)
            while self._save(part):
                pass

    # Closing

    def close(self, resumable: bool = False) -> CloseReport:
        """Stop every output, wait for 0 A, save everything, then let go.
        ``resumable`` is for when the user did not choose to close the app."""
        cut_short = self._save(repository.running_ids) if resumable else []
        with ThreadPoolExecutor(max_workers=max(1, len(self._workers))) as pool:
            confirmed = dict(
                zip(
                    self._workers,
                    pool.map(TesterWorker.shutdown, self._workers.values()),
                    strict=True,
                )
            )
        self._writer.post(partial(repository.keep_resumable, run_ids=cut_short))
        self._writer.post(partial(_close_runs, state=RunState.STOPPED_BY_USER))
        all_saved = self._writer.close()
        self._feed.close()
        self._watchdog.close()
        self._lock.release()
        not_off = tuple(name for name, off in confirmed.items() if not off)
        return CloseReport(not_off, all_saved)

    def _make_worker(self, config: TesterConfig) -> TesterWorker:
        recorder = Recorder(config.name, self._writer)

        def emit(event: Event) -> None:
            recorder.handle(event)
            self._feed.receive(config.name, event)
            try:
                self._on_event(config.name, event)
            except Exception:  # a display problem must not stop a test
                log.exception("an event listener failed")

        def on_beat(may_have_output: bool) -> None:
            if not is_demo(config.port):  # another process cannot reach a demo tester
                self._watchdog.send(Beat(config.port, may_have_output))

        def on_exit(all_off: bool) -> None:
            if not is_demo(config.port):
                self._watchdog.send(Release(config.port) if all_off else TakeOver(config.port))

        return TesterWorker(
            TesterLoop(lambda: self._open_transport(config.port), config.profile, emit),
            config.name,
            on_beat=on_beat,
            on_exit=on_exit,
        )

    def _save(self, job: Callable) -> object:
        return self._writer.submit(job).result(REQUEST_TIMEOUT_S)


def _close_runs(db: object, state: RunState) -> int:
    return repository.close_open_runs(db, state, datetime.now(UTC))
