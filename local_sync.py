"""On-demand local snapshot refresh. No watcher, network, or provider polling."""
from pathlib import Path
import sqlite3
import time

REFRESH_AGE = 15.0


def file_mark(path):
    try:
        s=path.lstat()
        return s.st_mtime_ns,s.st_size,s.st_ino
    except OSError:
        return None


def local_signature(source, root, connection):
    source,root=Path(source),Path(root)
    try:
        # Changed by *other* SQLite connections, including an explicit local sc push.
        version=connection.execute("PRAGMA data_version").fetchone()[0]
    except (sqlite3.Error, IndexError, TypeError):
        version=None
    paths=(source,root/"config/directions.json",root/"config/directions.local.json",root/"state/work-quota.json")
    return (*map(file_mark,paths),version)


_INITIAL=object()


class ActiveSnapshot:
    """Refresh changed local data immediately; age/Git/Release Control at most every 15s.

    Called by one loopback handler thread. Browser inactivity leaves this idle.
    Remember the *pre-read* stamp so a writer racing the import gets retried.
    """
    def __init__(self, base, build, signature, timer=time.monotonic, initial=_INITIAL):
        self.snapshot=base
        self.build=build
        self.signature=signature
        self.timer=timer
        self.built_at=timer()
        self.stamp=signature() if initial is _INITIAL else initial

    def get(self):
        stamp=self.signature()
        moment=self.timer()
        if stamp!=self.stamp or moment-self.built_at>=REFRESH_AGE:
            snapshot=self.build()
            self.snapshot,self.stamp,self.built_at=snapshot,stamp,moment
        return self.snapshot
