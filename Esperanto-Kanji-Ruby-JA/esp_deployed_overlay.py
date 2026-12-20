"""Use the correction rules on disk for each conversion, including hot updates."""
from functools import lru_cache
from pathlib import Path
from threading import Lock
from types import ModuleType

_lock = Lock()


@lru_cache(maxsize=3)
def _compile_overlay(filename, source):
    # Keep earlier sessions' globals intact if a rollout happens mid-conversion.
    module = ModuleType("esp_overlay_module")
    module.__file__ = filename
    exec(compile(source, filename, "exec"), module.__dict__)
    return module


def current_overlay(app_dir):
    path = Path(app_dir, "esp_overlay_module.py").resolve()
    with _lock:
        return _compile_overlay(str(path), path.read_bytes())
