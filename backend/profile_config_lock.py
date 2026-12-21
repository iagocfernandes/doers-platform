"""Cooperative lock for Doers writers on a local POSIX Hermes home.

Lock the stable directory, not config.yaml (atomic replacement changes its
inode). External CLI, gateway and maintenance writes must also participate
or be scheduled separately. This is not a transaction across native files.
"""
from contextlib import contextmanager
import fcntl
import os
import time


@contextmanager
def profile_config_lock(home):
    fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        deadline = time.monotonic() + 3
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError('profile config busy') from None
                time.sleep(.025)
        if not os.path.samestat(os.fstat(fd), home.stat(follow_symlinks=False)):
            raise OSError('profile changed')
        yield
    finally:
        os.close(fd)