"""Per-game files and exclusive keyboard ownership. No game imports here."""
from pathlib import Path
import time
import os
import sys
import threading

def paths(root, key):
    if not key.isascii() or not key.isidentifier() or key.lower()!=key:
        raise ValueError("Unknown game")
    base=Path(root).resolve()
    direct=base/key
    if direct.resolve()!=direct:raise ValueError('Shared game folder')
    return direct

class Profile:
    def __init__(self,root,key):
        self.base=paths(root,key)
    def file(self,kind,name=None):
        if kind not in ('settings','stats','hotkeys','pictures','paths','logs','screens'):
            raise ValueError('Unknown data type')
        group=kind in ('logs','paths','pictures','screens')
        if group!=(name is not None):raise ValueError('File name required only for grouped data.')
        if group:
            if (not isinstance(name,str) or not name or len(name)>120 or name.startswith('.') or
                any(x not in '_.-' and not x.isalnum() for x in name) or name.endswith('.') or Path(name).is_reserved()):
                raise ValueError('Invalid file name.')
            p=self.base/kind/name
        else:p=self.base/(kind+'.json')
        if p.resolve()!=p:raise ValueError('Unexpected file location')
        p.parent.mkdir(exist_ok=True,parents=True)
        return p

class Keys:
    def __init__(self,game,owner):
        self.game=game
        self.owner=owner
        self._map={}
        self._lock=threading.RLock()
        self._open=True
    def bind(self,key,handler):
        with self._lock:
            if not self._open or key in self._map or not callable(handler):
                raise ValueError('Key unavailable')
            self._map[key]=handler
    def send(self,key):
        with self._lock:
            if not self._open or self.game!=self.owner() or key not in self._map:return False
            self._map[key]()
            return True
    def close(self):
        with self._lock:
            self._open=False
            self._map.clear()

# A surviving child keeps the same named app mutex open if its parent exits first.
# No hotkeys exist in the supervisor. The child never starts if the parent lock is gone.
_guard=None
def retain(parent):
    global _guard
    if sys.platform!='win32' or not parent or _guard:return True
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenMutexW.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.LPCWSTR]
    kernel.OpenMutexW.restype=wintypes.HANDLE
    _guard=kernel.OpenMutexW(0x00100000,False,r'Local\XinRosaMacroRunning')
    return bool(_guard)

def occupied():
    if os.name!='nt':return False
    import ctypes
    from ctypes import wintypes
    api=ctypes.WinDLL('kernel32',use_last_error=True)
    api.OpenMutexW.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.LPCWSTR]
    api.OpenMutexW.restype=wintypes.HANDLE
    api.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=api.OpenMutexW(0x00100000,False,r'Local\XinRosaMacroRunning')
    if handle:
        api.CloseHandle(handle)
        return True
    return ctypes.get_last_error()!=2

