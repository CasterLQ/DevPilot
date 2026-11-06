"""Acceptance subprocess ownership via a Windows parent handle or POSIX lifetime pipe."""

import os
import signal
import subprocess
import sys
import threading


class OwnedProcess(subprocess.Popen):
    def __init__(self, *args, **kwargs):
        env = dict(kwargs.pop("env", None) or os.environ)
        env["P2_OWNED_PROCESS"] = "1"
        env["P2_OWNER_PID"] = str(os.getpid())
        kwargs["env"] = env
        kwargs["stdin"] = subprocess.DEVNULL if os.name == "nt" else subprocess.PIPE
        if os.name != "nt":
            kwargs["start_new_session"] = True
        super().__init__(*args, **kwargs)
        # communicate() closes stdin. Keep one private, non-inheritable write handle
        # for the lifetime of this owning process; no secret/message is sent on it.
        self.owner_pipe = os.fdopen(os.dup(self.stdin.fileno()), "wb") if self.stdin else None

    def close_owner(self):
        if self.owner_pipe:
            self.owner_pipe.close()
        if self.stdin and not self.stdin.closed:
            self.stdin.close()


def watch_owner():
    if os.environ.get("P2_OWNED_PROCESS") != "1":
        return

    # Windows process handles track this exact process lifetime even if its PID
    # is later reused. No standard-stream locks are held during native imports.
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x00100000, False, int(os.environ["P2_OWNER_PID"]))

        def read_owner():
            if handle:
                try:
                    kernel.WaitForSingleObject(handle, 0xFFFFFFFF)
                finally:
                    kernel.CloseHandle(handle)
    else:
        descriptor = os.dup(sys.stdin.fileno())

        def read_owner():
            try:
                os.read(descriptor, 1)
            finally:
                os.close(descriptor)

    def watch():
        try:
            read_owner()
        except (OSError, ValueError):
            pass
        # EOF means the owner closed or died, including forceful termination.
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(os.getpid()), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
            else:
                os.killpg(os.getpgrp(), signal.SIGKILL)
        finally:
            os._exit(87)

    threading.Thread(target=watch, daemon=True, name="p2-owner-lifetime").start()
