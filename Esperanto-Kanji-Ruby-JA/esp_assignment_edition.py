"""Two assignment editions; shared engine, versioned displays and learning annotations."""
from pathlib import Path
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
import subprocess
from urllib.parse import quote

import streamlit as st

EDITIONS = ("current", "legacy")
LABELS = {
    "JA": {"current": "新版（更新中）", "legacy": "旧版（固定）"},
    "ZH": {"current": "新版（更新中）", "legacy": "旧版（固定）"},
    "KO": {"current": "신판（갱신 중）", "legacy": "구판（고정）"},
}
GLOBAL = "全域替换用のリスト(列表)型配列(replacements_final_list)"
LOCAL = "局部文字替换用のリスト(列表)型配列(replacements_list_for_localized_string)"
TWO = "二文字词根替换用のリスト(列表)型配列(replacements_list_for_2char)"
KANJI_CSV = "世界语词根-汉字对应列表_参照2新割当_7791.csv"
RUBY_CSV = {"JA": "エスペラント語根-日本語訳ルビ対応リスト.csv", "ZH": "世界语词根-中文注释对应列表.csv", "KO": "에스페란토 어근-한국어 번역 루비 대응 목록.csv"}

# Only these lowercase surfaces were reviewed against the existing kanji-ruby
# correction. Pure text has no ruby spelling from which the generic stranded-
# letter detector can recover them. Do not broaden this to all auto-corrections
# (for example, sene must retain its existing pure-mode behavior).
REVIEWED_PURE_DECOMPOSITIONS = (
    "ksen/as", "ksen/o", "ksen/oj", "ksen/ojn",
    "ksen/os", "ksen/u", "ksen/ul/o", "ksen/us",
)

# Legacy-only synthetic audit surfaces. Match the existing kanji-ruby
# correction; kordonita stays wholly Latin rather than adopting a new split.
LEGACY_REVIEWED_PURE_DECOMPOSITIONS = ("greg/ant/a", "preg/ant/a", "kordonita")


def _is_bundled_pure_path(path):
    root = Path(__file__).resolve().parent.parent
    return Path(path).resolve() in (
        root / "Esperanto-Kanji-Ruby-JA" / "app_data" / "置換リスト_漢字_純粋置換.json",
        root / "assignment_editions" / "legacy" / "JA" / "pure.json.gz",
    )


def _is_bundled_legacy_pure_path(path):
    root = Path(__file__).resolve().parent.parent
    return Path(path).resolve() == root / "assignment_editions" / "legacy" / "JA" / "pure.json.gz"


def supports_reviewed_local_decompositions(path):
    """Opt in only the actual bundled conversion tables, never an uploaded copy."""
    root = Path(__file__).resolve().parent.parent
    bundled = {
        root / f"Esperanto-Kanji-Ruby-{lang}" / "app_data" / name
        for lang in LABELS
        for name in ("置換リスト_漢字.json", "置換リスト_ルビ.json")
    }
    bundled.update(root / "assignment_editions" / "legacy" / lang / "kanji.json.gz" for lang in LABELS)
    bundled.update(root / "assignment_editions" / "legacy" / lang / "ruby.json.gz" for lang in LABELS)
    bundled.update((root / "Esperanto-Kanji-Ruby-JA" / "app_data" / "置換リスト_漢字_純粋置換.json",
                    root / "assignment_editions" / "legacy" / "JA" / "pure.json.gz"))
    return Path(path).resolve() in bundled


