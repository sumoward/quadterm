"""A child process behind a pseudo terminal: forkpty-style on POSIX, ConPTY on Windows.

A reader thread fills a bounded buffer that the UI drains with ``take`` and a writer
thread feeds input, so neither a chatty nor a stalled child can freeze the screen.
"""

from __future__ import annotations

import codecs
import os
import queue
import subprocess
import sys
import threading
import time

BUFFER_LIMIT = 256 * 1024
EXIT_QUIET = 0.2

# Runs in the child before the real command: claim the pty as the controlling
# terminal and undo the signal dispositions Python sets for itself.
_POSIX_SHIM = """
import fcntl, os, signal, sys, termios
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
signal.signal(signal.SIGPIPE, signal.SIG_DFL)
signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
try:
    os.execvp(sys.argv[1], sys.argv[1:])
except OSError as error:
    sys.exit(f"quadterm: {sys.argv[1]}: {error.strerror}")
"""


def child_env() -> dict[str, str]:
    env = dict(os.environ)
    for name in ("LINES", "COLUMNS", "TERMCAP"):
        env.pop(name, None)
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    return env


class BasePty:
    def __init__(self) -> None:
        self.exit_status: int | None = None
        self._chunks: list[str] = []
        self._size = 0
        self._eof = False
        self._closed = threading.Event()
        self._space = threading.Condition()
        self._input: queue.Queue[str | None] = queue.Queue()

    def _start_threads(self) -> None:
        threading.Thread(target=self._read_loop, daemon=True).start()
        threading.Thread(target=self._write_loop, daemon=True).start()

    def _push(self, text: str) -> None:
        with self._space:
            while self._size >= BUFFER_LIMIT and not self._closed.is_set():
                self._space.wait(0.1)
            self._chunks.append(text)
            self._size += len(text)

    def _finish(self, status: int) -> None:
        with self._space:
            self.exit_status = status
            self._eof = True

    def take(self, limit: int) -> str:
        """Return up to ``limit`` characters of pending output without blocking."""
        with self._space:
            data = "".join(self._chunks)
            head, tail = data[:limit], data[limit:]
            self._chunks = [tail] if tail else []
            self._size = len(tail)
            self._space.notify_all()
        return head

    @property
    def finished(self) -> bool:
        """True once the child has exited and all its output has been taken."""
        with self._space:
            return self._eof and not self._chunks

    def write(self, text: str) -> None:
        if text and not self._closed.is_set() and self.exit_status is None:
            self._input.put(text)

    def _write_loop(self) -> None:
        while (text := self._input.get()) is not None:
            try:
                self._write(text)
            except Exception:  # the child went away mid-write
                return

    def close(self) -> None:
        if not self._closed.is_set():
            self._closed.set()
            self._input.put(None)
            self._terminate()

    def _read_loop(self) -> None:
        raise NotImplementedError

    def _write(self, text: str) -> None:
        raise NotImplementedError

    def resize(self, columns: int, rows: int) -> None:
        raise NotImplementedError

    def _terminate(self) -> None:
        raise NotImplementedError


