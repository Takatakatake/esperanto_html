"""Use one complete conversion engine for a run, including spawned workers."""
from functools import lru_cache, partial
from pathlib import Path
from threading import Lock
from types import ModuleType


_lock = Lock()


@lru_cache(maxsize=3)
def _compile_engine(filename, source):
    # A live Cloud process may still hold the previous import after the
    # checkout changes. Keep its namespace intact for conversions in flight.
    module = ModuleType("esp_text_replacement_module")
    module.__file__ = filename
    exec(compile(source, filename, "exec"), module.__dict__)
    segment = module.process_segment
    # Spawn needs an importable function. Pass exactly the parent's source
    # even if the working checkout changes while a pool is starting.
    module.process_segment = partial(_run_segment, filename, source)
    return module, segment


def _engine_for_source(filename, source):
    with _lock:
        return _compile_engine(filename, source)


def _run_segment(filename, source, *args):
    _, segment = _engine_for_source(filename, source)
    return segment(*args)


def current_engine(app_dir):
    path = Path(app_dir, "esp_text_replacement_module.py").resolve()
    module, _ = _engine_for_source(str(path), path.read_bytes())
    return module