def _with_reviewed_pure_corrections(global_rules, local_rules):
    """Add boundary-only rules, using this edition's existing @ root glyphs.

    The frozen JSON, root assignments and @ rules remain untouched. No bare
    rule is added or shadowed, so an unreviewed compound cannot be caught by a
    substring replacement. Longer existing entries keep their precedence;
    later user/session overlays can still shadow these exact-word rules.
    """
    roots = {}
    for old, new, _ in local_rules:
        if old in ("ksen", "ul"):
            if old in roots and roots[old] != new:
                raise ValueError("Conflicting reviewed pure root: " + old)
            roots[old] = new
    if set(roots) != {"ksen", "ul"}:
        raise ValueError("Reviewed pure correction requires ksen and ul roots")

    corrections = []
    used = {rule[2].strip() for rule in global_rules}
    for index, decomp in enumerate(REVIEWED_PURE_DECOMPOSITIONS):
        word = decomp.replace("/", "")
        rendered = "".join(roots.get(part, part) for part in decomp.split("/"))
        token = f"${9120000 + index}$"
        if token in used:
            raise ValueError("Reviewed pure placeholder is already in use: " + token)
        corrections.append((word, [" " + word + " ", " " + rendered + " ", " " + token + " "]))

    return _insert_reviewed_pure_corrections(global_rules, corrections)


def _with_legacy_reviewed_pure_corrections(global_rules, local_rules):
    """Repair only three reviewed legacy whole words, never reverse keys or @.

    Read the glyphs and identifiers from the selected edition. This prevents
    internal reganta/ordonit rules from leaving a stranded prefix in plain
    output, where the existing ruby-based auto-correction cannot detect it.
    """
    roots = {}
    for old, new, _ in local_rules:
        if old in ("greg", "preg", "ant"):
            if old in roots and roots[old] != new:
                raise ValueError("Conflicting reviewed legacy pure root: " + old)
            roots[old] = new
    if set(roots) != {"greg", "preg", "ant"}:
        raise ValueError("Reviewed legacy pure correction requires greg, preg and ant roots")

    corrections = []
    used = {rule[2].strip() for rules in (global_rules, local_rules) for rule in rules}
    for index, decomp in enumerate(LEGACY_REVIEWED_PURE_DECOMPOSITIONS):
        word = decomp.replace("/", "")
        rendered = "".join(roots.get(part, part) for part in decomp.split("/"))
        token = f"${9130000 + index}$"
        if token in used:
            raise ValueError("Reviewed legacy pure placeholder is already in use: " + token)
        corrections.append((word, [" " + word + " ", " " + rendered + " ", " " + token + " "]))
    return _insert_reviewed_pure_corrections(global_rules, corrections)


# Exact reviewed adjective forms only: the earlier varmaj substring rule must
# not consume the prefix of svarmaj/svarmajn in ordinary pure replacement.
# Keep all other inflections, compounds, @ rules and custom JSON unchanged.
SVARMAJ_REVIEWED_PURE_FORMS = (
    ("svarmaj", "svarm", "aj"), ("Svarmaj", "Svarm", "aj"),
    ("SVARMAJ", "SVARM", "AJ"), ("svarmajn", "svarm", "ajn"),
    ("Svarmajn", "Svarm", "ajn"), ("SVARMAJN", "SVARM", "AJN"),
)


def _with_svarmaj_reviewed_pure_corrections(global_rules, local_rules):
    """Render six reviewed whole-word pure forms using existing svarm atoms.

    Glyphs and identifiers come from the selected edition's local atoms.
    These boundary-only additions do not rewrite or remove existing entries;
    longer entries retain precedence and later user overlays can override.
    """
    needed = {root for _, root, _ in SVARMAJ_REVIEWED_PURE_FORMS}
    roots = {}
    for old, new, _ in local_rules:
        if old in needed:
            if not isinstance(new, str) or not new or (old in roots and roots[old] != new):
                raise ValueError("Conflicting or empty reviewed svarmaj root: " + old)
            roots[old] = new
    if set(roots) != needed:
        raise ValueError("Missing reviewed svarmaj roots: " + repr(sorted(needed - roots.keys())))
    used = {rule[2].strip() for rules in (global_rules, local_rules) for rule in rules}
    corrections = []
    for index, (word, root, ending) in enumerate(SVARMAJ_REVIEWED_PURE_FORMS):
        token = f"${9140000 + index}$"
        if token in used:
            raise ValueError("Reviewed svarmaj placeholder is already in use: " + token)
        rendered = roots[root] + ending
        corrections.append((word, [" " + word + " ", " " + rendered + " ", " " + token + " "]))
    return _insert_reviewed_pure_corrections(global_rules, corrections)