class PosixPty(BasePty):
    def __init__(self, argv: list[str], cwd: str | None, columns: int, rows: int) -> None:
        super().__init__()
        master, slave = os.openpty()
        self._fd: int | None = master
        self._fd_lock = threading.Lock()
        self.resize(columns, rows)
        try:
            self._process = subprocess.Popen(
                [sys.executable, "-I", "-S", "-c", _POSIX_SHIM, *argv],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                cwd=cwd,
                env=child_env(),
                start_new_session=True,
            )
        except OSError:
            os.close(master)
            raise
        finally:
            os.close(slave)
        os.set_blocking(master, False)
        self._start_threads()

    @property
    def pid(self) -> int:
        return self._process.pid

    def _read_loop(self) -> None:
        import select

        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        fd = self._fd
        while not self._closed.is_set():
            exited = self._process.poll() is not None
            if not select.select([fd], [], [], 0.05)[0]:
                if exited:  # a background job may still hold the terminal open
                    break
                continue
            try:
                data = os.read(fd, 65536)
            except BlockingIOError:
                continue
            except OSError:
                break
            if not data:
                break
            self._push(decoder.decode(data))
        if tail := decoder.decode(b"", final=True):
            self._push(tail)
        # This thread owns the descriptor, so its number cannot be reused under a read.
        with self._fd_lock:
            os.close(fd)
            self._fd = None
        self._finish(self._process.wait())

    def _write(self, text: str) -> None:
        import select

        data = text.encode("utf-8", errors="replace")
        while data and not self._closed.is_set():
            with self._fd_lock:
                if self._fd is None:
                    return
                if select.select([], [self._fd], [], 0)[1]:
                    data = data[os.write(self._fd, data[:1024]) :]
                    continue
            time.sleep(0.01)

    def resize(self, columns: int, rows: int) -> None:
        import fcntl
        import struct
        import termios

        with self._fd_lock:
            if self._fd is not None:
                size = struct.pack("HHHH", rows, columns, 0, 0)
                fcntl.ioctl(self._fd, termios.TIOCSWINSZ, size)

    def _terminate(self) -> None:
        import signal

        if self._process.poll() is not None:
            return
        try:
            os.killpg(self._process.pid, signal.SIGHUP)
            self._process.wait(0.5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self._process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self._process.wait()
        except ProcessLookupError:
            pass


class WindowsPty(BasePty):
    def __init__(self, cmdline: str, cwd: str | None, columns: int, rows: int) -> None:
        super().__init__()
        from winpty import PTY

        program, arguments = split_program(cmdline)
        env = "".join(f"{key}={value}\0" for key, value in child_env().items())
        self._pty = PTY(columns, rows)
        self._pty.spawn(program, cmdline=arguments, cwd=cwd or os.getcwd(), env=env)
        self._start_threads()

    @property
    def pid(self) -> int | None:
        return self._pty.pid

    def _read_loop(self) -> None:
        quiet_since = None
        while not self._closed.is_set():
            try:
                alive = self._pty.isalive()
                data = self._pty.read(blocking=False)
            except Exception:  # pywinpty raises once the pipe reaches EOF
                break
            if data:
                quiet_since = None
                self._push(data)
                continue
            if not alive:  # the console host may still be flushing the last output
                quiet_since = quiet_since or time.monotonic()
                if time.monotonic() - quiet_since > EXIT_QUIET:
                    break
            time.sleep(0.01)
        status = None
        for _ in range(100):
            status = self._pty.get_exitstatus()
            if status is not None or self._closed.is_set():
                break
            time.sleep(0.01)
        self._finish(status or 0)

    def _write(self, text: str) -> None:
        self._pty.write(text)

    def resize(self, columns: int, rows: int) -> None:
        if self.exit_status is None and not self._closed.is_set():
            try:
                self._pty.set_size(columns, rows)
            except Exception:  # ConPTY may close its handle before _read_loop sees the exit
                pass

    def _terminate(self) -> None:
        if self.pid and self._pty.isalive():
            # /T takes the whole tree, such as the node process behind copilot.cmd.
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(self.pid)],
                capture_output=True,
                check=False,
            )


def split_program(cmdline: str) -> tuple[str, str | None]:
    """Split a command line with a quoted program into what ConPTY's spawn expects."""
    program, _, arguments = cmdline[1:].partition('"')
    return program, arguments if arguments.strip() else None


def spawn(argv: list[str] | str, cwd: str | None, columns: int, rows: int) -> BasePty:
    if cwd is not None and not os.path.isdir(cwd):
        raise FileNotFoundError(f"no such directory: {cwd}")
    if sys.platform == "win32":
        return WindowsPty(argv, cwd, columns, rows)
    return PosixPty(argv, cwd, columns, rows)
