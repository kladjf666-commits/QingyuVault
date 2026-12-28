"""Process-only, non-persistent protection for reopening a new KDBX salt."""
import ctypes
import threading


class SessionPassword:
    def __init__(self, password):
        self._lock = threading.Lock()
        raw = password.encode("utf-8")
        self._size = len(raw)
        self._buf = ctypes.create_string_buffer(raw, ((len(raw)+15)//16)*16)
        # CRYPTPROTECTMEMORY_SAME_PROCESS. Never serialize this buffer.
        if not ctypes.windll.crypt32.CryptProtectMemory(self._buf, len(self._buf), 0):
            self.clear()

    def get(self):
        with self._lock:
            if not self._size:
                return None
            buf = ctypes.create_string_buffer(self._buf.raw, len(self._buf))
            try:
                if ctypes.windll.crypt32.CryptUnprotectMemory(buf, len(buf), 0):
                    return buf[:self._size].decode("utf-8")
            finally:
                ctypes.memset(buf, 0, len(buf))
        return None

    def clear(self):
        with self._lock:
            ctypes.memset(self._buf, 0, len(self._buf))
            self._size = 0
