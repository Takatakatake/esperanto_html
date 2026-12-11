"""The manual preview must follow an updated checkout in a long-lived server."""
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch


def exercise_manual_preview():
    from streamlit.testing.v1 import AppTest

    app = Path(__file__).resolve().parents[1] / "Esperanto-Kanji-Ruby-JA"
    sys.path.insert(0, str(app))
    import esp_text_replacement_module as prior_import

    at = AppTest.from_file(str(app / "main.py"), default_timeout=80).run()
    page = next((app / "pages").glob("1_*.py"))
    with patch.object(prior_import, "orchestrate_comprehensive_esperanto_text_replacement",
                      side_effect=AssertionError("manual preview used the previous import")):
        at.switch_page("pages/" + page.name).run()
        for edition, expected in (("current", "厘亩o"), ("legacy", "厘群o")):
            at.selectbox(key="_assignment_edition_widget").select(edition).run()
            at.text_input(key="word_probe").set_value("@centiar@o")
            at.button[0].click().run()
            assert not at.exception and not at.error
            frames = [frame.proto.srcdoc for frame in at.get("iframe") if "<ruby>" in frame.proto.srcdoc]
            assert len(frames) == 2
            _, separator, body = frames[1].partition("<body")
            assert separator
            body = body.split(">", 1)[1]
            base = re.sub(r"<rt[^>]*>.*?</rt>", "", body, flags=re.S)
            assert re.sub(r"<[^>]*>", "", base).strip() == expected


class ManualPreviewEngineTests(unittest.TestCase):
    def test_current_and_fixed_previews_with_an_older_import(self):
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--manual-probe"], check=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--manual-probe"]:
        exercise_manual_preview()
    else:
        unittest.main()
