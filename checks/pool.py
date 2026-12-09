"""Worker pool for run_checks that is safe with CadQuery: spawn, capped BLAS threads, per-sample timeouts."""

# keep the imports here light: every worker imports this module to run the initializer,
# and numpy/OpenBLAS must not load before the thread caps are set
import multiprocessing as mp
import os
import signal
import time
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait

from checks.report import CheckReport

N_WORKERS = int(os.getenv("N_WORKERS", "16"))
THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")
# extra time the parent waits before giving up on a worker stuck inside OpenCascade's C++,
# where the worker's own alarm can't fire
GRACE_S = 2.0
_POLL_S = 0.05


class _Timeout(BaseException):
    # a BaseException so run_checks' own "never raise" handler can't swallow it
    pass


def _init_worker(cap_threads: bool) -> None:
    if cap_threads:
        for var in THREAD_VARS:
            os.environ[var] = "1"
    # load the heavy stack once per worker, after the caps are in place
    import cadquery  # noqa: F401

    import checks.run_checks  # noqa: F401


def make_pool(n: int = N_WORKERS, cap_threads: bool = True) -> ProcessPoolExecutor:
    # spawn, not fork: forking a process that already runs CadQuery's threads can deadlock (spike S1)
    return ProcessPoolExecutor(
        n, mp_context=mp.get_context("spawn"), initializer=_init_worker, initargs=(cap_threads,)
    )


def _on_alarm(signum: int, frame: object) -> None:
    raise _Timeout


def _failed(job: Sequence, reason: str) -> CheckReport:
    params = job[1] if len(job) > 1 and isinstance(job[1], dict) else {}
    try:
        return CheckReport(params=params, valid_solid=False, passed=False, reasons=[reason])
    except ValueError:
        return CheckReport(params={}, valid_solid=False, passed=False, reasons=[reason])


def _run_job(fn: Callable[..., CheckReport], job: Sequence, timeout_s: float) -> CheckReport:
    # runs in the worker; the alarm stops Python-level work and leaves the worker usable
    has_alarm = hasattr(signal, "setitimer")
    if has_alarm:
        signal.signal(signal.SIGALRM, _on_alarm)
        signal.setitimer(signal.ITIMER_REAL, timeout_s)
    try:
        return fn(*job)
    except _Timeout:
        return _failed(job, f"timeout after {timeout_s:g} s")
    finally:
        if has_alarm:
            signal.setitimer(signal.ITIMER_REAL, 0)


def _error_text(e: BaseException) -> str:
    text = str(e).strip()
    return f"{type(e).__name__}: {text}" if text else type(e).__name__


def check_many(
    pool: ProcessPoolExecutor,
    jobs: Sequence[Sequence],
    timeout_s: float = 5,
    fn: Callable[..., CheckReport] | None = None,
) -> list[CheckReport]:
    """Run fn(*job) (default run_checks) for every job; a timeout or crash becomes a failed report."""
    if fn is None:
        # imported here, not at the top, so workers don't load CadQuery before the thread caps
        from checks.run_checks import run_checks as fn

    reports: list[CheckReport | None] = [None] * len(jobs)
    futures: dict[int, Future] = {}
    for i, job in enumerate(jobs):
        try:
            futures[i] = pool.submit(_run_job, fn, job, timeout_s)
        except Exception as e:
            # a broken or shut-down pool: every job left gets a failed report
            reports[i] = _failed(job, f"could not start: {_error_text(e)}")

    started: dict[int, float] = {}
    while futures:
        wait(futures.values(), timeout=_POLL_S, return_when=FIRST_COMPLETED)
        now = time.monotonic()
        for i, f in list(futures.items()):
            if f.done():
                try:
                    reports[i] = f.result()
                except BaseException as e:
                    reports[i] = _failed(jobs[i], _error_text(e))
                del futures[i]
            elif f.running():
                # the clock starts when the pool hands the job to a worker, not when it was queued
                if now - started.setdefault(i, now) > timeout_s + GRACE_S:
                    reports[i] = _failed(jobs[i], f"timeout after {timeout_s:g} s")
                    del futures[i]
    return reports
