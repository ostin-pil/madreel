"""Jobs: a capture or a cut run in the background, with progress and Cancel.

The desk runs the same `capture.capture` and `cut.cut` the command line calls.
Both take a `runner` shaped like `subprocess.run`, and a job hands them its
own: it starts the program with `Popen`, reads its output as it comes, works
out how far along it is, and can stop it. So a job can do nothing the command
line cannot, and the command line keeps its plain `subprocess.run`.

Progress comes from the programs themselves:

- **ffmpeg** is given `-progress pipe:1`, which prints `out_time_us=` lines;
  the cut's length is the last `-t` on its command line.
- **Godot** prints nothing while it writes a movie (4.8 prints a summary when
  it is done, and `--print-fps` is silent under `--write-movie`). An AVI is
  read as it grows instead: every frame is one `00db` or `00dc` chunk after
  `movi`, counted against `--quit-after`. An OGV shows only the time it has
  been running.

Cancel stops the program, deletes the file it was writing, and raises
`Cancelled` out of the runner, so the caller's own clean-up runs (a capture's
`override.cfg` is removed, a cut's work folder too).

One job runs at a time per desk. A finished job stays until the next starts,
so a page reloaded after a cut still shows how it ended.
"""

import collections
import os
import struct
import subprocess
import signal
import threading
import time

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOG_LINES = 200
POLL = 0.25


class Cancelled(Exception):
    pass


class Busy(Exception):
    pass


def _flag_value(argv, flag, last=False):
    """The argument after `flag` in argv: the first one, or the last."""
    found = None
    for i, arg in enumerate(argv[:-1]):
        if arg == flag:
            found = argv[i + 1]
            if not last:
                break
    return found


class AviCounter(object):
    """Count the video frames of an AVI that is still being written.

    It keeps its place, so each call reads only what was added since the last.
    A chunk not yet whole is left for the next call.
    """

    def __init__(self, path):
        self.path = path
        self.offset = None
        self.frames = 0

    def count(self):
        try:
            with open(self.path, "rb") as handle:
                if self.offset is None:
                    head = handle.read(4096)
                    at = head.find(b"movi")
                    if head[:4] != b"RIFF" or at < 0:
                        return self.frames
                    self.offset = at + 4
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                while self.offset + 8 <= size:
                    handle.seek(self.offset)
                    head = handle.read(8)
                    tag, length = head[:4], struct.unpack("<I", head[4:])[0]
                    if tag == b"idx1":
                        break
                    end = self.offset + 8 + length + (length & 1)
                    if end > size:
                        break
                    if tag[2:] in (b"db", b"dc"):
                        self.frames += 1
                    self.offset = end
        except OSError:
            pass
        return self.frames


