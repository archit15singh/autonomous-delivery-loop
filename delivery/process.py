"""Run a logged command in a disposable POSIX process group."""

import os
import signal
import subprocess


def logged_command(argv, cwd, output, timeout):
    """Return the leader's exit code, or None on timeout.

    Workers own this process group. Stop remaining members before handing the
    log to the caller, including when a wrapper exits before its helpers.
    """
    with subprocess.Popen(
        argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=output,
        stderr=subprocess.STDOUT, start_new_session=True,
    ) as process:
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
