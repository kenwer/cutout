"""Tell the Windows installer that the app is running.

The installer waits until this mutex is gone, because it cannot replace files that are in use.
"""

import sys

# Never change it: an installer has to find the app of any older version. The same name is in
# packaging/cutout.iss.
MUTEX_NAME = "de.ken.cutout.running"

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    def hold_running_mutex() -> None:
        """Hold the mutex until the process ends, in whatever way."""
        create = ctypes.WinDLL("kernel32").CreateMutexW
        create.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        create.restype = wintypes.HANDLE
        # The handle is never closed. Windows does it when the process ends. Without the mutex, the
        # app still works, so an error is ignored.
        create(None, False, MUTEX_NAME)

else:

    def hold_running_mutex() -> None:
        """Do nothing, because other systems can replace an app that is running."""
