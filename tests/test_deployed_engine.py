"""A live deployment can change files while editor sessions or workers remain open."""
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
from pathlib import Path
import sys
import tempfile
import unittest


class DeployedEngineTests(unittest.TestCase):
    def test_same_size_update_concurrency_and_spawn(self):
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root / "Esperanto-Kanji-Ruby-JA"))
        try:
            import esp_deployed_engine as loader
            with tempfile.TemporaryDirectory() as temp:
                source = Path(temp) / "esp_text_replacement_module.py"
                source.write_text("def process_segment(s): return '1' + s\n", encoding="utf-8")
                first = loader.current_engine(temp)
                source.write_text("def process_segment(s): return '2' + s\n", encoding="utf-8")
                with ThreadPoolExecutor(max_workers=8) as pool:
                    latest = list(pool.map(loader.current_engine, [temp] * 30))
                self.assertTrue(all(module is latest[0] for module in latest))
                self.assertIsNot(first, latest[0])
                with multiprocessing.get_context("spawn").Pool(2) as workers:
                    self.assertEqual(workers.map(first.process_segment, ["a", "b"]), ["1a", "1b"])
                    self.assertEqual(workers.map(latest[0].process_segment, ["a", "b"]), ["2a", "2b"])
            for lg in ("JA",):
                app = root / f"Esperanto-Kanji-Ruby-{lg}"
                engine = loader.current_engine(app)
                args = ("@riboz@o\n@centiar@o", 2, [], [], [], [], [],
                        "替换后文字列のみ(仅)保留(简单替换)")
                self.assertEqual(engine.parallel_process(*args, reviewed_local_decompositions=True,
                                                         assignment_edition="current").strip(),
                                 "核ᴿ糖ᴼo\n厘亩o")
                self.assertIs(engine, loader.current_engine(app))
        finally:
            sys.path.pop(0)


if __name__ == "__main__":
    unittest.main()