def _insert_reviewed_pure_corrections(global_rules, corrections):

    # Compute positions against the original ordering, then insert together.
    # This mirrors the longer-entry precedence used by manual corrections,
    # without their broad shadowing of any existing bare-word entry.
    positions = [0] * len(corrections)
    for index, rule in enumerate(global_rules):
        candidate = rule[0].strip()
        for correction_index, (word, _) in enumerate(corrections):
            if len(candidate) > len(word) and word in candidate:
                positions[correction_index] = index + 1
    additions = {}
    for position, (_, rule) in zip(positions, corrections):
        additions.setdefault(position, []).append(rule)
    output = []
    for index, rule in enumerate(global_rules):
        output.extend(additions.get(index, ()))
        output.append(rule)
    output.extend(additions.get(len(global_rules), ()))
    return output


def checked_edition(edition):
    if edition not in EDITIONS:
        raise ValueError("Unknown assignment edition: " + repr(edition))
    return edition


def language(data_dir):
    name = Path(data_dir).resolve().parent.name
    for lang in LABELS:
        if name.endswith("-" + lang):
            return lang
    raise ValueError("Unknown app language: " + name)


def root_dir(data_dir):
    return Path(data_dir).resolve().parents[1]


def resolve_path(data_dir, role, edition="current"):
    checked_edition(edition)
    data = Path(data_dir).resolve()
    if edition == "legacy" and role == "ruby":
        return root_dir(data) / "assignment_editions" / "legacy" / language(data) / "ruby.json.gz"
    if edition == "legacy" and language(data) == "JA" and role in ("ruby_csv", "word_anno"):
        name = {"ruby_csv": "ruby.csv", "word_anno": "word_anno.json.gz"}[role]
        return root_dir(data) / "assignment_editions" / "legacy" / "JA" / name
    if edition == "legacy" and language(data) in ("KO", "ZH") and role in ("ruby_csv", "word_anno"):
        lang = language(data)
        name = RUBY_CSV[lang] if role == "ruby_csv" else "word_anno.json"
        return data / ("frozen_" + lang.lower()) / name
    if role == "word_anno":
        return data / "word_anno.json"
    if role == "ruby":
        return data / "置換リスト_ルビ.json"
    if role == "ruby_csv":
        return data / RUBY_CSV[language(data)]
    if edition == "legacy":
        owner = "JA" if role == "pure" else language(data)
        filename = {"kanji": "kanji.json.gz", "pure": "pure.json.gz", "kanji_csv": "kanji.csv"}[role]
        return root_dir(data) / "assignment_editions" / "legacy" / owner / filename
    if role == "pure":
        return root_dir(data) / "Esperanto-Kanji-Ruby-JA" / "app_data" / "置換リスト_漢字_純粋置換.json"
    return data / {"kanji": "置換リスト_漢字.json", "kanji_csv": KANJI_CSV}[role]


def _stamp(path):
    stat = Path(path).stat()
    return stat.st_mtime_ns, stat.st_size


@st.cache_data(max_entries=64, show_spinner=False)
def _file_hash(path, stamp):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_hash(path):
    return _file_hash(str(Path(path).resolve()), _stamp(path))


@st.cache_data(max_entries=1, show_spinner=False)
def _load_lists_cached(path, stamp):
    # Only the requested edition/mode is decoded. Do not retain a second full
    # table per edition, or independent copies for the main and manual pages.
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        payload = json.load(f)
    global_rules = payload.get(GLOBAL, [])
    local_rules = payload.get(LOCAL, [])
    if _is_bundled_pure_path(path):
        global_rules = _with_reviewed_pure_corrections(global_rules, local_rules)
        global_rules = _with_svarmaj_reviewed_pure_corrections(global_rules, local_rules)
    if _is_bundled_legacy_pure_path(path):
        global_rules = _with_legacy_reviewed_pure_corrections(global_rules, local_rules)
    return global_rules, local_rules, payload.get(TWO, [])