class Job(object):
    """One capture or cut: its state, its progress and the tail of its log."""

    def __init__(self, kind, label, steps=1, clock=time.time):
        self.kind = kind
        self.label = label
        self.steps = max(1, int(steps))
        self.clock = clock
        self.state = "running"
        self.started = clock()
        self.finished = None
        self.step = 0          # how many programs have finished
        self.fraction = None   # how far the current one is, 0..1, or None
        self.note = ""         # what the current program is doing, in words
        self.log = collections.deque(maxlen=LOG_LINES)
        self.result = None
        self.error = None
        self.cancelling = False
        self.lock = threading.Lock()
        self.process = None
        self.writing = None

    # --- what the page reads -------------------------------------------------

    def progress(self):
        if self.state == "done":
            return 1.0
        if self.fraction is None:
            return None
        return min(1.0, (self.step + self.fraction) / self.steps)

    def view(self):
        with self.lock:
            end = self.finished or self.clock()
            return {
                "kind": self.kind, "label": self.label, "state": self.state,
                "progress": self.progress(), "note": self.note,
                "step": min(self.step + 1, self.steps), "steps": self.steps,
                "seconds": round(end - self.started, 1),
                "log": list(self.log)[-40:], "result": self.result, "error": self.error,
            }

    def say(self, line):
        with self.lock:
            self.log.append(line)

    # --- cancelling ----------------------------------------------------------

    def cancel(self):
        with self.lock:
            if self.state != "running":
                return False
            self.cancelling = True
            process = self.process
        if process is not None:
            _stop(process)
        return True

    # --- the runner handed to capture.capture and cut.cut ------------------

    def runner(self, argv, capture_output=True, text=True, cwd=None, **_):
        """Run argv as subprocess.run would, reading progress as it goes."""
        if self.cancelling:
            raise Cancelled()
        argv = [str(a) for a in argv]
        godot = "--write-movie" in argv
        if godot:
            out = _flag_value(argv, "--write-movie")
            cap = _flag_value(argv, "--quit-after")
            total = int(cap) if cap and cap.isdigit() else None
            counter = AviCounter(out) if out.lower().endswith(".avi") else None
            note = "Godot is recording"
        else:
            out = argv[-1]
            length = _flag_value(argv, "-t", last=True)
            total = float(length) if length else None
            counter = None
            argv = argv[:1] + ["-progress", "pipe:1", "-nostats"] + argv[1:]
            note = "ffmpeg is cutting"

        with self.lock:
            self.fraction = 0.0 if total else None
            self.note = note
            self.writing = out
        process = subprocess.Popen(
            argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
            creationflags=NO_WINDOW, start_new_session=(os.name != "nt"))
        with self.lock:
            self.process = process
            cancelled = self.cancelling
        if cancelled:
            _stop(process)

        stdout, stderr = [], []

        def read_out():
            for line in process.stdout:
                line = line.rstrip("\r\n")
                if godot:
                    stdout.append(line)
                    if line.strip():
                        self.say(line)
                    continue
                key, _, value = line.partition("=")
                if key == "out_time_us" and total and value.strip().lstrip("-").isdigit():
                    with self.lock:
                        self.fraction = max(0.0, min(1.0, int(value) / 1e6 / total))
                elif "=" not in line and line.strip():
                    stdout.append(line)
                    self.say(line)

        def read_err():
            for line in process.stderr:
                line = line.rstrip("\r\n")
                stderr.append(line)
                if line.strip():
                    self.say(line)

        readers = [threading.Thread(target=read_out, daemon=True),
                   threading.Thread(target=read_err, daemon=True)]
        for reader in readers:
            reader.start()
        while process.poll() is None:
            if counter is not None and total:
                frames = counter.count()
                with self.lock:
                    self.fraction = min(1.0, frames / float(total))
                    self.note = "Godot has recorded %d of at most %d frames" % (frames, total)
            time.sleep(POLL)
        for reader in readers:
            reader.join(5)

        with self.lock:
            self.process = None
            self.writing = None
            cancelled = self.cancelling
            if not cancelled and process.returncode == 0:
                self.step += 1
                self.fraction = 0.0 if self.step < self.steps else 1.0
        if cancelled:
            _remove(out)
            raise Cancelled()
        return subprocess.CompletedProcess(argv, process.returncode,
                                           "\n".join(stdout), "\n".join(stderr))


def _stop(process):
    """Stop a program and everything it started.

    A Godot reached through a shim (a .cmd, a package manager's launcher) is a
    child of the program madreel started, and stopping only the parent would
    leave it writing the movie. So the whole tree goes: `taskkill /T` on
    Windows, the process group elsewhere.
    """
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                           capture_output=True, creationflags=NO_WINDOW)
        else:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()
    except (OSError, ProcessLookupError):
        try:
            process.kill()
        except OSError:
            pass


def _remove(path):
    # Windows holds a file for a moment after its writer is killed.
    for _ in range(20):
        try:
            if os.path.exists(path):
                os.remove(path)
            return
        except OSError:
            time.sleep(0.1)


class Jobs(object):
    """The one job slot of a desk."""

    def __init__(self, on_end=None):
        self.lock = threading.Lock()
        self.job = None
        self.on_end = on_end  # called with the job once it has ended

    def start(self, kind, label, work, steps=1):
        """Run work(job) in a thread; its return value becomes the result."""
        with self.lock:
            if self.job is not None and self.job.state == "running":
                raise Busy("%s is still running; wait for it or cancel it" % self.job.label)
            job = Job(kind, label, steps=steps)
            self.job = job

        def run():
            try:
                result = work(job)
                state, error = "done", None
            except Cancelled:
                result, state, error = None, "cancelled", None
            except Exception as exc:  # the page shows it; the thread must not die silently
                result, state, error = None, "failed", str(exc)
            with job.lock:
                job.result, job.state, job.error = result, state, error
                job.finished = job.clock()
                if state != "running":
                    job.note = ""
            if self.on_end:
                try:
                    self.on_end(job)
                except Exception:  # a record of the job must never break the job
                    pass

        thread = threading.Thread(target=run, daemon=True)
        job.thread = thread
        thread.start()
        return job

    def view(self):
        with self.lock:
            job = self.job
        return job.view() if job else {"state": "idle"}

    def cancel(self):
        with self.lock:
            job = self.job
        return bool(job and job.cancel())
