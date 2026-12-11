"""An exact independent root marker does not change ordinary or custom analyses."""
import importlib.util
import json
import logging
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PURE = "替换后文字列のみ(仅)保留(简单替换)"
KANJI = "HTML格式_Ruby文字_大小调整_汉字替换"
RUBY = "HTML格式_Ruby文字_大小调整"
EXPECTED = {
    "aerosol": "气胶ˢ", "centiar": "厘亩", "glosofaring": "舌ᴳ咽",
    "imperialism": "帝主义", "imperialist": "帝家", "litograf": "石ᴸᵀ记ᴳ",
    "piroz": "火ᴾ症ᴼ", "riboz": "核ᴿ糖ᴼ",
}


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ExplicitIndependentRootsTests(unittest.TestCase):
    def test_scope_and_custom_dictionary_with_bundled_basename(self):
        logging.disable(logging.WARNING)
        for lang in ("JA",):
            app = ROOT / f"Esperanto-Kanji-Ruby-{lang}"
            sys.path.insert(0, str(app))
            try:
                rt = load(app / "esp_text_replacement_module.py", "explicit_" + lang)
                ed = load(app / "esp_assignment_edition.py", "edition_" + lang)
                with tempfile.TemporaryDirectory() as temp:
                    path = Path(temp) / "置換リスト_漢字.json"
                    rules = {ed.GLOBAL: [], ed.LOCAL: [], ed.TWO: []}
                    for i, word in enumerate(EXPECTED):
                        rules[ed.GLOBAL].append([word, f"N{i}", f"${i+10000}$"])
                        rules[ed.LOCAL].append([word, f"L{i}", f"@{i+20000}@"])
                    path.write_text(json.dumps(rules, ensure_ascii=False), encoding="utf-8")
                    global_rules, local, two = ed.load_lists_path(path)
                    self.assertFalse(ed.supports_reviewed_local_decompositions(path))
                    def convert(text, fmt, enabled, edition):
                        output = rt.orchestrate_comprehensive_esperanto_text_replacement(
                            text, [], local, [], global_rules, two, fmt,
                            reviewed_local_decompositions=enabled, assignment_edition=edition)
                        return output.replace("&nbsp;", " ").strip()
                    source = " ◆ ".join(f"{word} @{word}@o" for word in EXPECTED)
                    custom = " ◆ ".join(f"N{i} L{i}o" for i in range(len(EXPECTED)))
                    self.assertEqual(convert(source, PURE, ed.supports_reviewed_local_decompositions(path), "current"), custom)
                    self.assertEqual(convert(source, PURE, True, "legacy"), custom)
                    self.assertEqual(convert(source, RUBY, True, "current"), custom)
                    self.assertEqual(convert(source, PURE, True, "current"), " ◆ ".join(
                        f"N{i} {label}o" for i, label in enumerate(EXPECTED.values())))
                    kanji = convert(source, KANJI, True, "current")
                    for word, value in EXPECTED.items():
                        self.assertIn(f"<ruby>{value}<rt", kanji)
                    guarded = "@ribozaj@ @rib@@oz@ %x @riboz@ y% mail@example.org"
                    self.assertEqual(convert(guarded, PURE, True, "current"),
                                     convert(guarded, PURE, False, "current"))
            finally:
                sys.path.pop(0)


if __name__ == "__main__":
    unittest.main()