def load_lists_path(path):
    path = str(Path(path).resolve())
    return _load_lists_cached(path, _stamp(path))


def load_lists(data_dir, mode, edition="current"):
    return load_lists_path(resolve_path(data_dir, mode, edition))


def edition_signature(data_dir, edition="current"):
    """Content-derived, so every later data-only revision changes the signature."""
    checked_edition(edition)
    roles = ("kanji", "pure", "kanji_csv", "ruby", "ruby_csv")
    content = {role: file_hash(resolve_path(data_dir, role, edition)) for role in roles}
    data = Path(data_dir).resolve()
    for name in ("char_widths.json", "user_corrections.json"):
        content[name] = file_hash(data / name)
    for name in ("esp_text_replacement_module.py", "esp_deployed_engine.py", "esp_deployed_metadata.py", "esp_overlay_module.py", "esp_replacement_json_make_module.py", "esp_assignment_edition.py"):
        content[name] = file_hash(data.parent / name)
    content["explicit_occurrence_senses.json"] = file_hash(data / "explicit_occurrence_senses.json")
    content["esp_occurrence_senses.py"] = file_hash(data.parent / "esp_occurrence_senses.py")
    serialized = json.dumps({"edition_id": edition, "files": content}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def result_metadata(data_dir, edition, custom_json_sha=None, render_options=None):
    lang = language(data_dir)
    assignment = edition_signature(data_dir, "current" if custom_json_sha else edition)
    session = [{k: c.get(k) for k in ("word", "decomp", "_disabled")}
               for c in st.session_state.get("user_corrections_session", [])]
    corrections = hashlib.sha256(json.dumps(session, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    signature = hashlib.sha256(json.dumps([assignment, corrections, custom_json_sha, render_options], sort_keys=True).encode("utf-8")).hexdigest()
    custom_label = {"JA": "自作JSON（割り当て版の選択対象外）", "ZH": "自定义JSON（不使用所选分配版本）", "KO": "사용자 JSON（선택한 배정 판 적용 안 함）"}[lang]
    return {"schema_version": 1, "edition_id": None if custom_json_sha else checked_edition(edition),
            "requested_edition": edition, "source_id": "custom_json" if custom_json_sha else edition,
            "edition_label": custom_label if custom_json_sha else LABELS[lang][edition],
            "signature": signature, "assignment_signature": assignment,
            "corrections_sha256": corrections, "custom_json_sha256": custom_json_sha,
            "render_options": render_options, "automatic_correction": "shared_current_annotations" if custom_json_sha else "selected_edition",
            "created_utc": datetime.now(timezone.utc).isoformat()}


def result_matches(metadata, data_dir, edition, custom_json_sha=None, render_options=None):
    expected = result_metadata(data_dir, edition, custom_json_sha, render_options)
    return bool(metadata and metadata.get("source_id") == expected["source_id"] and
                metadata.get("signature") == expected["signature"])


def download_filename(base, metadata, extension):
    return f"{base}_{metadata['source_id']}_{metadata['signature'][:12]}.{extension}"


def _remember_selection():
    st.session_state["assignment_edition"] = st.session_state["_assignment_edition_widget"]


def select_edition(data_dir):
    lang = language(data_dir)
    value = st.session_state.get("assignment_edition", "current")
    checked_edition(value)
    # A permanent non-widget key survives Streamlit page/widget cleanup.
    st.session_state["_assignment_edition_widget"] = value
    title = {"JA": "漢字割り当ての版", "ZH": "汉字分配版本", "KO": "한자 배정 판"}[lang]
    selected = st.selectbox(title, EDITIONS, format_func=LABELS[lang].__getitem__,
                            key="_assignment_edition_widget", on_change=_remember_selection)
    st.session_state["assignment_edition"] = selected
    captions = {
        "JA": "旧版は今回の見直し前の割り当てで固定、新版は更新を続けます。tango などの注釈も選んだ版に対応します。",
        "ZH": "旧版固定为本轮修订前的分配，新版继续更新。tango 等词的注释也会随所选版本切换。",
        "KO": "구판은 이번 검토 전의 배정으로 고정되며 신판은 계속 갱신됩니다. tango 등의 주석도 선택한 판에 따라 달라집니다.",
    }
    st.caption(captions[lang])
    return selected


def stale_result_notice(data_dir, metadata):
    lang = language(data_dir)
    label = (metadata or {}).get("edition_label", "?")
    messages = {
        "JA": f"前の結果は「{label}」で作成されています。版・モード・データ・補正のいずれかが変わったため、もう一度「変換する」を押してください。",
        "ZH": f"上次结果使用“{label}”。版本、模式、数据或校正已更改，请重新转换。",
        "KO": f"이전 결과는 ‘{label}’로 작성되었습니다. 판·모드·데이터·보정이 변경되었으므로 다시 변환해 주세요。",
    }
    st.info(messages[lang])


def html_download_metadata(metadata):
    return ("<!-- assignment-edition:" + metadata["source_id"] +
            " signature:" + metadata["signature"] +
            " created-utc:" + metadata["created_utc"] + " -->\n")


def html_download_document(metadata, current_html, generated_html, ruby_mode=None):
    """Add direction only to an unchanged bundled standard export's saved copy.

    The editor and source HTML remain untouched. An uploaded JSON's format
    selector cannot prove which side of its arbitrary ruby contains Esperanto.
    Keep the original leading comment compatible with older recovery parsers.
    """
    formats = {
        "kanji": "HTML格式_Ruby文字_大小调整_汉字替换",
        "annotation": "HTML格式_Ruby文字_大小调整",
    }
    options = metadata.get("render_options") or {}
    body = current_html
    if (metadata.get("source_id") in EDITIONS
            and not metadata.get("custom_json_sha256")
            and ruby_mode in formats and options.get("format") == formats[ruby_mode]
            and current_html == generated_html
            and current_html.startswith("<!DOCTYPE html>")
            and current_html.count("<head>") == current_html.count("</head>") == 1):
        body = current_html.replace(
            "</head>",
            f'<meta name="esperanto-ruby-mode" content="{ruby_mode}">\n</head>',
            1,
        )
    return html_download_metadata(metadata) + body


@st.cache_data(max_entries=32, show_spinner=False)
def _pinned_asset_url(root, relative, digest, commit):
    """Only publish links to exact committed bytes in this public repository."""
    repository = "Takatakatake/esperanto_html"
    try:
        origin = subprocess.check_output(["git", "remote", "get-url", "origin"], cwd=root,
                                         text=True, stderr=subprocess.DEVNULL, timeout=5).strip()
        if repository.lower() not in origin.lower():
            return None
        top = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=root,
                                          text=True, stderr=subprocess.DEVNULL, timeout=5).strip())
        path = Path(root) / relative
        git_path = path.resolve().relative_to(top.resolve()).as_posix()
        expected = subprocess.check_output(["git", "rev-parse", commit + ":" + git_path], cwd=root,
                                          text=True, stderr=subprocess.DEVNULL, timeout=5).strip()
        actual = subprocess.check_output(["git", "hash-object", "--no-filters", str(path)], cwd=root,
                                        text=True, stderr=subprocess.DEVNULL, timeout=10).strip()
        if actual != expected:
            return None
        return "https://raw.githubusercontent.com/" + repository + "/" + commit + "/" + quote(relative)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def pinned_asset_url(data_dir, path):
    root = root_dir(data_dir)
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root,
                                         text=True, stderr=subprocess.DEVNULL, timeout=5).strip()
        if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
            return None
        relative = Path(path).resolve().relative_to(root).as_posix()
        return _pinned_asset_url(str(root), relative, file_hash(path), commit)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
