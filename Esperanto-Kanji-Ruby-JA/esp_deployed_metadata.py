"""Bind a Streamlit rerun to the edition logic present in its checkout."""
from pathlib import Path
from threading import Lock
from types import ModuleType


_path = Path(__file__).with_name("esp_assignment_edition.py")
_lock = Lock()
_source = None
_edition = None


def current_editions():
    global _source, _edition
    with _lock:
        source = _path.read_bytes()
        if source != _source:
            module = ModuleType("esp_assignment_edition")
            module.__file__ = str(_path)
            exec(compile(source, str(_path), "exec"), module.__dict__)
            _source, _edition = source, module
        return _edition
