"""
esp_text_replacement_module.py

このモジュールは「エスペラント文章の文字列(漢字)置換」を包括的に扱うツール集です。
主な機能：
1. エスペラント独自の文字形式（ĉ, ĝなど）への変換 → convert_to_circumflex
2. 特殊な半角スペースの統一（ASCIIスペースに） → unify_halfwidth_spaces
3. ✕不要に　HTMLルビ（<ruby>タグ）付与 → wrap_text_with_ruby (HTML形式のブラッシュアップにより必要なくなった。202502)
4. %や@で囲まれたテキストのスキップ・局所変換 → (create_replacements_list_for_...)
5. 大域的なプレースホルダー置換 → safe_replace
6. それらをまとめて実行する複合置換関数 → orchestrate_comprehensive_esperanto_text_replacement
7. multiprocessing を用いた行単位の並列実行 → parallel_process / process_segment
"""
# Pythonファイル単独でモジュールとして扱う想定。トップレベルに各関数を定義しておく。

import re
import json
import csv
from pathlib import Path
from typing import List, Tuple, Dict
import multiprocessing

# ================================
# 1) エスペラント文字変換用の辞書
# ================================
# 字上符付き文字の表記形式変換用の辞書型配列
x_to_circumflex = {'cx': 'ĉ', 'gx': 'ĝ', 'hx': 'ĥ', 'jx': 'ĵ', 'sx': 'ŝ', 'ux': 'ŭ','Cx': 'Ĉ', 'Gx': 'Ĝ', 'Hx': 'Ĥ', 'Jx': 'Ĵ', 'Sx': 'Ŝ', 'Ux': 'Ŭ'}
circumflex_to_x = {'ĉ': 'cx', 'ĝ': 'gx', 'ĥ': 'hx', 'ĵ': 'jx', 'ŝ': 'sx', 'ŭ': 'ux','Ĉ': 'Cx', 'Ĝ': 'Gx', 'Ĥ': 'Hx', 'Ĵ': 'Jx', 'Ŝ': 'Sx', 'Ŭ': 'Ux'}
x_to_hat = {'cx': 'c^', 'gx': 'g^', 'hx': 'h^', 'jx': 'j^', 'sx': 's^', 'ux': 'u^','Cx': 'C^', 'Gx': 'G^', 'Hx': 'H^', 'Jx': 'J^', 'Sx': 'S^', 'Ux': 'U^'}
hat_to_x = {'c^': 'cx', 'g^': 'gx', 'h^': 'hx', 'j^': 'jx', 's^': 'sx', 'u^': 'ux','C^': 'Cx', 'G^': 'Gx', 'H^': 'Hx', 'J^': 'Jx', 'S^': 'Sx', 'U^': 'Ux'}
hat_to_circumflex = {'c^': 'ĉ', 'g^': 'ĝ', 'h^': 'ĥ', 'j^': 'ĵ', 's^': 'ŝ', 'u^': 'ŭ','C^': 'Ĉ', 'G^': 'Ĝ', 'H^': 'Ĥ', 'J^': 'Ĵ', 'S^': 'Ŝ', 'U^': 'Ŭ'}
circumflex_to_hat = {'ĉ': 'c^', 'ĝ': 'g^', 'ĥ': 'h^', 'ĵ': 'j^', 'ŝ': 's^', 'ŭ': 'u^','Ĉ': 'C^', 'Ĝ': 'G^', 'Ĥ': 'H^', 'Ĵ': 'J^', 'Ŝ': 'S^', 'Ŭ': 'U^'}

# ================================
# 2) 基本の文字形式変換関数
# ================================

# 字上符付き文字の表記形式変換用の関数
def replace_esperanto_chars(text, char_dict: Dict[str, str]) -> str:
    for original_char, converted_char in char_dict.items():
        text = text.replace(original_char, converted_char)
    return text

def convert_to_circumflex(text: str) -> str:
    """テキストを字上符形式（ĉ, ĝ, ĥ, ĵ, ŝ, ŭなど）に統一します。"""
    text = replace_esperanto_chars(text, hat_to_circumflex)# 2. ^表記 (c^, g^...) → ĉ, ĝ... に変換
    text = replace_esperanto_chars(text, x_to_circumflex)# 3. x表記 (cx, gx...) → ĉ, ĝ... に変換
    return text

def unify_halfwidth_spaces(text: str) -> str:
    """全角スペース(U+3000)は変更せず、半角スペースと視覚的に区別がつきにくい空白文字を
        ASCII半角スペース(U+0020)に統一する。連続した空白は1文字ずつ置換する。"""
    pattern = r"[\u00A0\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200A]"# 対象とする空白文字をまとめたパターン
    return re.sub(pattern, " ", text)# マッチした部分を標準的な半角スペースに置換

# ================================
# 3) HTMLルビタグの補助関数
# ================================
# ブラウザで表示した際の文字の高さを揃えるために、HTML形式の都合上、rubyタグがかかっていないメインテキストについても、<ruby>〜</ruby>で囲む必要が生じた。
# BeautifulSoup4を使用して実装することにした。streamlit cloud でもrequirements.txtに書き込んで、インストールすれば使用できることを確認。
# HTML形式のブラッシュアップにより必要なくなった。(202502)


# ================================
# 4) 占位符(placeholder)関連
# ================================

# 置換に用いる関数。正規表現、C++など様々な形式の置換を試したが、pythonでplaceholder(占位符)を用いる形式の置換が、最も処理が高速であった。(しかも大変シンプルでわかりやすい。)
def safe_replace(text: str, replacements: List[Tuple[str, str, str]]) -> str:# Tupleは狭義のList
    """(old, new, placeholder) のタプルを含むリストを受け取り、
        text中の old → placeholder → new の段階置換を行う。 """
    valid_replacements = {}
    # 置換対象(old)をplaceholderに一時的に置換
    for old, new, placeholder in replacements:
        if old in text:
            text = text.replace(old, placeholder)
            valid_replacements[placeholder] = new# 後で置換後の文字列(new)に置換し直す必要があるplaceholderを辞書(valid_replacements)に記録しておく。
    # placeholderを置換後の文字列(new)に置換)
    for placeholder, new in valid_replacements.items():
        text = text.replace(placeholder, new)
    return text
def import_placeholders(filename: str) -> List[str]:# placeholder(占位符)をインポートするためだけの関数
    with open(filename, 'r') as file:
        placeholders = [line.strip() for line in file if line.strip()]
    return placeholders

# '%'で囲まれた50文字以内の部分を同定し、文字列(漢字)置換せずにそのまま保存しておくための関数群
# 関数外（モジュールのグローバルスコープ）でコンパイル
PERCENT_PATTERN = re.compile(r'(?<![0-9])%(.{1,50}?)%')  # 50% 等、数字直後の%は開きマーカーにしない
def find_percent_enclosed_strings_for_skipping_replacement(text: str) -> List[str]:
    """'%foo%' の形を全て抽出。50文字以内。"""
    matches = []
    used_indices = set()

    # 正規表現のマッチを見つける
    for match in PERCENT_PATTERN.finditer(text):
        start, end = match.span()
        # 重複する%を避けるためにインデックスをチェック
        if start not in used_indices and end-2 not in used_indices:  # end-2 because of double %
            matches.append(match.group(1))
            # インデックスを使用済みセットに追加
            used_indices.update(range(start, end))
    return matches

def create_replacements_list_for_intact_parts(text: str, placeholders: List[str]) -> List[Tuple[str, str]]:
    # テキストから%で囲まれた部分を抽出
    matches = find_percent_enclosed_strings_for_skipping_replacement(text)
    replacements_list_for_intact_parts = []
    # プレースホルダーとマッチを対応させる
    for i, match in enumerate(matches):
        if i < len(placeholders):
            replacements_list_for_intact_parts.append([f"%{match}%", placeholders[i]])
        else:
            break  # プレースホルダーが足りなくなった場合は終了
    return replacements_list_for_intact_parts

# Paired @ markers may enclose part of a word or a whole single-line phrase.
# Mask email-address @ characters only while finding marker spans; keep the
# actual input untouched. A neighboring valid marker must still be recognized.
AT_PATTERN = re.compile(r'@([^@\r\n]+)@')
_EMAIL_PATTERN = re.compile(
    r"(?<![\w@.+-])[\w.!#$%&'*+/=?^`{|}~-]+@(?:(?:[\w-]+\.)+[\w-]+(?![\w-])|[\w-]+(?![\w@.-]))"
)


def _at_enclosed_matches(text, protected_tokens=()):
    masked = list(text)
    # A generated %123% before @o must not become a synthetic email address
    # and hide the closing marker in a selected @nefrit@o occurrence.
    email_source = text
    for token in protected_tokens:
        email_source = email_source.replace(token, '\x00' * len(token))
    for address in _EMAIL_PATTERN.finditer(email_source):
        masked[address.start() + address.group().index('@')] = '\x00'
    return list(AT_PATTERN.finditer(''.join(masked)))


def _escape_input_symbols(text):
    # Numeric references have no letters that could be mistaken for Esperanto
    # roots (unlike the 'am' in '&amp;'). Restore conventional entities last.
    return text.replace('&', '&#38;').replace('<', '&#60;').replace('>', '&#62;')


def _marker_tokens(placeholders, marker, source, used):
    from itertools import chain, count
    fallback = (f'{marker}{1000000000 + i}{marker}' for i in count())
    for token in chain(placeholders, fallback):
        if token and token not in source and token not in used:
            used.add(token)
            yield token


def _capture_marker_spans(text, matches, tokens, render, overrides=None):
    pieces, captured, end = [], [], 0
    for match in matches:
        token = next(tokens)
        payload = text[match.start(1):match.end(1)]
        pieces.extend((text[end:match.start()], token))
        rendered = overrides[match.start()] if overrides and match.start() in overrides else render(payload)
        captured.append((token, rendered))
        end = match.end()
    pieces.append(text[end:])
    return ''.join(pieces), captured


# Only these exact lowercase @ payloads were reviewed. Their renderings come
# from the selected local atoms, preserving that language's glosses and IDs.
_REVIEWED_LOCAL_DECOMPOSITIONS = {
    "greganta": ("greg", "ant", "a"),
    "preganta": ("preg", "ant", "a"),
}


# This independent root has no kanji assignment. Preserve it only for complete
# reviewed @ payloads; prefer the selected local atom when it supplies a gloss.
# Standard endings and the existing lower/title/upper spellings are explicit.
# Phrases, compounds, arbitrary prefixes and custom/default JSON are unchanged.
_REVIEWED_LOCAL_ATOMIC_FORMS = {
    form: (form[:len("stalagmit")], form[len("stalagmit"):])
    for ending in ("", "o", "oj", "on", "ojn", "a", "aj", "an", "ajn",
                   "e", "en", "i", "as", "is", "os", "us", "u")
    for word in ("stalagmit" + ending,)
    for form in (word, word.capitalize(), word.upper())
}


def _reviewed_local_atomic_renderings(payloads, local_rules, enabled=False):
    wanted = set(payloads) & _REVIEWED_LOCAL_ATOMIC_FORMS.keys() if enabled else set()
    if not wanted:
        return {}
    needed = {_REVIEWED_LOCAL_ATOMIC_FORMS[word][0] for word in wanted}
    atoms = {}
    for old, new, _ in local_rules:
        if old in needed:
            if not isinstance(new, str) or not new or (old in atoms and atoms[old] != new):
                raise ValueError("Conflicting or empty reviewed atomic root: " + old)
            atoms[old] = new
    # Existing annotated roots keep their established ending annotations too.
    return {word: atoms[root] + safe_replace(ending, local_rules) if root in atoms else word
            for word in wanted
            for root, ending in (_REVIEWED_LOCAL_ATOMIC_FORMS[word],)}


# A bare @ego@ explicitly chooses the independent self-root. Do not change
# local ego rules globally: @grandego@ needs grand + eg + o, not grand + ego.
# Reuse the selected edition's correct egoo anchor only for these exact payloads.
def _reviewed_exact_ego_renderings(payloads, local_rules, global_rules, enabled=False):
    wanted = set(payloads) & {"ego", "Ego", "EGO"} if enabled else set()
    if not wanted:
        return {}
    overrides = {}
    manual_words = set()
    for old, new, placeholder in global_rules:
        if re.fullmatch(r"\$9\d{6}\$", placeholder.strip(" ")):
            key = old.strip(" ")
            manual_words.add(key)
            if key in wanted:
                overrides.setdefault(key, new.strip(' '))
    local_atoms = {old: new for old, new, _ in local_rules if old in wanted}
    # A correction for egoo must not become a correction for @ego@. Use only
    # unshadowed built-in noun forms; never strip a suffix from custom text.
    anchors = {}
    for word in wanted - overrides.keys():
        for suffix in ("o", "on", "oj", "ojn"):
            ending = suffix.upper() if word.isupper() else suffix
            if word + ending not in manual_words:
                anchors[word + ending] = (word, ending)
    result = dict(overrides)
    for old, new, _ in global_rules:
        if old not in anchors:
            continue
        word, ending = anchors[old]
        if not new.endswith(ending) or len(new) <= len(ending):
            raise ValueError("Missing reviewed ego noun ending: " + old)
        atom = new[:-len(ending)]
        # Correct annotation-local atoms keep their original formatting/gloss.
        local = local_atoms.get(word, "")
        parsed = re.fullmatch(r"<ruby>(.*?)<rt[^>]*>(.*?)</rt></ruby>", local, re.S)
        if parsed and word in (parsed[1], parsed[2]):
            atom = local
        if word in result and result[word] != atom:
            raise ValueError("Conflicting reviewed ego anchor: " + word)
        result[word] = atom
    # If every anchor was manually replaced, retain the existing local path.
    # Do not guess a root from user-authored text or make conversion fail.
    return result


def _reviewed_local_renderings(payloads, local_rules, enabled=False):
    atomic = _reviewed_local_atomic_renderings(payloads, local_rules, enabled)
    wanted = set(payloads) & _REVIEWED_LOCAL_DECOMPOSITIONS.keys() if enabled else set()
    if not wanted:
        return atomic
    needed = {root for word in wanted for root in _REVIEWED_LOCAL_DECOMPOSITIONS[word][:-1]}
    roots = {}
    for old, new, _ in local_rules:
        if old in needed:
            if not isinstance(new, str) or not new or (old in roots and roots[old] != new):
                raise ValueError("Conflicting or empty reviewed local root: " + old)
            roots[old] = new
    if set(roots) != needed:
        raise ValueError("Missing reviewed local roots: " + repr(sorted(needed - roots.keys())))
    return {**atomic, **{word: "".join(roots[root] for root in _REVIEWED_LOCAL_DECOMPOSITIONS[word][:-1])
                  + _REVIEWED_LOCAL_DECOMPOSITIONS[word][-1] for word in wanted}}


# These repairs are restricted to reviewed whole words and their ordinary
# endings. They do not change root tables, custom JSON, arbitrary compounds,
# or the conjunction 'ĉar'. All kanji/identifiers come from the selected data.
_REVIEWED_WORD_STEMS = {
    'anestez': ('anestez',),
    'ĉar': ('ĉaro',),
    'ĉaret': ('ĉareto',),
    'observad': ('observad',),
    'alventag': ('alven', 'tag'),
    'programaranĝ': ('program', 'aranĝ'),
    'otit': ('otit',),
}
_REVIEWED_WORD_FORMS = {
    form: (stem, ending, case)
    for stem in _REVIEWED_WORD_STEMS
    for ending in (('', 'o', 'oj', 'on', 'ojn', 'a', 'aj', 'an', 'ajn',
                    'e', 'en', 'i', 'as', 'is', 'os', 'us', 'u')
                   if stem == 'anestez' else ('o', 'oj', 'on', 'ojn'))
    for case, form in enumerate((stem + ending, (stem + ending).capitalize(),
                                 (stem + ending).upper()))
}
_REVIEWED_NORMAL_FORMS = frozenset(
    word for word, (stem, _, _) in _REVIEWED_WORD_FORMS.items()
    if stem in {'observad', 'alventag', 'programaranĝ'}
)
_REVIEWED_NORMAL_PATTERN = re.compile(
    r'(?<!\w)(' + '|'.join(sorted(map(re.escape, _REVIEWED_NORMAL_FORMS),
                                   key=len, reverse=True)) + r')(?!\w)'
)
# A standalone plural adjective, while @pecaj@ and pecajo select the plant.
# Exclude adjacency to a protected marker, a word or an elision apostrophe.
_PEC_ADJECTIVES = {'pecaj': ('pec', 'aj', 0), 'Pecaj': ('pec', 'aj', 1),
                   'PECAJ': ('pec', 'aj', 2)}
_PEC_WORD = re.compile(r"(?<![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])(pecaj|Pecaj|PECAJ)(?![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])")
# A standalone somateriojn can lose its first two letters to the longer
# materiojn rule. Reuse the ordinary somateri atom, including its gloss.
_SOMATERI_FORMS = {'somateriojn': ('somateri', 'ojn', 0),
                   'Somateriojn': ('somateri', 'ojn', 1),
                   'SOMATERIOJN': ('somateri', 'OJN', 2)}
_SOMATERI_WORD = re.compile(r"(?<![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])(somateriojn|Somateriojn|SOMATERIOJN)(?![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])")
# The longer tifonojn rule must not split standalone antifonojn.
# Use the ordinary anti/fon atom with its own gloss and a literal ending.
_ANTIFON_FORMS = {'antifonojn': ('antifon', 'ojn', 0),
                   'Antifonojn': ('antifon', 'ojn', 1),
                   'ANTIFONOJN': ('antifon', 'OJN', 2)}
_ANTIFON_WORD = re.compile(r"(?<![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])(antifonojn|Antifonojn|ANTIFONOJN)(?![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])")
# The longer pterigon, pterigoj and pterigojn can swallow the initial a.
# Reuse the ordinary apterig atom (a + pterig for kanji, kiwi for glosses).
# Keep the independent pterig forms and explicitly marked segments separate.
_APTERIG_FORMS = {
    form: ('apterig', ending, case)
    for ending in ('o', 'on', 'oj', 'ojn')
    for word in ('apterig' + ending,)
    for case, form in enumerate((word, word.capitalize(), word.upper()))
}
_APTERIG_WORD = re.compile(
    r"(?<![\w@%'’])(" + '|'.join(_APTERIG_FORMS) + r")(?![\w@%'’])"
)
# The ordinary venad atom represents ven + ad. Only explicit @venad@
# requests the deer. The noun anaso supplies the duck stem and gloss;
# do not capture bare anas, @an@as, or parts of longer words.
_VENADO_DUCK_FORMS = {
    form: (anchor, ending, case)
    for anchor, stem, endings in (
        ('venad', 'venad', ('o', 'on', 'oj', 'ojn')),
        ('anaso', 'anas', ('a', 'an', 'aj', 'ajn', 'e', 'en')),
        # Derive adjectives and adverbs from ikono, not the unrelated ik/on.
        ('ikono', 'ikon', ('a', 'an', 'aj', 'ajn', 'e', 'en')),
    )
    for ending in endings
    for case, form in enumerate((stem + ending, (stem + ending).capitalize(),
                                 (stem + ending).upper()))
}
_VENADO_DUCK_WORD = re.compile(
    r"(?<![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])(" + '|'.join(_VENADO_DUCK_FORMS) +
    r")(?![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])"
)
# Ordinary nouns decompose as a + sistol + i and eŭ + fon + i.
# Reuse the existing -io entries for inflections that otherwise miss a
# syllable or use the unrelated foni rule. Explicit @stem@ keeps i in the root.
_I_STEM_FORMS = {
    form: (root + 'o', ending, case)
    for root in ('asistoli', 'eŭfoni')
    for ending in ('o', 'on', 'oj', 'ojn', 'a', 'an', 'aj', 'ajn', 'e', 'en')
    for case, form in enumerate((root + ending, (root + ending).capitalize(),
                                 (root + ending).upper()))
}
_I_STEM_WORD = re.compile(
    r"(?<![\w@%'’])(" + '|'.join(_I_STEM_FORMS) + r")(?![\w@%'’])"
)
# Longer rules for sit (nuthatch), sat and saten can consume the end of
# a passive participle of las. Reuse the existing las/it and las/at entries.
_LAS_PARTICIPLES = {
    form: (stem, suffix, case)
    for stem, suffixes in (
        ('lasit', ('an', 'aj', 'ajn', 'en', 'on', 'oj', 'ojn')),
        ('lasat', ('', 'a', 'an', 'aj', 'ajn', 'e', 'en', 'o', 'on', 'oj', 'ojn')),
    )
    for suffix in suffixes
    for case, form in enumerate((stem + suffix, (stem + suffix).capitalize(),
                                 (stem + suffix).upper()))
}
_LAS_PARTICIPLE_WORD = re.compile(
    r"(?<![\w@%'’-])(" + '|'.join(
        word for word, (stem, suffix, _) in _LAS_PARTICIPLES.items()
        if suffix in ('aj', 'ajn', 'oj', 'ojn', 'on') or
        (stem == 'lasat' and suffix in ('an', 'en'))
    ) + r")(?![\w@%'’-])"
)
_LAS_MARKED = {word: entry for word, entry in _LAS_PARTICIPLES.items()
               if word.lower() not in ('lasitoj', 'lasitojn')}
_NORMAL_WORD_FORMS = {**_REVIEWED_WORD_FORMS, **_PEC_ADJECTIVES, **_SOMATERI_FORMS, **_ANTIFON_FORMS,
                      **_APTERIG_FORMS, **_VENADO_DUCK_FORMS, **_I_STEM_FORMS, **_LAS_PARTICIPLES}

# In safrankolor, afrank and or can otherwise win before safran and kolor.
# Longer ordinary endings already resolve correctly and keep their normal
# glosses. A complete explicit span uses the two local readings in all modes.
_SAFRANKOLOR_FORMS = {
    form: (form[:6], form[6:11], form[11:])
    for ending in ('', 'a', 'an', 'aj', 'ajn', 'e', 'en', 'o', 'on', 'oj', 'ojn')
    for word in ('safrankolor' + ending,)
    for form in (word, word.capitalize(), word.upper())
}
_SAFRANKOLOR_WORD = re.compile(
    r"(?<![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])"
    r"(safrankolor[aeo]?|Safrankolor[aeo]?|SAFRANKOLOR[AEO]?)"
    r"(?![A-Za-z0-9À-ÖØ-öø-ɏ_@%'’])"
)


# Only these two ordinary compounds can use the bare ik/on rule by
# mistake. Leave explicit word boundaries and annotation mode untouched.
_ICON_COMPOUNDS = {
    word: (word[:4], word[4:len(stem)], word[len(stem):])
    for stem in ('ikonart', 'ikonaĵ')
    for ending in ('', 'o', 'on', 'oj', 'ojn', 'a', 'an', 'aj', 'ajn', 'e', 'en')
    for word in (stem + ending, (stem + ending).capitalize(), (stem + ending).upper())
}
# The general x-system accepts Jx, but not JX. Limit this additional
# spelling to the reviewed compound and its valid boundary variants.
_ICON_CAPITAL_X = re.compile(
    r"(?<![\w@%'’])(?:IKONAJX|@IKON@AJX|@IKON@@AJX@|@IKONAJX@|IKON@AJX@)"
    r"(?:[AO]J?N?|EN?)?(?![\w@%'’])"
)
# Accept upper-case X in the reviewed names, including @root@o.
# Do not normalize explicit subparts, quoted text or unrelated names.
_POUCH_CAPITAL_X = re.compile(
    r"(?<![\w@%'’])(?:@(HXIRONEKT|IKNEUXMON|KAUXPOKS|BRAHXIN|EUXFONI|NAUXTIK|MISHXANT|NEUXTRON)@|(?:HXIRONEKT|IKNEUXMON|KAUXPOKS|BRAHXIN|EUXFONI|NAUXTIK|MISHXANT|NEUXTRON))"
    r"(?:[AO]J?N?|EN?)?(?![\w@%'’])"
)
# In @anthelion@ the final on is grammatical, not the fraction suffix.
# Also leave @ant@@heli@ and @ik@on untouched.
_GASTRONOM_WORD = re.compile(
    r"(?<![\w@%'’])((gastronomi?)(?:[ao]j?n?|en?)?)(?![\w@%'’])", re.I
)
# Keep the climate verb separate from a/klimat/iz, including the
# explicitly marked @aklimatiz@. The ordinary suffix keeps its own rules.
_AIR_CONDITIONING = re.compile(r"(?<![\w@%'’])((klimatiz|kuriterapi))(?!@)", re.I)
_CLIMATE_GLOSS = re.compile(r"(?<![\w@%'’])((a?klimatiz)(?:[aiou]s(?![\w@%'’]))?)(?!@)", re.I)
_BOTANICAL_ENDING = re.compile(r"(?<![\w@%'’])((der|kokolit)(?:[ao]j?n?|en?))(?![\w@%'’])", re.I)
_MAL_CLIMATE = re.compile(r"(?<![\w@%'’])((mala?klimatiz)(?:i|[aiou]s|u|[ao]j?n?|en?))(?![\w@%'’])", re.I)
_HOMOGRAPH_NOUNS = frozenset(
    form for root in ('trapo', 'trapano', 'baŝoo')
    for tail in ('', 'n', 'j', 'jn')
    for word in (root + tail,) for form in (word, word.capitalize(), word.upper())
)


def _climate_gloss(stem):
    # Keep the a, klimat and iz boundaries and annotate their contextual senses.
    first, second = ('気候', '順化') if len(stem) == 9 else ('空気', '調節')
    return (stem[:-8] + _medical_ruby(stem[-8:-2], first)
            + f'<ruby>{stem[-2:]}<rt class="S_S">{second}</rt></ruby>')


# The ordinary otus and noktu can be grammatical forms. Only reuse
# a dictionary noun for these exact inflections, leaving bare words intact.
_REVIEWED_NOUN_DERIVATIVES = re.compile(
    r"(?<![\w@%'’])((koturn|unison|sparti|strig|otus|noktu)(?:aj?n?|en?)|"
    r"(strig)on)(?![\w@%'’])", re.I
)

_REVIEWED_WHOLE_FORM = re.compile(
    r"(?<![\w@%'’])@(antheli|antistrof|ikonart|ikonaĵ|ikonajx|"
    r"marsupial|koal|falanger|kironekt|ĥironekt|hxironekt|kaŭpoks|kauxpoks|paleozoik|"
    r"anticiklon|antipati|cefalaspid|cefalaspidomorf|piral|rafi|topinambur|"
    r"antifon|leptinotars|dendrolag|biologi|geografi|psikologi|zoologi|ekologi|"
    r"alcelaf|boselaf|tragelaf|brakin|braĥin|brahxin|melo|dietik|metil|hipokastan|"
    r"asistoli|eŭfoni|euxfoni|indikator|naŭtik|nauxtik|"
    r"lolig|telekopi|ip|kantarid|proton|elektron|foton|taban|perdrik|frankolin|tetraon|"
    r"alektor|sekvoj|pirul|neofron|pinikol|monoplan|biplan|deltoid|"
    r"digitari|cinozur|holk|lige|alopekur|mirmekofag|haliker|haliĥer|halihxer|kiti|antibiotik|"
    r"antifraz|antigen|antikorp|antikorpuskl|antineŭtrin|antineuxtrin|antinomi|"
    r"antipartikl|antipod|antiproton|antiseps|antitez|antitoksin|"
    r"air|amofil|andropogon|antoksant|bromus|cinodont|daktilis|egilop|elitrigi|"
    r"falar|falarid|festuk|fle|hordelim|kalamagrostid|loli|miskant|misĥant|mishxant|"
    r"bonvol|kakofoni|ŝtern|sxtern|cirkaet|cirku|"
    r"aerobi|anaerobi|arkiteŭt|arkiteuxt|meteorism|kokotraŭst|kokotrauxst|gip|brunfelsi|cestr|kuret|manometr|"
    r"molini|sesleri|ze|zein|fonon|mezon|neŭtron|neuxtron|nukleon|idiotism|krek|"
    r"aci|grafi|logi|reo|tujon|aneuxploid|mezosauxr|pterosauxr|"
    r"akvedukt|aneŭploid|bikonkav|bikonveks|briozo|butilhidroksi|dietil|"
    r"ikneŭmon|ikneuxmon|granulom|angiom|"
    r"ceratoni|mangifer|kreks|porfiri|focen|ortografi|parget|"
    r"goliat|partenocis|mirmeleon|formikleon|litops|"
    r"nucifrag|perisore|pirokorak|krakt|kameciparis|gastronom|gastronomi|rinocer|rinocered|"
    r"kokolit|kokolitul|anakardi|anakardiac|baŭhini|bauxhini|der|kuriterapi|a?klimatiz|"
    r"pterokarp|dipterokarp(?:ac)?|tragant|monokl|binokl|kopaifer|karagan|himene|"
    r"sparti|cercid|delonik|eritren|kolute|sofor|(?:mal)?simpati(?:ant)?|"
    r"koturn|pronom|unison|cinamom|agrikultur(?:ist)?|anagir|sarak|robini|nikte|otus|noktu|"
    r"(?:orel|tur|tufo|neĝo|negxo)strig|strig(?:ed|oform)?|"
    r"kondor|katart(?:ed)?|birg|kamemor|raflezi|gibon|simfalang|"
    r"formiat|formiil|tonk|elektrodinamism|neologism(?:em(?:ul)?)?|"
    r"aŭstralopitek|auxstralopitek|heve|sfingo?lipid|"
    r"kopaiv(?:arb|uj)?|spam(?:ist)?|"
    r"dimetoksi|dron|ekinozo|karafic|karafit|klavikord|metan|"
    r"mezosaŭr|mezozo|neornit|nukleosom|oestrogen|ombropolarimetr|pterosaŭr|"
    r"sporozo|urgener|"
    r"karduel|serin|elani|aeroplan|hidroplan|hidroaeroplan)([ao]j?n?|en?)@(?![\w@%'’])", re.I
)
# Keep the independent reading for hipokastano. Ordinary metilo now uses
# the reviewed met/il labels in the learner dictionary.
# Explicit splits, inflected compounds and annotations follow their own rules.
_DISTINCT_NOUN_FORMS = {
    form: (form[:len(root)], form[len(root):])
    for root in ('hipokastan',)
    for ending in ('o', 'on', 'oj', 'ojn')
    for word in (root + ending,)
    for form in (word, word.capitalize(), word.upper())
}
_DISTINCT_NOUN_WORD = re.compile(
    r"(?<![\w@%'’])(" + '|'.join(_DISTINCT_NOUN_FORMS) + r")(?![\w@%'’])"
)
_ICON_PART = re.compile(
    r"(?<![\w@%'’])(?:@(ikon)@(art)|(ikon)@(art|aĵ)@)(?=(?:[ao]j?n?|en?)?(?![\w@%'’]))", re.I
)
_ICON_COMPOUND_WORD = re.compile(
    r"(?<![\w@%'’])(" + '|'.join(_ICON_COMPOUNDS) + r")(?![\w@%'’])"
)


def _current_compound_renderings(payloads, local_rules, forms=_SAFRANKOLOR_FORMS):
    selected = set(payloads) & forms.keys()
    if not selected:
        return {}
    needed = {piece for word in selected for piece in forms[word][:2]}
    atoms = {key: value for key, value, _ in local_rules if key in needed}
    return {word: atoms[first] + atoms[second] + ending
            for word in selected
            for first, second, ending in (forms[word],)
            if first in atoms and second in atoms}


_REVIEWED_CART_GLOSS = '車'


def _reviewed_word_renderings(payloads, global_rules, enabled=False, forms=_REVIEWED_WORD_FORMS):
    wanted = set(payloads) & forms.keys() if enabled else set()
    if not wanted:
        return {}

    # merge_overlay gives explicit corrections their own $9NNNNNN$ tokens.
    # Preserve a user's exact-word decision before applying the bundled repair.
    overrides = {}
    for old, new, placeholder in global_rules:
        key = old.strip(' ')
        if key in wanted and re.fullmatch(r'\$9\d{6}\$', placeholder.strip(' ')):
            overrides.setdefault(key, new.strip(' '))
    wanted -= overrides.keys()
    if not wanted:
        return overrides

    def case_root(root, case, first):
        return root.upper() if case == 2 else root.capitalize() if case == 1 and first else root

    needed = {case_root(root, case, index == 0)
              for word in wanted
              for stem, _, case in (forms[word],)
              for index, root in enumerate(_REVIEWED_WORD_STEMS.get(stem, (stem,)))}
    atoms = {}
    # First matching rule is the same priority used by normal conversion.
    for old, new, _ in global_rules:
        key = old.strip(' ')
        if key in needed and key not in atoms:
            atoms[key] = new.strip(' ')
    missing = needed - atoms.keys()
    if missing:
        raise ValueError('Missing reviewed word atoms: ' + repr(sorted(missing)))

    results = dict(overrides)
    for word in wanted:
        stem, ending, case = forms[word]
        pieces = []
        for index, root in enumerate(_REVIEWED_WORD_STEMS.get(stem, (stem,))):
            key = case_root(root, case, index == 0)
            piece = atoms[key]
            if root in {'ĉaro', 'ĉareto', 'anaso', 'ikono', 'asistolio', 'eŭfonio'}:
                noun_ending = 'O' if case == 2 else 'o'
                if not piece.endswith(noun_ending):
                    raise ValueError('Reviewed noun lacks its literal ending: ' + key)
                piece = piece[:-1]
            if root in {'ĉaro', 'ĉareto'}:
                # Annotation mode has the Esperanto root as the ruby base.
                # Kanji ruby has the kanji base and is therefore left intact.
                piece = re.sub(
                    r'(<ruby\b[^>]*>\s*ĉar\s*<rt\b[^>]*>).*?(</rt\s*>)',
                    lambda match: match[1] + _REVIEWED_CART_GLOSS + match[2],
                    piece, flags=re.I | re.S,
                )
            pieces.append(piece)
        results[word] = ''.join(pieces) + (ending.upper() if case == 2 else ending)
    return results


# Reviewed corpus payloads only: keep normal segmentation and every root/ID
# table unchanged. Reuse selected-edition local atoms, never a new assignment.
# The last item of each tuple is a literal grammatical ending, not a root.
_REVIEWED_CORPUS_LOCAL_PARTS = {
    'domon': ('dom', 'on'),
    'belajn': ('bel', 'ajn'),
    'homojn': ('hom', 'ojn'),
    'diris': ('dir', 'is'),
    'metroj': ('metr', 'oj'),
    'metron': ('metr', 'on'),
    'metrojn': ('metr', 'ojn'),
    'teamanojn': ('team', 'an', 'ojn'),
    'tradukteamanojn': ('traduk', 'team', 'an', 'ojn'),
    'aperdato': ('aper', 'dat', 'o'),
    'aristokratino': ('aristokrat', 'in', 'o'),
    'koleginoj': ('koleg', 'in', 'oj'),
    'konilon': ('kon', 'il', 'on'),
    'vortuzon': ('vort', 'uz', 'on'),
    'ekstermovadaj': ('ekster', 'mov', 'ad', 'aj'),
    'Landaron': ('Land', 'ar', 'on'),
    'landaron': ('land', 'ar', 'on'),
    'dekstremuloj': ('dekstr', 'em', 'ul', 'oj'),
    'regularojn': ('regul', 'ar', 'ojn'),
    'skanaĵoj': ('skan', 'aĵ', 'oj'),
    'malfidinda': ('mal', 'fid', 'ind', 'a'),
    'Emociego': ('Emoci', 'eg', 'o'),
    'antaŭeko': ('antaŭ', 'ek', 'o'),
    'videbleco': ('vid', 'ebl', 'ec', 'o'),
    'uzeblas': ('uz', 'ebl', 'as', ''),
    'direktivoj': ('direkt', 'iv', 'oj'),
    'sendependa': ('sen', 'de', 'pend', 'a'),
    'romanigoj': ('roman', 'ig', 'oj'),
    'filozofion': ('filozofi', 'on'),
    'aŭskultoviziton': ('aŭskult', 'o', 'vizit', 'on'),
    'civilizon': ('civiliz', 'on'),
    'korelingvajn': ('kore', 'lingv', 'ajn'),
    'kronologion': ('kronologi', 'on'),
    'IJK-on': ('IJK', '-', 'on'),
    'burokratio': ('burokrat', 'io'),
    'programeroj': ('program', 'er', 'oj'),
    'ambaŭkaze': ('ambaŭ', 'kaz', 'e'),
    'radio-programeroj': ('radi', 'o-', 'program', 'er', 'oj'),
}
# Joining vowels and punctuation are literal here, as in the source word.
_REVIEWED_CORPUS_LITERALS = frozenset({'o', '-', 'o-'})
# These complete normal rules already preserve the established decomposition.
# In particular, their repaired tense annotation must not be read as ace.
_REVIEWED_CORPUS_GLOBAL_WORDS = frozenset({
    'organiziĝi', 'akvumi', 'dankegas', 'enestas', 'ricevindas',
    'sumiĝas', 'trametas', 'datumas', 'as-tempo',
    'aso', 'asoj', 'ason', 'asojn',
})
_REVIEWED_CORPUS_FORMS = frozenset(_REVIEWED_CORPUS_LOCAL_PARTS) | _REVIEWED_CORPUS_GLOBAL_WORDS


# This exact payload has two possible readings; this is a contextual gloss,
# not a new dictionary meaning or a changed kanji assignment for roman.
_REVIEWED_ROMAN_CONTEXT_RT = '<rt class="XS_S">ローマ字・小説</rt>'


def _reviewed_corpus_renderings(payloads, local_rules, global_rules, enabled=False):
    wanted = set(payloads) & _REVIEWED_CORPUS_FORMS if enabled else set()
    if not wanted:
        return {}
    # User/session corrections have priority, including when no bundled atoms
    # are present. Never rewrite a supplied custom JSON by default.
    results = {}
    for old, new, placeholder in global_rules:
        key = old.strip(' ')
        if key in wanted and re.fullmatch(r'\$9\d{6}\$', placeholder.strip(' ')):
            # Automatic fallback variants must not undo these four reviewed endings.
            # Explicit user corrections retain their existing priority.
            if (key in {'domon', 'belajn', 'homojn', 'diris'}
                    and re.fullmatch(r'\$911\d{4}\$', placeholder.strip(' '))):
                continue
            results.setdefault(key, new.strip(' '))
    wanted -= results.keys()
    normal = wanted & _REVIEWED_CORPUS_GLOBAL_WORDS
    for old, new, _ in global_rules:
        key = old.strip(' ')
        if key in normal and key not in results:
            results[key] = new.strip(' ')
    # The ace noun has annotation-only whole-word entries and no kanji
    # assignment. Its four reviewed noun forms therefore stay Latin there.
    for word in (normal - results.keys()) & {'aso', 'asoj', 'ason', 'asojn'}:
        results[word] = word
    missing_normal = normal - results.keys()
    if missing_normal:
        raise ValueError('Missing reviewed corpus whole words: ' + repr(sorted(missing_normal)))
    local = wanted - normal
    needed = {piece for word in local for piece in _REVIEWED_CORPUS_LOCAL_PARTS[word][:-1]
              if piece not in _REVIEWED_CORPUS_LITERALS}
    atoms = {}
    for old, new, _ in local_rules:
        if old in needed:
            if not isinstance(new, str) or not new or (old in atoms and atoms[old] != new):
                raise ValueError('Conflicting or empty reviewed corpus atom: ' + old)
            atoms[old] = new
    # These reviewed pieces have annotation entries but no kanji allocation.
    # Preserve their original letters when the selected kanji table lacks them.
    for piece in needed & {'IJK', 'kore', 'as'}:
        atoms.setdefault(piece, piece)
    missing_atoms = needed - atoms.keys()
    if missing_atoms:
        raise ValueError('Missing reviewed corpus atoms: ' + repr(sorted(missing_atoms)))
    for word in local:
        parts = _REVIEWED_CORPUS_LOCAL_PARTS[word]
        results[word] = ''.join(piece if piece in _REVIEWED_CORPUS_LITERALS else atoms[piece]
                                for piece in parts[:-1]) + parts[-1]
        if word == 'romanigoj':
            results[word] = re.sub(
                r'(<ruby\b[^>]*>\s*roman\s*)<rt\b[^>]*>.*?</rt>',
                lambda match: match[1] + _REVIEWED_ROMAN_CONTEXT_RT,
                results[word], count=1, flags=re.I | re.S,
            )
    return results


# These independent assignments share their spellings with other analyses in
# ordinary text. Only a complete @root@ in the bundled current kanji modes
# requests the independent root from the manual assignment table.
_EXPLICIT_CANONICAL_ROOTS = frozenset({
    'aerosol', 'anas', 'antheli', 'biplan', 'centiar', 'geo', 'glosofaring', 'imperialism', 'imperialist',
    'litograf', 'piroz', 'riboz',
    # The final i is part of the explicitly requested root.
    'endoskopi', 'mikroskopi', 'telefoni', 'fotografi', 'asistoli', 'eŭfoni',
})


# Exact root requests can differ from the learner's spelling in running
# text (e.g. @akvedukt@o and akvedukto). Never match substrings.
_REVIEWED_ATOMS = frozenset("""
akvedukt aneŭploid bikonkav bikonveks briozo butilhidroksi dietil dimetoksi
dron ekinozo karafic karafit klavikord metan mezosaŭr mezozo neornit nukleosom
oestrogen ombropolarimetr pterosaŭr sporozo urgener
""".split())
# log+i, graf+i, ac+i, re+o and tuj+on can be complete words. The
# agricultural verb but/i must not displace the chemical prefix but/.
_INFLECTED_ATOMS = frozenset(('aci', 'grafi', 'logi', 'reo', 'tujon'))
_ATOM_END = re.compile(r"[ao]j?n?(?![\w@%'’])", re.I)
_VERB_END = re.compile(r"(?:i|[aiou]s|u)(?![\w@%'’])", re.I)
_MARKED_VERB = re.compile(r"(?<![\w@%'’])@(but|dron|a?klimatiz)(i|[aiou]s|u)@(?![\w@%'’])", re.I)
_MARKED_FLOW = re.compile(
    r"(?<![\w@%'’])(@reo@(?:@logi@|@stat@|logi|stat))(?=oj?n?(?![\w@%'’]))", re.I
)


# Only the explicit ide + o + grafi sequence disambiguates grafi here.
# Free @grafi@ can still be the infinitive graf + i.
_MARKED_IDEOGRAPHY = re.compile(
    r"(?<![\w@%'’‐‑-])(?ai:@ide@o@grafi@(?:en?)?)(?![\w@%'’‐‑-])"
)


def _reviewed_atom_overrides(text, matches, format_type):
    # Use the marker offset, not just its payload. Both senses of the
    # same token can occur in a sentence. Keep the x spelling of iĝ.
    targets = {}
    for match in matches:
        word = match[1]
        root = word.lower()
        if (root in _REVIEWED_ATOMS
                or (root in _INFLECTED_ATOMS and _ATOM_END.match(text, match.end()))
                or (root == 'grafi' and format_type != 'HTML格式_Ruby文字_大小调整'
                    and match.start() >= 6
                    and _MARKED_IDEOGRAPHY.match(text, match.start() - 6))
                or (root == 'but' and _VERB_END.match(text, match.end()))):
            targets[match.start()] = word
    if not targets:
        return {}
    if format_type == 'HTML格式_Ruby文字_大小调整':
        return {pos: _medical_ruby(word, _MARKED_GLOSSES[word.lower()])
                for pos, word in targets.items() if word.lower() in _MARKED_GLOSSES}
    pure = format_type == '替换后文字列のみ(仅)保留(简单替换)'
    if not pure and '汉字替换' not in format_type:
        return {}
    labels, widths = _explicit_canonical_assignment_data({w.lower() for w in targets.values()})
    if pure:
        return {pos: labels[word.lower()] for pos, word in targets.items()}
    from esp_replacement_json_make_module import output_format
    return {pos: output_format(word, labels[word.lower()], format_type, widths)
            for pos, word in targets.items()}


_MARKED_GLOSSES = {'dimetoksi': 'ジメトキシ', 'urgener': '泌尿生殖の', 'ombropolarimetr': '偏光計の構成部（duon-で半影偏光計）'}


# A noun ending supplies context for homographs. Only the reviewed subset
# below also has an unambiguous standalone root reading.
_MARKED_NOUN_ROOTS = frozenset("""
aden alo aloj anon anten antus anus biplan bute buton cianorit di eci eman emu era
franj gej glicerid gram ide idus ile indigozid kromiat leŭkoz meningokok met meten
metencefal milion morfi naftil nan nukleozid okt opi opon otus ozid ozon panj pent
reformator ren rutozid salikilat salikozid sapozid sinartr sinost tetr trop uln varan
vulkaniz
""".split())
_MARKED_NOUN_END = re.compile(r"ojn?(?![\w@%'’])|on?(?![\w@%'’])", re.I)


_ISOLATED_ROOTS = frozenset("""
cianorit franj gej glicerid indigozid kromiat leŭkoz meningokok meten metencefal
naftil nan nukleozid ozid panj reformator rutozid salikilat salikozid sapozid
sinartr sinost uln vulkaniz otus
""".split())
_ISOLATED_GLOSSES = {
    'kromiat': 'クロム酸塩',
    'vulkaniz': '加硫する',
    'nan': '小人・矮性',
    'sapozid': 'サポニン',
}
_JOINED_ROOT = re.compile(r"[\w@%'\u2019\u0300-\u036f\u2010\u2011-]")


# Only a separate numeric prefix, or an explicitly split, reviewed compound.
# Keep the noun readings of @di@o, @tetra@ojn and the independent @tetraon@.
_NUMERIC_TAILS = {
    "di": re.compile(r"(@?)(?:tionat|etil|metoksi)\1(?:[ao]j?n?)?", re.I | re.ASCII),
    "tetra": re.compile(r"(@?)(?:tionat|gram)\1(?:[ao]j?n?)?", re.I | re.ASCII),
}


def _marked_numeric_glosses(text, matches, global_rules):
    anchors = {}
    for match in matches:
        word = match[1]
        tail = _NUMERIC_TAILS.get(word.lower())
        if not tail or (match.start() and _JOINED_ROOT.match(text[match.start() - 1])):
            continue
        if _JOINED_ROOT.match(text, match.end()):
            suffix = tail.match(text, match.end())
            if not suffix or _JOINED_ROOT.match(text, suffix.end()):
                continue
        anchor = word + ("TIONAT" if word.isupper() else "tionat")
        anchors.setdefault(anchor, []).append(match.start())
    if not anchors:
        return {}
    # Reuse the numeric gloss and width of ditionat/tetrationat in this language.
    result = {}
    for key, rendered, _ in global_rules or ():
        if key not in anchors:
            continue
        first, end, rest = rendered.partition("</ruby>")
        if first.startswith(f"<ruby>{key[:-6]}<rt ") and rest.lower().startswith("<ruby>tionat<rt "):
            result.update(dict.fromkeys(anchors.pop(key), first + end))
            if not anchors:
                break
    return result


# Match a complete marked stem, optionally with its ending. Do not
# reinterpret phrases or adjacent, separately marked constituents.
# Whole marked roots only. Adjacent @citr@@at@ and @fibr@@om@
# still request two independent roots, with their own senses.
_COMPONENT_SYMBOLS = {
    "lipaz": ((3, "脂ᴸᴵ"), (2, "")),
    "fosfolipaz": ((5, "磷ᶠᴼ"), (3, "脂ᴸᴵ"), (2, "")),
    "rinkocefal": ((4, "嘴ᴿ"), (1, ""), (5, "头ᶜ")),
    "sialore": ((4, "唾ˢᴵ"), (3, "")),
    "citral": ((4, "柑ᶜᴵ"), (2, "")),
    "hemolizin": ((4, "血ᴴ"), (3, "解ᴸ"), (2, "")),
    "ortognat": ((3, "直"), (1, ""), (4, "")),
    "granulomoz": ((8, "粒ᴳᴺ瘤ᴼᴹ"), (2, "症ᴼ")),
    "papilomoz": ((7, "乳头瘤ᴼᴹ"), (2, "症ᴼ")),
}
_COMPONENT_GLOSSES = {
    "sporangi": [[8, "胞子嚢"]],
    "ferocian": [[8, "フェロシアン"]],
    "ganglion": [[8, "リンパ節"]],
    "induktanc": [[9, "インダクタンス"]],
    "kapacitanc": [[10, "静電容量"]],
    "rezistanc": [[9, "電気抵抗"]],
    "signifikanc": [[11, "有意性"]],
    "varianc": [[7, "分散"]],
    "abiogenez": [[1, ""], [3, "生命"], [5, "発生"]],
    "sialogen": [[4, "唾液"], [1, ""], [3, "生成"]],
    "kardiograf": [[5, "心臓"], [1, ""], [4, "記す"]],
    "vaginism": [[8, "膣けいれん"]],
    "citrat": [[6, "クエン酸塩"]],
    "fibrom": [[4, "繊維"], [2, "腫"]],
    "provincialism": [[13, "地方なまり"]],
    "hemolizin": [[9, "溶血素"]],
}
_COMPONENT_MARK = re.compile(
    "(" + "|".join(dict.fromkeys((*_COMPONENT_SYMBOLS, *_COMPONENT_GLOSSES))) + r")([ao]j?n?|en?)?", re.I)


# Only a complete, explicitly marked headword selects the independent sense.
# Separate marks (e.g. @fek@@ul@), longer spans and ordinary words keep
# their existing segmentation. No kanji or ordering rule is added here.
_MARKED_HEADWORD_NOTES = {
    "deism": "理神論",
    "deist": "理神論者",
    "epifenomen": "随伴現象",
    "diafanoskopi": "透照法",
    "fekul": "でんぷん",
}


def _marked_component_readings(matches, format_type):
    pure = format_type == "替换后文字列のみ(仅)保留(简单替换)"
    gloss = format_type == "HTML格式_Ruby文字_大小调整"
    if not (gloss or pure or "汉字替换" in format_type):
        return {}
    entries = _COMPONENT_GLOSSES if gloss else _COMPONENT_SYMBOLS
    out = {}
    for mark in matches:
        word = mark.group(1)
        if gloss and word.isascii() and word.lower() in _MARKED_HEADWORD_NOTES:
            fmt, widths = _brief_ruby_formatter()
            out[mark.start()] = fmt(word, _MARKED_HEADWORD_NOTES[word.lower()], format_type, widths)
            continue
        match = _COMPONENT_MARK.fullmatch(word)
        if not match:
            continue
        parts = entries.get(match[1].lower())
        if not parts:
            continue
        pieces = []
        pos = 0
        for size, label in parts:
            raw = word[pos:pos + size]
            pos += size
            if not label:
                pieces.append(raw)
            elif pure:
                pieces.append(label)
            else:
                fmt, widths = _brief_ruby_formatter()
                pieces.append(fmt(raw, label, format_type, widths))
        out[mark.start()] = "".join(pieces) + word[pos:]
    return out


def _marked_noun_overrides(text, matches, format_type):
    pure = format_type == '替换后文字列のみ(仅)保留(简单替换)'
    gloss = format_type == 'HTML格式_Ruby文字_大小调整'
    if not (pure or gloss or '汉字替换' in format_type):
        return {}
    targets = {}
    for match in matches:
        word = match.group(1)
        stem = word.lower()
        if stem not in _MARKED_NOUN_ROOTS:
            continue
        left = text[match.start()-1:match.start()] if match.start() else ''
        if re.match(r"[\w@%'’]", left):
            continue
        if (_MARKED_NOUN_END.match(text, match.end())
                or (stem == "otus" and re.match(r"(?:aj?n?|en?)(?![\w@%'’])", text[match.end():], re.I))):
            if not gloss or stem in _ISOLATED_GLOSSES:
                targets[match.start()] = word
        # The kanji tables also have em+an, op+on and chemical pent.
        # An isolated @stem@i selects the verb. Leave bare and joined marks
        # (including @pent@il and @pent@an) and existing glosses untouched.
        elif (not gloss and stem in ("eman", "opon", "pent")
              and not _JOINED_ROOT.match(left)
              and text[match.end():match.end() + 1] in ("i", "I")
              and not _JOINED_ROOT.match(text, match.end() + 1)):
            targets[match.start()] = word
        # Explicit ide + o + grafi still denotes the idea. Bare @ide@
        # remains id + e, and longer or separately marked spans keep priority.
        elif (not gloss and stem == 'ide' and not _JOINED_ROOT.match(left)
              and re.match(r"(?ai:o@grafi@(?:[ao]j?n?|en?)?)(?![\w@%'’‐‑-])",
                           text[match.end():])):
            targets[match.start()] = word
        elif (stem in _ISOLATED_ROOTS and not _JOINED_ROOT.match(left)
              and not _JOINED_ROOT.match(text, match.end())):
            targets[match.start()] = word
    if not targets:
        return {}
    if gloss:
        return {pos: _medical_ruby(word, _ISOLATED_GLOSSES[word.lower()])
                for pos, word in targets.items() if word.lower() in _ISOLATED_GLOSSES}
    labels, widths = _explicit_canonical_assignment_data(_MARKED_NOUN_ROOTS)
    if not pure:
        from esp_replacement_json_make_module import output_format
    result = {}
    for pos, word in targets.items():
        label = labels[word.lower()]
        result[pos] = label if pure else output_format(word, label, format_type, widths)
    return result


def _explicit_canonical_assignment_data(roots=_EXPLICIT_CANONICAL_ROOTS):
    data = Path(__file__).resolve().parent / 'app_data'
    with (data / '世界语词根-汉字对应列表_参照2新割当_7791.csv').open(encoding='utf-8-sig', newline='') as source:
        labels = {root: label for root, label in csv.reader(source) if root in roots}
    if labels.keys() != roots:
        raise ValueError('Incomplete assignments for explicitly marked independent roots')
    widths = json.loads((data / 'char_widths.json').read_bytes())
    return labels, widths


def _explicit_canonical_renderings(payloads, format_type):
    pure = format_type == '替换后文字列のみ(仅)保留(简单替换)'
    if not pure and '汉字替换' not in format_type:
        return {}
    # Keep an explicit duck ending outside the root, as in @anas@o.
    explicit_ducks = {s: s[:4] for s in payloads
                      if s[:4].lower() == 'anas' and s[4:].lower() in
                      ('o', 'on', 'oj', 'ojn', 'a', 'an', 'aj', 'ajn', 'e', 'en')}
    wanted = {word for word in payloads if word.lower() in _EXPLICIT_CANONICAL_ROOTS}
    wanted.update(explicit_ducks.values())
    if not wanted:
        return {}
    labels, widths = _explicit_canonical_assignment_data()
    if pure:
        rendered = {word: labels[word.lower()] for word in wanted}
    else:
        from esp_replacement_json_make_module import output_format
        rendered = {word: output_format(word, labels[word.lower()], format_type, widths)
                    for word in wanted}
    return {word: rendered[word] if word in rendered else rendered[explicit_ducks[word]] + word[4:]
            for word in payloads if word in rendered or word in explicit_ducks}



# In anasido, the unrelated verb sid may otherwise win across the boundary.
# In egabio, eg is too short for the ordinary rules. Read both compounds
# from the selected language's existing atoms, including inflected forms.
_DUCK_FIR_PARTS = {
    word: (word[:len(first)], word[len(first):len(stem)], word[len(stem):])
    for first, second in (('anas', 'id'), ('eg', 'abi'))
    for stem in (first + second,)
    for ending in ('', 'a', 'an', 'aj', 'ajn', 'e', 'en', 'o', 'on', 'oj', 'ojn')
    for word in (stem + ending, (stem + ending).capitalize(), (stem + ending).upper())
}
_DUCK_FIR_WORD = re.compile(
    r"(?<![\w@%'’])(" + '|'.join(_DUCK_FIR_PARTS) + r")(?![\w@%'’])"
)
_DUCK_FIR_MARKED = re.compile(
    r"(?<![\w@%'’])@(anas|eg)@(id|abi)([ao]j?n?|en?)?(?![\w@%'’])", re.I
)


def _duck_fir_renderings(payloads, local_rules, format_type):
    selected = set(payloads) & _DUCK_FIR_PARTS.keys()
    if not selected:
        return {}
    needed = {piece for word in selected for piece in _DUCK_FIR_PARTS[word][:2]}
    atoms = {key: value for key, value, _ in local_rules if key in needed}
    # The local anas rule itself represents an + as in the kanji tables.
    atoms.update(_explicit_canonical_renderings(needed, format_type))
    return {word: atoms[first] + atoms[second] + ending
            for word in selected
            for first, second, ending in (_DUCK_FIR_PARTS[word],)
            if first in atoms and second in atoms}


def _expand_duck_fir_marks(text, matches):
    # @anas@ido and @eg@abio use the same atoms as @anasido@ and @egabio@.
    # Respect the marker parser and never reinterpret skipped text or email.
    spans = {m.span() for m in matches}

    def expand(m):
        word = m[1] + m[2] + (m[3] or '')
        if word in _DUCK_FIR_PARTS and (m.start(), m.end(1) + 1) in spans:
            return '@' + word + '@'
        return m[0]

    return _DUCK_FIR_MARKED.sub(expand, text)


_CURRENT_SACCHARIDE_GLOSSES = frozenset(
    spelling
    for stem in ("sakarid", "monosakarid", "disakarid", "trisakarid", "polisakarid")
    for spelling in (stem, stem.upper(), stem.capitalize())
)


_CURRENT_SUCROSE_GLOSSES = frozenset({"sakaroz", "Sakaroz", "SAKAROZ"})


# Restrict these medical readings to complete terms in the current edition.
# Explicit @meteor@@ism@ stays separate, with its original dictionary glosses.
_MEDICAL_WORD = re.compile(r"(?<!\w)(meteorism(?:[ao]j?n?|en?)?)(?!\w)", re.I)
_ANAEROBIC_WORD = re.compile(r"(?<![\w@%'’])(anaerobi(?:[ao]j?n?|en?)?)(?![\w@%'’])", re.I)
_MEDICAL_STEMS = {"meteorism": "鼓腸症", "anaerobi": "嫌気性", "aerobi": "好気性"}


def _medical_ruby(stem, gloss):
    return f'<ruby>{stem}<rt class="XXL_L">{gloss}</rt></ruby>'


def _meteorism_ruby(word):
    # Preserve the learner's meteor/ism split and the inflection.
    return (_medical_ruby(word[:6], "鼓腸") + _medical_ruby(word[6:9], "症")
            + word[9:])


def _current_particle_glosses(payloads, global_rules):
    """The regular full nouns carry the particle sense of -on, unlike @on@."""
    # The existing atomic neutron gloss is attached to the plural neŭtronoj.
    anchors = {}
    for stem in payloads:
        root = stem.lower()
        if root not in ("fonon", "mezon", "neŭtron", "nukleon"):
            continue
        ending = "oj" if root == "neŭtron" else "o"
        if stem.isupper():
            ending = ending.upper()
        anchors[stem + ending] = (stem, ending)
    if not anchors:
        return {}
    result = {}
    for key, rendered, _ in global_rules or ():
        noun = key.strip(" ")
        if noun not in anchors:
            continue
        stem, ending = anchors[noun]
        ruby = rendered.strip(" ")
        if ruby.startswith(f"<ruby>{stem}<rt") and ruby.endswith("</ruby>" + ending):
            result[stem] = ruby[:-len(ending)]
            del anchors[noun]
            if not anchors:
                break
    return result


def _current_exam_renderings(payloads, global_rules):
    """Reuse only the existing noun gloss, leaving the final o outside the marker."""
    wanted = {stem for stem in payloads if stem.lower() in ("endoskopi", "mikroskopi")}
    if not wanted:
        return {}
    nouns = {stem.lower() + "o" for stem in wanted}
    result = {}
    for source, rendered, _ in global_rules or ():
        if not isinstance(source, str) or not isinstance(rendered, str):
            continue
        noun = source.strip(" ")
        if noun not in nouns:
            continue
        root = noun[:-1]
        ruby = rendered.strip(" ")
        if ruby.startswith(f"<ruby>{root}<rt") and ruby.endswith("</ruby>o"):
            for stem in wanted:
                if stem.lower() == root:
                    result[stem] = ruby[:-1].replace(f">{root}<", f">{stem}<", 1)
            nouns.remove(noun)
            if not nouns:
                break
    return result


def _current_sugar_renderings(payloads, global_rules):
    """Only reuse exact annotated stems. Partial dictionaries can omit any of them."""
    wanted = _CURRENT_SACCHARIDE_GLOSSES.intersection(payloads)
    sucrose = _CURRENT_SUCROSE_GLOSSES.intersection(payloads)
    if not (wanted or sucrose):
        return {}
    results = {}
    for old, new, _ in global_rules or ():
        if not isinstance(old, str) or not isinstance(new, str):
            continue
        key = old.strip(' ')
        if key in wanted and new.strip(' '):
            results.setdefault(key, new.strip(' '))
        if key == 'sakarozo' and sucrose:
            # The typed whole word supplies the gloss, with the final o
            # outside the ruby. Keep the spelling chosen inside each marker.
            typed = new.strip(' ')
            if typed.startswith('<ruby>sakaroz<rt') and typed.endswith('</ruby>o'):
                for stem in sucrose:
                    results.setdefault(stem, typed[:-1].replace('>sakaroz<', f'>{stem}<', 1))
        if len(results) == len(wanted) + len(sucrose):
            break
    return results


# In this process, tri + kromi means three colours. Keep the ordinary
# boundaries and layout, including noun/adjective endings inside @...@.
# Neither the metal @kromi@ nor the separate @tri@@kromi@ is in scope.
_CURRENT_TRIKROMI_FORMS = {
    word: word[:len("trikromi")]
    for ending in ('', 'o', 'on', 'oj', 'ojn', 'a', 'an', 'aj', 'ajn', 'e', 'en')
    for form in ('trikromi' + ending,)
    for word in (form, form.capitalize(), form.upper())
}


def _current_trikromi_renderings(payloads, global_rules):
    wanted = set(payloads).intersection(_CURRENT_TRIKROMI_FORMS)
    if not wanted:
        return {}
    stems = {_CURRENT_TRIKROMI_FORMS[word] for word in wanted}
    anchors = _finalized_global_renderings_for_exact_matches(stems, global_rules, stems)
    return {word: anchors[stem] + word[len(stem):]
            for word in wanted for stem in (_CURRENT_TRIKROMI_FORMS[word],) if stem in anchors}


def _render_localized_payload(payload, local_rules, finalized, reviewed, escape):
    if payload in reviewed:
        return reviewed[payload]
    if payload in finalized:
        return finalized[payload]
    return safe_replace(escape(payload), local_rules)


_MARKED_UTERITIS = re.compile(
    r'(?<![\w@])@(uter@@it(?=@(?:oj?n?(?![\w@])|[^\w@]|$))|uterit(?:ojn|oj|on|o)?)@', re.I
)


def _medical_uterit_spans(text, matches, local_rules, global_rules):
    """Reuse the clinical it in the ordinary uterit entry only at explicit noun boundaries."""
    spans = {(m.start(), m.end()) for m in matches}
    candidates = []
    for m in _MARKED_UTERITIS.finditer(text):
        start, end = m.span()
        # Check the parser's spans so text inside a protected region or email cannot qualify.
        parts = ((start, start + 6), (start + 6, end)) if '@@' in m[1] else ((start, end),)
        if all(part in spans for part in parts):
            candidates.append((m, parts))
    if not candidates:
        return matches, {}

    words = {m[1].replace('@@', '') for m, _ in candidates}
    ordinary = {}
    for word, value, _ in global_rules:
        if word in words:
            ordinary.setdefault(word, value)
    atom_keys = words | {word[:4] for word in words} | {word[:6] for word in words}
    local = {word: value for word, value, _ in local_rules if word in atom_keys}
    replacements = {}
    removed = set()
    combined = []
    for m, parts in candidates:
        word = m[1].replace('@@', '')
        if word not in ordinary or (len(parts) == 1 and word[:6] in local):
            continue  # Keep the independent local kanji entry when the user marks the whole root.
        value = ordinary[word]
        _, boundary, remainder = value.partition('</ruby>')
        if boundary and remainder.startswith('<ruby>') and word[:4] in local:
            value = local[word[:4]] + remainder
        replacements[m.start()] = value
        removed.update(parts)
        combined.append(m)
    return sorted([m for m in matches if m.span() not in removed] + combined,
                  key=lambda m: m.start()), replacements


def _tetra_bird_overrides(text, matches, global_rules):
    """Distinguish @tetra@o from prefix @tetra@ and genus @tetraon@."""
    targets = {}
    for match in matches:
        mark = match.group(1)
        if mark.lower() == 'tetra' and re.match(r'(?i:ojn|oj|on|o)(?!\w)', text[match.end():]):
            # Only the stem lies inside the markers. Leave the typed ending intact.
            targets[match.start()] = (mark + ('O' if mark.isupper() else 'o'), 1)
        elif mark.lower() in ('tetrao', 'tetraoj', 'tetraojn'):
            targets[match.start()] = (mark, 0)
    forms = {word for word, _ in targets.values()}
    values = _finalized_global_renderings_for_exact_matches(forms, global_rules, forms)
    return {pos: values[word][:-trim] if trim else values[word]
            for pos, (word, trim) in targets.items() if word in values}


# Keep the complete anaerobi reading ahead of the longer aerobia rule.
# In metriajn the longer triajn rule can take the final six letters.
# Likewise eksajn and enajn can take the end of kreksajn and focenajn.
# Protect spam/ist/ojn and tragant/ojn from embedded am/ist and ag/ant.
_REVIEWED_THREE_LETTER_ENDINGS = re.compile(
    r"(?<![\w@%'’])(metriajn|Metriajn|METRIAJN|"
    r"tragantojn|Tragantojn|TRAGANTOJN|"
    r"spamistojn|Spamistojn|SPAMISTOJN|"
    r"kreksajn|Kreksajn|KREKSAJN|focenajn|Focenajn|FOCENAJN|"
    r"anaerobiajn|Anaerobiajn|ANAEROBIAJN|anaerobiojn|Anaerobiojn|ANAEROBIOJN)(?![\w@%'’])")


# Exact segmentations only. The 129 reviewed inputs share 125 stems.
# Never infer a measurement from the substring "metr": @metr@o, the unit
# neŭton@metr@o and the deliberately ambiguous omo@metr@o keep their reading.
_MEASUREMENT_SEGMENTS = """
    @acid@i@metr@ @acid@o@metr@ @aer@o@metr@ @aks@io@metr@
    @aktin@o@metr@ @alkohol@o@metr@ @alt@i@metr@ @alt@o@metr@
    @anem@o@metr@ @are@o@metr@ @atm@o@metr@ @aŭd@o@metr@
    @bar@o@metr@ @bat@o@metr@ @benzin@o@metr@ @bol@o@metr@
    @buter@o@metr@ @cikl@o@metr@ @dens@o@metr@ @dielektrik@@metr@
    @dinam@o@metr@ @doz@o@metr@ @du@@on@@dia@@metr@ @du@@on@@ombr@o@polar@i@metr@
    @ekspon@o@metr@ @el@@radi@o@metr@ @elektr@o@dinam@o@metr@ @elektr@o@metr@
    @estez@o@metr@ @flagr@o@fot@o@metr@ @flu@o@metr@ @fon@o@metr@
    @fot@o@metr@ @frekvenc@o@metr@ @galvan@o@metr@ @gas@@metr@
    @gas@o@metr@ @geo@@metr@ed @gir@o@metr@ @goni@o@metr@
    @gravit@o@metr@ @hidr@o@metr@ @higr@o@metr@ @hips@o@metr@
    @impuls@o@metr@ @interfer@o@metr@ @izol@@metr@ @kalkul@@metr@
    @kilo@@metr@il @klin@o@metr@ @kolor@@metr@ @kolor@o@metr@
    @krem@o@metr@ @kron@o@metr@ @kron@o@metr@ist @lakt@o@dens@o@metr@
    @lens@o@metr@ @magnet@o@metr@ @makro@@metr@ @maksimum@@term@o@metr@
    @man@o@metr@ @megom@@metr@ @nef@o@metr@ @od@o@metr@
    @oftalm@o@metr@ @ole@o@metr@ @ond@o@metr@ @opt@o@metr@
    @osmoz@@metr@ @osmoz@o@metr@ @ozon@o@metr@ @pir@@geo@@metr@
    @pir@@heli@o@metr@ @pir@o@metr@ @plan@i@metr@ @pluv@@metr@
    @pluv@o@metr@ @polar@i@metr@ @radi@o@goni@o@metr@ @radi@o@metr@
    @rapid@o@metr@ @refrakt@o@metr@ @rivolu@@metr@ @ros@o@metr@
    @sakar@o@metr@ @scintil@o@metr@ @sfer@o@metr@ @sfigm@o@man@o@metr@
    @son@@metr@ @spektr@o@metr@ @spir@o@metr@ @strab@o@metr@
    @taki@@metr@ @taksi@@metr@ @tele@@metr@ @tensi@@metr@
    @tensi@o@metr@ @tip@o@metr@ @tord@o@metr@ @trem@o@metr@
    @urin@o@metr@ @vaku@@metr@ @vapor@@metr@ @vari@o@metr@
    @vat@@hor@o@metr@ @vat@@metr@ @vibr@o@metr@ @viskoz@o@metr@
    @volumen@o@metr@ amper@metr@ ekono@metr@ik ergo@metr@
    hodo@metr@ kalori@metr@ kateto@metr@ kulombo@metr@
    kurvi@metr@ om@metr@ piezo@metr@ pikno@metr@
    potencio@metr@ psikro@metr@ takeo@metr@ volt@metr@
    volta@metr@
""".split()
_MARKED_MEASUREMENT = re.compile(
    r"(?<![\w@])("
    r"(?:@(?:geo|dia|peri|izo)@@metr@|@term@o@metr@|@metr@o@logi@)(?=(?:[oa]j?n?|en?)?(?![\w@]))"
    r"|(?:" + "|".join(map(re.escape, _MEASUREMENT_SEGMENTS)) +
    r")(?=(?:[oa]j?n?|en?|i|as|is|os|us|u)?(?![\w@])))", re.I
)


# Preserve the independent @efedrin@ root. Only an explicit boundary
# between efedr and in, or an explicitly marked prefix alone, selects the
# ordinary chemical entry. The free suffix @in@ keeps its separate sense.
_MARKED_EPHEDRINE = re.compile(
    r"(?<![\w@])((?:(?:@pseŭdo@|pseŭdo)?(?:@efedr@(?:@in@|in)|efedr@in@)|@pseŭdo@efedrin))"
    r"(?=(?:[oa]j?n?|en?)?(?![\w@]))", re.I
)
_EPHEDRINE_ATOM_PREFIX = re.compile(
    r"(?<![\w@])(pseŭdo)(?=@efedrin@(?:[oa]j?n?|en?)?(?![\w@]))", re.I
)


# These linked nouns retain the connecting vowel. Free @grafi@ and
# @logi@ keep their existing interpretations outside the two exact splits.
_MARKED_ICON = re.compile(
    r"(?<![\w@])(@ikon@o@(?:grafi|logi)@)(?=(?:[oa]j?n?|en?)?(?![\w@]))", re.I
)


def _measurement_spans(text, matches, global_rules):
    return _reviewed_stem_spans(text, matches, global_rules, _MARKED_MEASUREMENT)


def _reviewed_stem_spans(text, matches, global_rules, pattern):
    spans = {m.span() for m in matches}
    selected = []
    for m in pattern.finditer(text):
        # Every boundary must have survived the normal email and %...% parser.
        # Unmarked connecting vowels and literal prefixes remain in the stem.
        parts = [x.span() for x in AT_PATTERN.finditer(text, *m.span())]
        stem = m[1].replace('@', '')
        if parts and all(part in spans for part in parts):
            selected.append((m, parts, stem))
    if not selected:
        return matches, {}
    stems = {stem for _, _, stem in selected}
    # Use only an exact dictionary stem in the requested case. First rule
    # wins, including user corrections. Unknown casing keeps local handling.
    ordinary = {}
    for rule in global_rules:
        if rule[0] in stems:
            ordinary.setdefault(rule[0], rule[1])
            if len(ordinary) == len(stems):
                break
    removed, combined, overrides = set(), [], {}
    for m, parts, stem in selected:
        if stem in ordinary:
            removed.update(parts)
            combined.append(m)
            overrides[m.start()] = ordinary[stem]
    return sorted([m for m in matches if m.span() not in removed] + combined,
                  key=lambda m: m.start()), overrides


# Only explicit splits found in the reviewed learner entries request
# carbon-chain senses. Do not conflate @metan@o with @met@ano or @et@a
# with @et@ano. Reuse the ordinary dictionary, including its glosses.
_CHEMICAL_BOUNDARY = re.compile(
    r"(?<![\w@%’'-])(?:"
    r"@met@(?:an(?:al|bakteri|ol)?|il(?:alkohol|amin|glikol|hidrarg|klorid|viol)|oksil?)|"
    r"@et@(?:an(?:al|ol|olat)?|en|il(?:ism)?|in|oksi)|"
    r"@prop@(?:an(?:al|gas)?|en(?:al|aldehid|at)?|il)|@heks@an|"
    r"diazo@met@an|di@met@oksifenol|2,2,4-tri@met@ilpentan|"
    r"1,2-@et@andiol|poli@et@en|di@et@ilmorfin|ciklo@heks@anon|"
    r"2-@prop@(?:enil|anol)|1,2-@prop@andiol|izo@prop@(?:il(?:benzen)?|ol)"
    r")(?:[oa]j?n?|en?)(?![\w@%’'-])", re.I
)
# @met@ilo explicitly requests the same split as ordinary metilo.
# @metil@o continues to use the independent methyl root.
_SPLIT_METHYL = re.compile(r"(?<![\w@%’'-])(@met@il)(?=[oa]j?n?(?![\w@%’'-]))", re.I)
_PROP_PREFIX = re.compile(r"(?<![\w@%’'-])(@prop@)(?![\w@%’])", re.I)


# Three alkanes and tujol have no independent assignment. Leave
# @metan@o, @metano@ and the other independent roots untouched.
_MARKED_CHEMICAL = re.compile(
    r"(?<![\w@%’'-])@(?:(?:et|prop|heks)an(?:@[oa]j?n?|[oa]j?n?@)|tujol(?:@oj?n?|oj?n?@))(?![\w@%’'-])", re.I
)


# In the PIV collocation naft/at/a acid/o use the existing chemical
# at, never the passive participle. Leave separately marked @at@ alone.
_NAFT_FORMS = re.compile(
    r"(?<![\w@%’'‐‑-])(naft(?:an|ajn?|en(?:aj?n?|en?)?|aliojn))(?![\w@%’'‐‑-])", re.I)
_NAFT_ACID = re.compile(r"(?<![\w@%’'‐‑-])(naftataj?n?)(?=[ \t]+acidoj?n?(?![\w@%’'‐‑-]))", re.I)
_MARKED_NAFT_ACID = re.compile(
    r"(?<![\w@%’'‐‑-])(?:@naftataj?n?[ \t]+acidoj?n?@(?![\w@%’'‐‑-])|"
    r"(?:@naft@ataj?n?|@naftat@aj?n?|@naftataj?n?@)(?=[ \t]+acidoj?n?(?![\w@%’'‐‑-])))", re.I)
_CHEMICAL_WORD = re.compile("|".join(p.pattern for p in (
    _CHEMICAL_BOUNDARY, _MARKED_CHEMICAL, _MARKED_NAFT_ACID)), re.I)


def _expand_chemical_marks(text, matches):
    spans = {match.span() for match in matches}

    def expand(word):
        mark = AT_PATTERN.search(text, *word.span())
        return word[0].replace("@", "") if mark and mark.span() in spans else word[0]

    return _CHEMICAL_WORD.sub(expand, text)


# but/i, but/il/o are agricultural. The independent but/ marker and the
# named C4 compounds use the chemical prefix. Do not infer a sense for every
# word starting with but (butono, butero, buteo, etc.).
# The earlier ksen-only update kept sene out of generic auto-corrections.
# Only these independent spellings have now been reviewed as sen + e.
_SENE_WORD = re.compile(r"(?<![\w@%’'\u0300-\u036f-])(sene|Sene|SENE)(?![\w@%’'\u0300-\u036f-])")
_BUT_WORD = re.compile(r"(?<![\w@%’'-])((?:@?izo)?@?but[a-z@]{0,24})(?![\w@%’'-])", re.I)
_BUT_FORM = re.compile(r"(but(?:ilhidroksi(?:anizol|toluen)|adien|anon|anol|an|en|in|il)?|izobutanol)([oa]j?n?)", re.I)
_BHUTANESE = re.compile(r"(?:@?butan@?@?an@?[ao]j?n?@?|@butanan@[ao]j?n?)", re.I)
# Unlike the isolated chemical adjective butana, these noun phrases are
# geographic. Require agreement and stay on one line, outside @ / % spans.
_BHUTAN_ADJECTIVE_CONTEXT = re.compile(
    r"butana(?P<ending>j?n?)[ \t]+(?:lingv|kultur|dom|(?:kampara(?P=ending)[ \t]+)?vilaĝ)"
    r"o(?P=ending)(?![\w@%’'-])", re.I)
_BUTYL_CONTEXT = re.compile(r"[ \t]+(?:klorid|acetat|alkohol)oj?n?(?![\w@%’'-])", re.I)


# Verified ordinary spellings. The final item is the literal inflection.
# Reuse existing @...@ decisions without widening their scope in fixed editions.
_KYOTO_PARTS = {
    'Landaro': ('Land', 'ar', 'o'),
    'Landaron': ('Land', 'ar', 'on'),
    'Emociego': ('Emoci', 'eg', 'o'),
    'Ekrankapto': ('Ekran', 'kapt', 'o'),
    'Filozofion': ('Filozofi', 'on'),
    'Opoziciaj': ('Opozici', 'aj'),
    'Unia': ('Uni', 'a'),
    'intermonda': ('inter', 'mond', 'a'),
    'jutubkanaloj': ('jutub', 'kanal', 'oj'),
    'Gemologoj': ('Gem', 'o', 'log', 'oj'),
    'Tekno': ('Tekno', ''),
    'Niĝerio': ('Niĝer', 'io'),
    'NIĜERIO': ('NIĜER', 'IO'),
    'niĝeria': ('niĝer', 'ia'),
    'filozofioj': ('filozof', 'ioj'),
    'Manĉulando': ('Manĉu', 'land', 'o'),
    'Manĝurio': ('Manĝur', 'io'),
    'MANĈOŬKUO': ('MANĈOŬKU', 'O'),
    'Manĉoŭkuo': ('Manĉoŭku', 'o'),
    'Manĉoŭkuon': ('Manĉoŭku', 'on'),
    'Manĉoŭkŭo': ('Manĉoŭkŭ', 'o'),
    'Manĉoŭkŭon': ('Manĉoŭkŭ', 'on'),
    'Manĝoŭkŭo': ('Manĝoŭkŭ', 'o'),
    'Sinĉino': ('Sinĉin', 'o'),
    'Ŝinkino': ('Ŝinkin', 'o'),
    'Kvantunga': ('Kvantung', 'a'),
    'Guomindango': ('Guomindang', 'o'),
    'Haloveno': ('Haloven', 'o'),
    'Halovenon': ('Haloven', 'on'),
    'halovena': ('haloven', 'a'),
    'Portharkorto': ('Portharkort', 'o'),
    'Lukiano': ('Lukian', 'o'),
    'Samosato': ('Samosat', 'o'),
    'Apulejo': ('Apulej', 'o'),
    'Antisteno': ('Antisten', 'o'),
    'amas': ('amas', ''),
    'antaŭeko': _REVIEWED_CORPUS_LOCAL_PARTS['antaŭeko'],
    'aperdato': _REVIEWED_CORPUS_LOCAL_PARTS['aperdato'],
    'apo': ('ap', 'o'),
    'aristokratino': _REVIEWED_CORPUS_LOCAL_PARTS['aristokratino'],
    'aristotelanojn': ('aristotel', 'an', 'ojn'),
    'armeecigitaj': ('arme', 'ec', 'ig', 'it', 'aj'),
    'arĥontojn': ('arĥont', 'ojn'),
    'atestantojn': ('atest', 'ant', 'ojn'),
    'atestintojn': ('atest', 'int', 'ojn'),
    'azudo': ('azud', 'o'),
    'aŭskultovizitoj': ('aŭskult', 'o', 'vizit', 'oj'),
    'aŭskultovizitojn': ('aŭskult', 'o', 'vizit', 'ojn'),
    'aŭskultoviziton': _REVIEWED_CORPUS_LOCAL_PARTS['aŭskultoviziton'],
    'birdovo': ('bird', 'ov', 'o'),
    'dekstremuloj': _REVIEWED_CORPUS_LOCAL_PARTS['dekstremuloj'],
    'direktiĝantan': ('direkt', 'iĝ', 'ant', 'an'),
    'domajno': ('domajn', 'o'),
    'ekskursanoj': ('ekskurs', 'an', 'oj'),
    'eksonima': ('eksonim', 'a'),
    'eksonimon': ('eksonim', 'on'),
    'ekstermovadaj': _REVIEWED_CORPUS_LOCAL_PARTS['ekstermovadaj'],
    'emoĝia': ('emoĝi', 'a'),
    'emoĝio': ('emoĝi', 'o'),
    'emoĝioj': ('emoĝi', 'oj'),
    'emoĝiojn': ('emoĝi', 'ojn'),
    'emoĝion': ('emoĝi', 'on'),
    'fantomaĵoj': ('fantom', 'aĵ', 'oj'),
    'filozofiajn': ('filozofi', 'ajn'),
    'filozofion': _REVIEWED_CORPUS_LOCAL_PARTS['filozofion'],
    'frititaĵoj': ('frit', 'it', 'aĵ', 'oj'),
    'glurizajn': ('glu', 'riz', 'ajn'),
    'gvidendaj': ('gvid', 'end', 'aj'),
    'interetna': ('inter', 'etn', 'a'),
    'interetnaj': ('inter', 'etn', 'aj'),
    'japanino': ('japan', 'in', 'o'),
    'karaokejo': ('karaok', 'ej', 'o'),
    'kodaro': ('kod', 'ar', 'o'),
    'koleginoj': _REVIEWED_CORPUS_LOCAL_PARTS['koleginoj'],
    'konilon': _REVIEWED_CORPUS_LOCAL_PARTS['konilon'],
    'kontraŭkvirecon': ('kontraŭ', 'kvir', 'ec', 'on'),
    'koree': ('kore', 'e'),
    'korelingvaj': ('kore', 'lingv', 'aj'),
    'korelingvajn': _REVIEWED_CORPUS_LOCAL_PARTS['korelingvajn'],
    'landaron': _REVIEWED_CORPUS_LOCAL_PARTS['landaron'],
    'malfidinda': _REVIEWED_CORPUS_LOCAL_PARTS['malfidinda'],
    'manĉoŭkuan': ('manĉoŭku', 'an'),
    'multeco': ('mult', 'ec', 'o'),
    'nemateriala': ('ne', 'material', 'a'),
    'numeraro': ('numer', 'ar', 'o'),
    'opoziciaj': ('opozici', 'aj'),
    'opoziciajn': ('opozici', 'ajn'),
    'paelon': ('pael', 'on'),
    'personnomojn': ('person', 'nom', 'ojn'),
    'pikeco': ('pik', 'ec', 'o'),
    'pitagoranojn': ('pitagor', 'an', 'ojn'),
    'platonistojn': ('platon', 'ist', 'ojn'),
    'plijariĝi': ('pli', 'jar', 'iĝ', 'i'),
    'plurkulturismo': ('plur', 'kultur', 'ism', 'o'),
    'postenakirado': ('posten', 'akir', 'ad', 'o'),
    'postenakirajn': ('posten', 'akir', 'ajn'),
    'povantaj': ('pov', 'ant', 'aj'),
    'protagonisma': ('protagonism', 'a'),
    'puregan': ('pur', 'eg', 'an'),
    'realigilo': ('real', 'ig', 'il', 'o'),
    'regularojn': _REVIEWED_CORPUS_LOCAL_PARTS['regularojn'],
    'rin': ('ri', 'n'),
    'rubo': ('rub', 'o'),
    'saĝega': ('saĝ', 'eg', 'a'),
    'sendeteneco': ('sen', 'de', 'ten', 'ec', 'o'),
    'sidnejano': ('sidnej', 'an', 'o'),
    'skanaĵoj': _REVIEWED_CORPUS_LOCAL_PARTS['skanaĵoj'],
    'spioniloj': ('spion', 'il', 'oj'),
    'teamanojn': _REVIEWED_CORPUS_LOCAL_PARTS['teamanojn'],
    'teknomuziko': ('tekno', 'muzik', 'o'),
    'tradukteamanojn': _REVIEWED_CORPUS_LOCAL_PARTS['tradukteamanojn'],
    'valencianoj': ('valenci', 'an', 'oj'),
    'videbleco': _REVIEWED_CORPUS_LOCAL_PARTS['videbleco'],
    'vortuzon': _REVIEWED_CORPUS_LOCAL_PARTS['vortuzon'],
    'ŝtateco': ('ŝtat', 'ec', 'o'),
}
# Unassigned roots retain their spelling. These glosses are local to the
# listed forms and never give a new kanji to a name or a loanword.
_KYOTO_GLOSSES = {
    'Tekno': 'テクノ',
    'jutub': 'YouTube',
    'Manĉu': '満洲',
    'Manĝur': '満洲',
    'MANĈOŬKU': '満洲国',
    'Manĉoŭku': '満洲国',
    'Manĉoŭkŭ': '満洲国',
    'Manĝoŭkŭ': '満洲国',
    'Sinĉin': '新京',
    'Ŝinkin': '新京',
    'Kvantung': '関東州',
    'Guomindang': '国民党',
    'Haloven': 'ハロウィーン',
    'haloven': 'ハロウィーン',
    'Portharkort': 'ポートハーコート',
    'Lukian': 'ルキアノス',
    'Samosat': 'サモサタ',
    'Apulej': 'アプレイウス',
    'Antisten': 'アンティステネス',
    'ap': 'アプリ',
    'arĥont': 'アルコン職',
    'azud': '取水堰',
    'domajn': '領域',
    'eksonim': '外名',
    'emoĝi': '絵文字',
    'karaok': 'カラオケ',
    'kvir': 'クィア',
    'manĉoŭku': '満洲国',
    'pael': 'パエリア',
    'protagonism': '主導的関与',
    'ri': '中性三人称',
    'tekno': 'テクノ',
}
# Preserve the running-text annotations where the original boundary
# was already correct. Localized @root@ meanings can be different.
_KYOTO_KEPT = {
    'ad': '継続',
    'ant': '能動継続',
    'antaŭ': '前に',
    'ar': '群',
    'frit': '揚げる',
    'int': '能動完了',
    'inter': '間に',
    'kontraŭ': '反対して;抗-',
    'mult': '多い',
    'pik': '刺す',
    'posten': '持ち場',
    'saĝ': '賢い',
    'sen': 'なしで',
    'traduk': '翻訳する',
    'vid': '見る',
    'vizit': '訪問する',
    'vort': '語',
}
_KYOTO_CONTEXT = {
    ('Emociego', 'Emoci'): '感動させる',
    ('jutubkanaloj', 'kanal'): 'チャンネル',
    ('Gemologoj', 'log'): '学者',
    ('filozofioj', 'filozof'): '哲学',
    ('Landaro', 'Land'): '国',
    ('Landaron', 'Land'): '国',
    ('niĝeria', 'niĝer'): 'ナイジェリア',
    ('Niĝerio', 'Niĝer'): 'ナイジェリア',
    ('NIĜERIO', 'NIĜER'): 'ナイジェリア',
    ('kodaro', 'kod'): 'コード',
    ('plurkulturismo', 'kultur'): '文化',
    ('rubo', 'rub'): 'ごみ・瓦礫',
    ('nemateriala', 'material'): '物質的な',
    ('glurizajn', 'glu'): '粘着・糊',
}
# Exact foreign spellings previously annotated as unrelated Esperanto
# fragments. The final (only) part passes through with no generated ruby.
# Ambiguous spellings such as Lian, Julia and amu must stay contextual.
_KYOTO_FOREIGN = """
ALBAL ALBORAIA Adib Aishinkakura Alzheimer Amunts Benĝi Berveling
Bilibili Bobkiewicz Carnia Casali Catalunya Chamisa Chiljeongsan Chongqing
Datong Dongji Eltunko Emmerson Evans Evildea Faitanar Fujian
Fukuyama Fusine GAZETESI Gemini Gerrit Gladyr Gudskov HAKIMIYETI
Hanyang Harvard Hiroko Huntington IBAN ISSN Jingzhou Junhong
Kakei Kangte Kenneth Kokkashugi Korvaks Kouloglou Lanfranco Lins
MANISES MESTALLA MILLIYE MISLATA MUNDISSIMA Manju Manzhou Massanassa
Massimo Matsuoka Merz Mestalla Mietendeckel Mislata Miyake Mugabe
Nakatuka Obana Ortxata Oscar PayPal Predator QUART Quart
RASCANYA Rascanya Ripani Rotterdam SHUTTERSTOCK Saealsim Sambal Samhain
Scruton Shinking Shinkyo Spotify TORMOS TORRENT Takudzwa Tanabe
Tarvisio Tormos Tsvangirai Uangtaŭ Ubang Weishan Wikicommons XIRIVELLA
Xirivella Zhizheng algordanza custodes custodiet drumline gorengan horchata
kitchi kokutai ogbala ortxata regants romesco sambal tonarigumi
Ĉilĝong Ĉilĝongsan ĉilĝongsan Ŝinja Ŝujano
""".split()
_KYOTO_PARTS.update({word: (word,) for word in _KYOTO_FOREIGN})
_KYOTO_TOKEN = re.compile(r"(?<![\w@%])(" + "|".join(map(re.escape, _KYOTO_PARTS)) + r")(?:(?![\w@%])|(?=\d{1,3}\.))")


def _kyoto_words(text, local_rules, format_type):
    # A following footnote (one to three digits and a period) is outside the word.
    # Only unmarked, complete words. Do not change am + as, nasal rin,
    # or ordinary rubo when resolving a specific compound or pronoun.
    matches = []
    for match in _KYOTO_TOKEN.finditer(text):
        word = match[1]
        if word == 'amas' and not re.match(r'-movado(?!\w)', text[match.end():match.end()+8]):
            continue
        if word == 'rubo' and not re.match(r'-reciklejoj?n?(?!\w)', text[match.end():match.end()+13]):
            continue
        if word == 'rin' and not re.search(r'\b\w+(?:as|is|os|us)[ \t]+$', text[max(0, match.start()-48):match.start()]):
            continue
        matches.append(match)
    if not matches:
        return [], {}
    selected = {m[1] for m in matches}
    needed = {part for word in selected for part in _KYOTO_PARTS[word][:-1]}
    atoms = {old: new for old, new, _ in local_rules if old in needed}
    gloss = format_type == 'HTML格式_Ruby文字_大小调整'
    rendered = {}
    for word in selected:
        parts = _KYOTO_PARTS[word]
        pieces = []
        for part in parts[:-1]:
            note = _KYOTO_CONTEXT.get((word, part), _KYOTO_GLOSSES.get(part, _KYOTO_KEPT.get(part)))
            if gloss and note:
                formatter, widths = _brief_ruby_formatter()
                pieces.append(formatter(part, note, format_type, widths))
            elif part in _REVIEWED_CORPUS_LITERALS:
                pieces.append(part)
            else:
                pieces.append(atoms.get(part, part))
        rendered[word] = ''.join(pieces) + parts[-1]
    return matches, rendered


# Narrow, whole-word repairs. Ruby glosses and kanji have independent rules:
# e.g. geologi is already right in kanji, psikanalizist in the gloss list.
# Do not change the separate, explicitly reviewed pedagog/i and deven readings.
_INFLECT_BOTH = {
    'kler': ('on oj ojn', ('kler',)),
    'atribut': ('on oj ojn', ('atribut',)),
    'general': ('ojn', ('general',)),
    'ĝojad': ('ojn', ('ĝoj', 'ad')),
    'monul': ('on oj ojn', ('mon', 'ul')),
    'deirig': ('ojn', ('de', 'ir', 'ig')),
    'malsimetri': ('ojn', ('mal', 'simetri')),
    'celat': ('on oj ojn', ('cel', 'at')),
    'realigil': ('on oj', ('real', 'ig', 'il')),
    'insular': ('ojn', ('insul', 'ar')),
    'drinkad': ('ojn', ('drink', 'ad')),
    'rigardad': ('ojn', ('rigard', 'ad')),
    'komplezet': ('on', ('komplez', 'et')),
    'trinkad': ('ojn', ('trink', 'ad')),
}
_INFLECT_GLOSS = {
    'silabar': ('ojn', ('silab', 'ar')),
    'geologi': ('ojn', ('geo', 'logi')),
    'planŝanĝad': ('on', ('plan', 'ŝanĝ', 'ad')),
    'kaŝobservad': ('on', ('kaŝ', 'observ', 'ad')),
    'diskonigad': ('on', ('dis', 'kon', 'ig', 'ad')),
    'drinkad': ('on oj', ('drink', 'ad')),
    'reprezentad': ('on', ('re', 'prezent', 'ad')),
}
_INFLECT_KANJI = {
    'dudek': ('an', ('du', 'dek')),
    'psikanalizist': ('on oj ojn', ('psik', 'analiz', 'ist')),
    'dekokjarul': ('o on oj ojn', ('dek', 'ok', 'jar', 'ul')),
    'milionfoj': ('e', ('milion', 'foj')),
    'vicrektorin': ('o on oj ojn', ('vic', 'rektor', 'in')),
    'benediktanin': ('a aj an ajn', ('benediktan', 'in')),
    'pollingv': ('a aj an ajn e', ('pol', 'lingv')),
}
# Reviewed unassigned forms. For example, manga is not mang + a.
_KANJI_UNMAPPED = frozenset("""
pandemio pandemion pandemioj pandemiojn pandemia pandemiaj pandemian pandemiajn
informatiko informatikon informatikoj informatikojn informatika informatikaj informatikan informatikajn
magnata magnatan magnataj magnatajn ekscepta
manĉura manĉuraj manĉurajn manĉure jutubo jutubon jutuboj jutubojn jutuba jutube\nblogon radarojn rokokon rokokojn mikadojn rubaŝka dojmis dojmos
papalago papalagon papalagoj papalagojn kampuso kampuson kampusoj kampusojn
mangao mangaon mangaoj mangaojn rojbos memeo memeon memeoj memeojn
""".split())
# Case matters. Protect only attested, independently checked spellings in
# kanji output. Do not suppress the language-specific notes in gloss mode.
_KANJI_SPELLINGS = frozenset("""
Adalberto Adejemi Andrzej Antoni Aragona Arquien Bath Beaufront Berezovka Bisajaso Bletchley
Boleslao Borovko Budziszyn Bulonja Bulski Cebuo Chopin Cisarua Comenius Couturat Deguĉi
Doppler Dungguo Duolingo Duolingon Edward Einstein Eroŝenko Gangnam Gemblou Harbina Haĉiooĵi
Hokkaido Hualjan Hubble Hubei Hukuoka Hukuta Hutabatei Inazoo Instagramo Inuta Iranon Irene
Itabashi JAMAŬĈI Jacugatake Jamanasi Jetunde Jiamusi Jutubo Kamakuron Kameoka Kanagaŭa
Karpacz Katederalo Kawasaki Kazimiera Kazimierz Kimoto Kinugasa Kiota Klemens Kolomiec
Konfucio Kong Konigsberg Konrad Krakova Krebs Kuroita Langtang Leibniz Leonel Lessing Liang
Linyi Lipovski Ludwika Lusin Manabu Mankiĉi Manĉura Markoviĉ Marshyangdi Martha Masao Mijake
Mijamoto Mikulicz Milsko Missisipi Mondial Morimoto Mukdena Mukdeno Mutoo Nevers Newton
Nomra Nurnbergo Odeon Okajama Okajamo Okayama Onisaburo Onisaburoo Ostrogski Otton PASOK
Petitjean Poznan Prakash Probal Ritsumeikan Robert SERIŜEV SUMII Sakae Sakai Samosierra
Samuel Sanfrancisko Sapporo Schlossberg Sekaigo Sekelj Selten Sendai Seongnam Seoulo Sergjon
Seriŝev Shangqiu Sitelenpona Sitelenpono Sitelenponon Sitges Sobiepan Sobieski Soichiro
Songshan Stalin Stanibor Subirats Sudety Sugihara Sunayama Sunmi Tajvana Takafumi Tamka
Tianjin Tiavea Tokian Tokipona Tony Trompeter Trump Tryjanowski Urakami Vitsinskij
Wojtakowski Yanagihara Zhejiang Zoucheng amaziĥa aragona arizona atajala berbera hegelan
jutuba jutube jutubo litva manĉura manĉuraj manĉurajn manĉure sidneja sitelenponaj tajvan
tajvanaj tokipona tokiponaj Ĉieko Ŝimei
""".split())
_RECHECK_WORD = re.compile(r"(?<![\w@%])([^\W\d_]+)(?:(?![\w@%])|(?=\d{1,3}\.))")


def _inflected_parts(*groups):
    return {stem + ending: parts
            for group in groups for stem, (endings, parts) in group.items()
            for ending in endings.split()}


# Complete ordinary forms only. Do not alter the connective vowel of
# psik/o/logi, the number prefix bi, the conjunction tamen or marked spans.
_IDENTIFIER_FORMS = {
    'anter': ('an ajn', ('anter',)),
    'fonet': ('o oj on ojn a aj an ajn e en', ('fonet',)),
    'foni': ('an ajn en', ('foni',)),
    'eki': ('a aj an ajn e en', ('eki',)),
    'emu': ('a aj an ajn e en', ('emu',)),
    'galag': ('ajn', ('galag',)),
    'karpen': ('ajn', ('karpen',)),
    'katalp': ('ajn', ('katalp',)),
    'mant': ('an ajn en', ('mant',)),
    'meli': ('aj ajn en', ('meli',)),
    'tam': ('ajn', ('tam',)),
    'tipul': ('ajn', ('tipul',)),
    'kalam': ('en', ('kalam',)),
    'filant': ('ajn', ('filant',)),
    'kvasi': ('ajn', ('kvasi',)),
    'arum': ('aj an ajn en', ('arum',)),
    'fikari': ('ajn', ('fikari',)),
    'biont': ('aj an ajn en', ('biont',)),
    'feminist': ('ojn ajn', ('feminist',)),
}
_IDENTIFIER_ENDINGS = _inflected_parts(_IDENTIFIER_FORMS)
_INFLECTED_GLOSSES = _inflected_parts(_INFLECT_BOTH, _INFLECT_GLOSS)
_INFLECTED_HAN = _inflected_parts(_INFLECT_BOTH, _INFLECT_KANJI)


# Nouns with reviewed readings. The two suffix lists refer to ordinary
# kanji and ordinary glosses respectively. Empty lists leave those rules
# intact. A literal grammatical ending (in particular -on) is not a root.
_NOUN_PARADIGMS = {
    'arab': (('arab',), 'on oj ojn', ''),
    'pasport': (('pasport',), 'ojn', 'ojn'),
    'salat': (('salat',), 'ojn', ''),
    'gotik': (('gotik',), 'ojn', ''),
    'solidar': (('solidar',), '', 'ojn'),
    'grek': (('grek',), 'on', ''),
    'direktor': (('direktor',), '', 'ojn'),
    'opozici': (('opozici',), 'on oj ojn', 'on oj ojn'),
    'interez': (('interez',), '', 'ojn'),
    'decembr': (('decembr',), 'ojn', 'ojn'),
    'tereftalat': (('tereftalat',), 'on oj ojn', 'on oj ojn'),
    'realism': (('real', 'ism'), 'ojn', 'ojn'),
    'laborad': (('labor', 'ad'), 'ojn', 'ojn'),
    'teatraĵet': (('teatr', 'aĵ', 'et'), 'on', 'on'),
    'subir': (('sub', 'ir'), 'ojn', 'ojn'),
    'alfrontad': (('al', 'front', 'ad'), '', 'on'),
    'etulin': (('et', 'ul', 'in'), 'on oj ojn', 'on oj ojn'),
    'klasan': (('klas', 'an'), 'o on oj ojn', ''),
    'ripozej': (('ripoz', 'ej'), 'ojn', 'ojn'),
    'ekzekutad': (('ekzekut', 'ad'), '', 'on'),
    'spicist': (('spic', 'ist'), 'on', 'on'),
    'supervivad': (('super', 'viv', 'ad'), '', 'on'),
    # Retain the established medical and chemical analyses in ordinary
    # inflections. An explicit whole stem has its own dictionary reading.
    'meningit': (('meningit',), '', ''),
    'nitrat': (('nitrat',), '', ''),
}
_NOUN_MARKED = {
    stem + suffix: stem for stem in _NOUN_PARADIGMS
    for suffix in ('', 'o', 'on', 'oj', 'ojn')
}
# Ordinary words only. Never override an explicit boundary based on a
# generated plural. In particular, keep the deliberate arog/ant/aĵ reading.
_NOUN_PARADIGMS.update({
    'agmanier': (('ag', 'manier'), 'ojn', 'ojn'),
    'akuzant': (('akuz', 'ant'), 'ojn', 'on oj ojn'),
    'alikonstruad': (('ali', 'konstru', 'ad'), '', 'on'),
    'anarkist': (('anark', 'ist'), 'ojn', 'ojn'),
    'aplikad': (('aplik', 'ad'), 'ojn', 'on oj ojn'),
    'aseptik': (('aseptik',), 'on oj ojn', ''),
    'atomism': (('atom', 'ism'), 'on oj ojn', 'on oj ojn'),
    'aĉetumad': (('aĉet', 'um', 'ad'), '', 'on oj ojn'),
    'aŭtorin': (('aŭtor', 'in'), '', 'ojn'),
    'barok': (('barok',), 'ojn', ''),
    'biciklad': (('bicikl', 'ad'), '', 'on oj ojn'),
    'brigadan': (('brigad', 'an'), 'oj ojn', 'on oj ojn'),
    'diskriminaciad': (('diskriminaci', 'ad'), '', 'on'),
    'eljapanigad': (('el', 'japan', 'ig', 'ad'), '', 'on'),
    'etnolog': (('etno', 'log'), 'ojn', 'o on oj ojn'),
    'filmdirektor': (('film', 'direktor'), '', 'ojn'),
    'frandaĵ': (('frand', 'aĵ'), 'on oj ojn', 'on oj ojn'),
    'granddukuj': (('grand', 'duk', 'uj'), 'on', 'o on oj ojn'),
    'gvidist': (('gvid', 'ist'), 'ojn', 'ojn'),
    'helpad': (('help', 'ad'), 'ojn', 'ojn'),
    'helpint': (('help', 'int'), 'ojn', 'ojn'),
    'informad': (('inform', 'ad'), 'ojn', 'ojn'),
    'interagad': (('inter', 'ag', 'ad'), '', 'on'),
    'inventaĵ': (('invent', 'aĵ'), 'ojn', 'ojn'),
    'klaŭstr': (('klaŭstr',), '', 'ojn'),
    'kokinej': (('kok', 'in', 'ej'), 'ojn', 'ojn'),
    'konservil': (('konserv', 'il'), 'on oj ojn', 'on oj ojn'),
    'kontaktad': (('kontakt', 'ad'), '', 'on'),
    'krokodilad': (('krokodil', 'ad'), '', 'o on oj ojn'),
    'laboreg': (('labor', 'eg'), '', 'on'),
    'laborferiad': (('labor', 'feri', 'ad'), 'on oj ojn', 'on oj ojn'),
    'maldikulet': (('mal', 'dik', 'ul', 'et'), 'on', 'on'),
    'malutil': (('mal', 'util'), 'ojn', 'ojn'),
    'mastrad': (('mastr', 'ad'), 'ojn', 'ojn'),
    'oksidad': (('oksid', 'ad'), 'ojn', 'on oj ojn'),
    'plibonigad': (('pli', 'bon', 'ig', 'ad'), '', 'on'),
    'prenad': (('pren', 'ad'), 'ojn', 'ojn'),
    'radioeter': (('radio', 'eter'), 'on oj ojn', 'on oj ojn'),
    'raportad': (('raport', 'ad'), 'ojn', 'ojn'),
    'samkluban': (('sam', 'klub', 'an'), 'oj ojn', 'on oj ojn'),
    'samlokan': (('sam', 'lok', 'an'), 'on oj ojn', 'on oj ojn'),
    'selekt': (('selekt',), 'on', 'on'),
    'senhav': (('sen', 'hav'), 'on', 'on'),
    'severec': (('sever', 'ec'), 'ojn', 'ojn'),
    'singapuran': (('singapur', 'an'), 'oj ojn', 'on oj ojn'),
    'sinmortig': (('sin', 'mort', 'ig'), 'ojn', ''),
    'sinprezent': (('sin', 'prezent'), 'ojn', ''),
    'taksant': (('taks', 'ant'), '', 'ojn'),
    'tegmentet': (('tegment', 'et'), 'on', 'on'),
    'telefonint': (('telefon', 'int'), 'on oj ojn', ''),
    'tibetolog': (('tibetolog',), '', 'on oj ojn'),
    'trair': (('tra', 'ir'), 'ojn', 'ojn'),
    'transportad': (('trans', 'port', 'ad'), 'on', 'on'),
    'urologi': (('uro', 'logi'), '', 'ojn'),
    'venig': (('ven', 'ig'), 'on oj ojn', 'on oj ojn'),
    'verkant': (('verk', 'ant'), 'ojn', ''),
    'vorem': (('vor', 'em'), 'ojn', 'ojn'),
    'ĉefurban': (('ĉef', 'urb', 'an'), 'oj ojn', 'on oj ojn'),
    'ĉevalet': (('ĉeval', 'et'), 'ojn', 'ojn'),
    'ĉiĉeronad': (('ĉiĉeron', 'ad'), '', 'on'),
    'ŝparkont': (('ŝpar', 'kont'), '', 'ojn'),
})
# The glosses group these differently. Preserve connecting o and the
# reflexive accusative n, and keep the existing tele + fon identifiers.
_NOUN_HAN_PARTS = {
    'etnolog': ('etn', 'o', 'log'),
    'sinmortig': ('si', 'n', 'mort', 'ig'),
    'sinprezent': ('si', 'n', 'prezent'),
    'telefonint': ('tele', 'fon', 'int'),
}
# These particular forms can otherwise split as bir + gajn,
# ka + memor or gi + bon. Restrict the fallback to complete words.
_NOUN_PARADIGMS.update({
    'birg': (('birg',), 'ajn', 'ajn'),
    'kamemor': (('kamemor',), 'ojn', 'ojn'),
    # Match the fruit before raviol in unmarked oblique and plural forms.
    'graviol': (('graviol',), 'on oj ojn', 'on oj ojn'),
    # Prevent me + lampir (firefly) for the plural accusative of melampiro.
    'melampir': (('melampir',), 'ojn', 'ojn'),
    'gibon': (('gibon',), 'an aj ajn en', 'an aj ajn en'),
})
_NOUN_ORDINARY = {
    stem + ending: stem
    for stem, (_, kanji, glosses) in _NOUN_PARADIGMS.items()
    for ending in (kanji + ' ' + glosses).split()
}
# Whole local inputs only. Do not infer local readings for the rest
# of the ordinary-only paradigms or override an explicit internal cut.
_MARKED_REVIEWED = {
    stem + ending: stem for stem in ('transportad', 'maldikulet')
    for ending in ('', 'o', 'on', 'oj', 'ojn')
}
_MARKED_REVIEWED.update({'selekton': 'selekt', 'senhavon': 'senhav'})
_NOUN_MARKED.update(_MARKED_REVIEWED)
# Approved local noun endings. Protect final -on from the independent
# fraction root and -ad-on from unrelated local readings such as Adon.
# A full noun is distinct from @stem@@suffix@ and an embedded substring.
_LOCAL_NOUN_ENDINGS = {
    'on': (
        'akuzant alikonstruad aplikad arogantaĵ aseptik atomism aĉetumad '
        'biciklad brigadan diskriminaciad eljapanigad frandaĵ granddukuj '
        'interagad konservil kontaktad krokodilad laboreg laborferiad '
        'oksidad plibonigad radioeter samkluban samlokan singapuran '
        'tegmentet telefonint tibetolog venig ĉefurban ĉiĉeronad'
    ).split(),
    'oj': 'aseptik radioeter samlokan singapuran telefonint tibetolog venig ĉefurban'.split(),
    'ojn': (
        'anarkist aplikad aseptik barok biciklad etnolog helpad informad '
        'kokinej laborferiad mastrad oksidad prenad radioeter raportad '
        'samlokan singapuran sinmortig sinprezent taksant telefonint '
        'tibetolog trair urologi venig verkant vorem ĉefurban ŝparkont'
    ).split(),
}
_NOUN_MARKED.update({stem + end: stem for end, stems in _LOCAL_NOUN_ENDINGS.items()
                     for stem in stems})
# Also accept an isolated lexical stem before its own noun ending.
_NOUN_MARKED.update({stem: stem for stem in ('aseptik', 'barok', 'tibetolog')})
# Only these complete accusatives have also been reviewed as the final
# element of a hyphenated word. Leave the head and hyphen to their own rules.
_REVIEWED_NOUN_TAILS = frozenset(('selekton', 'senhavon', 'maldikuleton', 'transportadon'))
# At punctuation keep the complete item; never consume the separators.
_DELIMITED_ACCUSATIVES = frozenset(('maldikuleton', 'transportadon'))
_SAM_CLASSMATE = re.compile(r"(?<![\w@%-])(sam-klasanoj?n?)(?![\w@%-])", re.I)
_NOUN_LATIN = frozenset(('arab', 'grek', 'salat', 'gotik', 'tereftalat',
                         'barok', 'aseptik', 'radioeter'))
_NOUN_NOTES = {
    ('aseptik', 'aseptik'): '[医]無菌の',
    ('agmanier', 'ag'): '行動',
    ('akuzant', 'akuz'): '告発する',
    ('alikonstruad', 'ad'): '継続',
    ('alikonstruad', 'ali'): 'ほかの',
    ('alikonstruad', 'konstru'): '建造する',
    ('aplikad', 'aplik'): '応用する',
    ('aŭtorin', 'aŭtor'): '著者',
    ('brigadan', 'brigad'): '旅団',
    ('diskriminaciad', 'ad'): '継続',
    ('eljapanigad', 'ad'): '継続',
    ('etnolog', 'etno'): '民族',
    ('etnolog', 'log'): '学者',
    ('frandaĵ', 'frand'): '美味として楽しむ',
    ('granddukuj', 'uj'): '国',
    ('gvidist', 'gvid'): '案内する',
    ('informad', 'inform'): '通報する',
    ('interagad', 'ad'): '継続',
    ('interagad', 'ag'): '行動',
    ('interagad', 'inter'): '間に',
    ('inventaĵ', 'invent'): '発明する',
    ('konservil', 'konserv'): '保存する',
    ('kontaktad', 'ad'): '継続',
    ('krokodilad', 'ad'): '継続',
    ('krokodilad', 'krokodil'): '他言語で話す',
    ('maldikulet', 'dik'): '厚い',
    ('oksidad', 'oksid'): '酸化物',
    ('plibonigad', 'ad'): '継続',
    ('prenad', 'pren'): '手に取る',
    ('radioeter', 'eter'): '電波',
    ('radioeter', 'radio'): 'ラジオ',
    ('raportad', 'raport'): '報告する',
    ('senhav', 'hav'): '持つ',
    ('senhav', 'sen'): 'なしで',
    ('taksant', 'taks'): '評価する',
    ('tibetolog', 'tibetolog'): 'チベット学者',
    ('transportad', 'ad'): '継続',
    ('transportad', 'port'): '持っている',
    ('transportad', 'trans'): '向こうに',
    ('ĉefurban', 'urb'): '都市',
    ('ĉevalet', 'ĉeval'): 'ウマ',
    ('ĉiĉeronad', 'ad'): '継続',
    ('ŝparkont', 'kont'): '勘定口座',
    ('ŝparkont', 'ŝpar'): '節約する',
    ('alfrontad', 'ad'): '継続',
    ('alfrontad', 'al'): '方へ',
    ('ekzekutad', 'ad'): '継続',
    ('ekzekutad', 'ekzekut'): '処刑する',
    ('meningit', 'meningit'): '[医]髄膜炎',
    ('nitrat', 'nitrat'): '硝酸塩',
    ('opozici', 'opozici'): '反対',
    ('subir', 'sub'): '下に',
    ('supervivad', 'ad'): '継続',
    ('supervivad', 'super'): '上方に',
    ('supervivad', 'viv'): '生きる',
    ('tereftalat', 'tereftalat'): 'テレフタレート',
}


def _render_nouns(targets, local_rules, format_type, marked=False):
    """Render only exact reviewed tokens. Keep each root's original case."""
    gloss = format_type == 'HTML格式_Ruby文字_大小调整'
    if not targets or not (gloss or '汉字替换' in format_type
                           or format_type == '替换后文字列のみ(仅)保留(简单替换)'):
        return {}
    def parts_for(stem):
        if marked and stem == 'transport':
            return ('trans', 'port')
        if marked and not gloss and stem == 'tibetolog':
            return ('tibet', 'o', 'log')
        if marked and stem == 'arogantaĵ':
            return ('arogant', 'aĵ')  # keep the deliberate local reading
        if not gloss and stem in _NOUN_HAN_PARTS:
            return _NOUN_HAN_PARTS[stem]
        return _NOUN_PARADIGMS[stem][0]

    need = {p for stem in targets.values() for p in parts_for(stem)}
    atoms = {k: v for k, v, _ in local_rules if k.lower() in need}
    result = {}
    for word, stem in targets.items():
        parts = parts_for(stem)
        chunks = []
        offset = 0
        for root in parts:
            part = word[offset:offset + len(root)]
            offset += len(root)
            # Local readings are preferred for explicit markers. Do not
            # reinterpret the isolated endings -it and -at as participles.
            note = _NOUN_NOTES.get((stem, root)) if gloss else None
            if note and (not marked or stem in ('meningit', 'nitrat', 'tereftalat',
                                                'aseptik', 'tibetolog', 'etnolog', 'radioeter')
                         or (stem, root) in (('granddukuj', 'uj'), ('krokodilad', 'krokodil'))):
                formatter, widths = _brief_ruby_formatter()
                chunks.append(formatter(part, note, format_type, widths))
            elif not gloss and (stem in _NOUN_LATIN or root in ('o', 'n', 'singapur')
                                or (marked and root in ('tibet', 'japan'))):
                chunks.append(part)
            elif marked and not gloss and stem == 'tibetolog' and root == 'log':
                # Preserve the approved tibet + o + log, not the verb log.
                formatter, widths = _brief_ruby_formatter()
                chunks.append(formatter(part, '学家', format_type, widths))
            elif not gloss and stem == 'telefonint' and root == 'fon':
                # Telephone uses sound, not the general background sense.
                formatter, widths = _brief_ruby_formatter()
                chunks.append(formatter(part, '声ᶠᴼ', format_type, widths))
            elif part in atoms:
                chunks.append(atoms[part])
            else:
                break
        else:
            result[word] = ''.join(chunks) + word[offset:]
    return result


def _marked_paradigm_readings(text, matches, local_rules, format_type):
    # Only an entire marked noun or its complete stem. Explicit internal
    # boundaries and embedded substrings remain under the user's control.
    chosen = {}
    for match in matches:
        word = match[1]
        stem = _NOUN_MARKED.get(word.lower())
        # Preserve the existing whole-root Han ruby. Only the gloss
        # mistook ur for a bison or the ending of anarkist for to.
        if stem in ('urologi', 'anarkist') and format_type != 'HTML格式_Ruby文字_大小调整':
            continue
        if stem is None or not (word.islower() or word.istitle() or word.isupper()):
            continue
        left = text[match.start()-1:match.start()] if match.start() else ''
        tail = text[match.end():match.end()+5]
        reviewed = word.lower() in _MARKED_REVIEWED
        if _JOINED_ROOT.match(left) and not (reviewed and left in ('-', '_')):
            continue
        if (_JOINED_ROOT.match(tail) and not (reviewed and tail[0] in ('-', '_'))
                and not (len(word) == len(stem) and _MARKED_NOUN_END.match(tail))):
            continue
        chosen[match.start()] = (word, stem)
    values = _render_nouns(dict(chosen.values()), local_rules, format_type, marked=True)
    return {pos: values[w] for pos, (w, _) in chosen.items() if w in values}


# Only join explicit cuts whose meaning is established by the whole noun.
# Require the original marker parser to recognise each part. In particular
# @sin@, @log@ and an explicitly selected @on@ keep their own readings.
_LOCAL_CUT_NOUN = re.compile(
    r"(?<![\w@%’'‐‑-])("
    r"(?:@el@@japan@@ig@@ad@|@etno@@log@|@radio@@eter@|@singapur@@an@|"
    r"@sin@@mort@@ig@|@sin@@prezent@|@trans@@port@ad|@transport@ad)"
    r"oj?n?|@transportado@(?:n|jn?)|(?:@trans@@port@|@transport@)@adoj?n?@)(?![\w@%’'‐‑-])", re.I)
# Known complete words only. The local dictionary otherwise leaves an
# isolated initial (e.g. b + elan), causing a spurious second-pass
# correction of *other* occurrences outside the @ span.
_LOCAL_INFLECTED = {
    'venu': (('ven',), 'u'),
    'ŝin': (('ŝi',), 'n'),
    'tion': (('tio',), 'n'),
    'malfermita': (('mal', 'ferm', 'it'), 'a'),
    'ridemaj': (('rid', 'em'), 'aj'),
    'pacigas': (('pac', 'ig'), 'as'),
    'belan': (('bel',), 'an'),
    'malbelan': (('mal', 'bel'), 'an'),
    'falintan': (('fal', 'int'), 'an'),
    'plian': (('pli',), 'an'),
    'manon': (('man',), 'on'),
    'rizon': (('riz',), 'on'),
    'vidis': (('vid',), 'is'),
    'vidus': (('vid',), 'us'),
}
# Bare tion is tio + n. With an additional nominal or adjectival
# ending it is the chemical stem. Never infer either inside a longer root.
_TION_WORD = re.compile(r"(?<![\w@%’'‐‑-])(tion(?:[ao]j?n?|en?)?)(?![\w@%’'‐‑-])", re.I)
# Independent stems must not be split into naft + ale/ali/en. The
# learner reading of naftol uses naft followed by literal chemical ol.
_NAFT_STEMS = ('naftalen', 'naftalin', 'naftali', 'naften', 'naftol')
_CHEMICAL_INFLECTION = re.compile(
    r"(tion|naftil|naft(?!en$)|" + '|'.join(_NAFT_STEMS) + r")([ao]j?n?|en?)", re.I)
# Plain naften is an independent stem. Preserve an explicit @naft@en cut.
for _stem in ('naft',) + _NAFT_STEMS:
    for _ending in ('', 'o', 'on', 'oj', 'ojn', 'a', 'an', 'aj', 'ajn', 'e', 'en'):
        _LOCAL_INFLECTED[_stem + _ending] = ((_stem,), _ending)
for _stem in ('tion', 'naftil'):
    for _ending in ('o', 'on', 'oj', 'ojn', 'a', 'an', 'aj', 'ajn', 'e', 'en'):
        _LOCAL_INFLECTED[_stem + _ending] = ((_stem,), _ending)
for _prefix in ('re', 'antaŭ', 'antaŭ-'):
    for _ending in ('', 'i', 'as', 'is', 'os', 'us', 'u'):
        _LOCAL_INFLECTED[_prefix + 'vid' + _ending] = (
            (_prefix.rstrip('-'), 'vid'), _ending)
_LOCAL_PHRASE_NOUN = re.compile(
    r"(?<![\w@%’'‐‑-])(?:transport(?:ad)?(?:oj?n?)?|maldikulet(?:oj?n?)?|"
    r"selekton|senhavon|" + '|'.join(map(re.escape, _LOCAL_INFLECTED)) +
    r")(?![\w@%’'‐‑-])", re.I)
_LOCAL_VID_PREFIX = re.compile(r"(?<![\w@%’'‐‑-])(?:antaŭ-|@(?:re|antaŭ)@)$", re.I)


def _render_local_inflections(words, local_rules, format_type):
    # Keep the app's own atoms and original case. In particular, an/on
    # here are endings, not the independent roots for a member/fraction.
    if not words:
        return {}
    annotated = format_type == 'HTML格式_Ruby文字_大小调整'
    tenses = ('as', 'is', 'os', 'us')
    needed = {part for word in words for part in _LOCAL_INFLECTED[word.lower()][0]}
    atoms = {k: v for k, v, _ in local_rules
             if k.lower() in needed or (annotated and k.lower() in tenses)}
    # Use each language's existing notes. In Han output tion has no
    # assignment, whereas naftil has a reviewed entry, distinct from
    # explicitly asking for naft + il (the instrument suffix).
    if not annotated and 'naftil' in needed:
        labels, widths = _explicit_canonical_assignment_data({'naftil'})
        label = labels['naftil']
        if '汉字替换' in format_type:
            from esp_replacement_json_make_module import output_format
            for stem in ('naftil', 'Naftil', 'NAFTIL'):
                atoms[stem] = output_format(stem, label, format_type, widths)
        elif format_type == '替换后文字列のみ(仅)保留(简单替换)':
            atoms.update(dict.fromkeys(('naftil', 'Naftil', 'NAFTIL'), label))
    if not annotated and 'naftol' in needed:
        atoms.update({k: v for k, v, _ in local_rules if k.lower() == 'naft'})
        for stem in ('naftol', 'Naftol', 'NAFTOL'):
            if stem[:4] in atoms:
                atoms[stem] = atoms[stem[:4]] + stem[4:]
    if not annotated:
        for root in needed.intersection(_NAFT_STEMS) - {'naftol'}:
            for stem in (root, root.capitalize(), root.upper()):
                atoms[stem] = stem
    if not annotated and 'tion' in needed:
        for stem in ('tion', 'Tion', 'TION'):
            atoms[stem] = stem
    result = {}
    for word in words:
        roots, ending = _LOCAL_INFLECTED[word.lower()]
        out = []
        pos = 0
        for part in roots:
            if word[pos] == '-':
                out.append('-')
                pos += 1
            key = word[pos:pos + len(part)]
            if key not in atoms:
                break
            out.append(atoms[key])
            pos += len(part)
        else:
            tail = word[pos:]
            if annotated and ending in tenses:
                fallback = atoms.get(ending)
                if not fallback:
                    continue
                tail = atoms.get(tail, fallback.replace(
                    '>' + ending + '<rt', '>' + tail + '<rt', 1))
            result[word] = ''.join(out) + tail
    return result


def _local_noun_context(text, matches, overrides, local_rules, format_type, render):
    """Use existing local atoms in reviewed contexts; keep every other span."""
    spans = {m.span() for m in matches if m.start() not in overrides}
    targets, groups, phrases = {}, [], []
    inflected = set()
    chemical_cuts = []
    for m in _LOCAL_CUT_NOUN.finditer(text):
        parts = [p.span() for p in AT_PATTERN.finditer(text, *m.span())]
        word = m[1].replace('@', '')
        if (word.isascii() and all(p in spans for p in parts) and
                (word.islower() or word.istitle() or word.isupper())):
            targets[word] = re.sub('oj?n?$', '', word.lower())
            groups.append((m, parts, word))
    for mark in matches:
        if mark.span() not in spans:
            continue
        payload = text[mark.start(1):mark.end(1)]
        if '\0' in payload:
            continue
        # @tion@ and @tion@o can occur in the same input. Only override
        # this particular span, leaving any external letters untouched.
        if payload.lower().startswith(('tion', 'naft')) and not (
                mark.start() and _JOINED_ROOT.match(text[mark.start()-1])):
            tail = re.match(r"(?:[ao]j?n?|en?|jn?|n)(?![\w@%'’‐‑-])",
                            text[mark.end():mark.end()+4], re.I)
            if re.match(r"@o@(?![\w@%’'‐‑-])", text[mark.end():mark.end()+4], re.I):
                # @tion@@o@ is also an explicit cut after the chemical stem.
                tail = text[mark.end()+1]
            if tail:
                whole = payload + tail[0]
                mo = _CHEMICAL_INFLECTION.fullmatch(whole)
                if mo and len(payload) >= len(mo[1]) and (
                        mo[1].islower() or mo[1].istitle() or mo[1].isupper()):
                    inflected.add(whole)
                    chemical_cuts.append((mark.start(), whole, tail[0]))
                    continue
        hits = []
        for m in _LOCAL_PHRASE_NOUN.finditer(payload):
            word = m[0]
            key = word.lower()
            if not (word.islower() or word.istitle() or word.isupper()):
                continue
            if not word.isascii() and key not in _LOCAL_INFLECTED:
                continue
            if word == 'Manon':
                # A name.
                continue
            # Permit a marked verb after the exact prefix, not a generic
            # suffix search in longer words or across explicit cuts.
            if key in ('revid', 'antaŭvid', 'antaŭ-vid'):
                # A cut before a verb ending, e.g. @revid@is.
                if (payload != word or (mark.start() and _JOINED_ROOT.match(text[mark.start()-1]))
                        or not re.match(r"(?:i|as|is|os|us|u)(?![\w@%’'‐‑-])",
                                        text[mark.end():mark.end()+3], re.I)):
                    continue
            elif key != 'transport':
                if m.end() == len(payload) and _JOINED_ROOT.match(text, mark.end()):
                    continue
                if not m.start() and mark.start() and _JOINED_ROOT.match(text[mark.start()-1]):
                    # An explicitly marked word can follow a paragraph number.
                    numbered = (word == payload and key == 'tion' and
                                text[mark.start()-1].isdecimal())
                    if not numbered and (key not in ('vidis', 'vidus') or not _LOCAL_VID_PREFIX.search(
                            text, max(0, mark.start()-12), mark.start())):
                        continue
            if key in _LOCAL_INFLECTED:
                inflected.add(word)
            else:
                targets[word] = re.sub('oj?n?$', '', key)
            hits.append(m)
        if hits:
            phrases.append((mark.start(), payload, hits))
    values = _render_nouns(targets, local_rules, format_type, marked=True)
    values.update(_render_local_inflections(inflected, local_rules, format_type))
    for pos, whole, tail in chemical_cuts:
        if whole in values and values[whole].endswith(tail):
            overrides[pos] = values[whole][:-len(tail)]
    removed, joined = set(), []
    for mark, parts, word in groups:
        if word in values:
            removed.update(parts)
            joined.append(mark)
            overrides[mark.start()] = values[word]
    for pos, payload, hits in phrases:
        if pos in overrides or not all(m[0] in values for m in hits):
            continue
        if len(hits) == 1 and hits[0][0] == payload:
            overrides[pos] = values[payload]
            continue
        # Apply the local dictionary once to the untouched surroundings.
        # The mask has no letters and cannot be supplied by this payload.
        pieces, end = [], 0
        for m in hits:
            pieces.append(payload[end:m.start()])
            end = m.end()
        pieces.append(payload[end:])
        chunks = render('\0'.join(pieces)).split('\0')
        if len(chunks) == len(pieces):
            overrides[pos] = chunks[0] + ''.join(
                values[m[0]] + suffix for m, suffix in zip(hits, chunks[1:]))
    if joined:
        matches = [m for m in matches if m.span() not in removed] + joined
        matches.sort(key=lambda m: m.start())
    return matches


# Only whole, unmarked words. Keep an isolated polo, the sport poloo and
# every marked reading intact. A word may have two readings in one line.
_KYOTO_SENSE_WORD = re.compile(
    r"(?<![\w@%'’])"
    r"(pol(?:oj?n?)|premi|jukata|boro|popo|mino|ĝiro|ĝiri|ĉelo)"
    r"(?![\w@%'’])", re.I)
_KYOTO_SENSES = {
    "navigation": "航海",
    "boron": "ホウ素",
    "music": "ポップス",
    "mine": "地雷・機雷",
    "transfer": "振込",
    "remit": "振り込む",
    "room": "個室",
    "cell": "加圧セル"
}


# Corrections for complete ordinary words only. Do not change the entries
# for reen, uj, cikl, or any isolated root. The @ and % regions have
# already been captured. A second copy of the same word may differ.
_READING_PARTS = {
    'hemolizin': ((9, '溶血素', ''),),
    'vaginism': ((8, '膣けいれん', ''),),
    'mikrostruktur': ((5, '微細な', '微'), (8, '構造', '构')),
    'deekster': ((2, '～から', '从'), (6, '~の外で', '外ᴱ')),
    'iuspec': ((2, 'ある', '某u'), (4, '種類', '种ˢᴾ')),
    'reenir': ((2, '', '再'), (2, '', '内'), (2, '', '往')),
    'taoism': ((3, '', '道ᵀ'), (3, '', '主义')),
    'motorcikl': ((5, '原動機', ''), (4, '車両', '')),
    'ĥinuj': ((3, '中国人', ''), (2, '国', '')),
    'katalunlingvuj': ((7, 'カタルーニャ', ''), (5, '言語', ''), (2, '圏', '')),
}
_READING_NOTES = {
    "agency": "機関",
    "journal": "機関誌",
    "pen": "ペン",
    "shop": "商店",
    "channel": "チャンネル",
    "rice": "米・ご飯",
    "version": "版"
}
# Complete adjectival accusatives only. Use the ordinary nominative
# split, keeping the final an / ajn outside of the ruby.
_ADJECTIVE_NOTES = {
    "cinar": ((5, "チョウセンアザミ", ""),),
    "fibrom": ((4, "繊維", ""), (2, "腫", "")),
    "lipom": ((5, "脂肪腫", ""),),
    "miom": ((4, "筋腫", ""),),
    "ostom": ((5, "骨腫", ""),),
}
_ADJECTIVE_SYMBOLS = {
    "cinar": ((5, "", "菊ᶜᴵ"),),
    "fibrom": ((4, "", "纤"), (2, "", "瘤ᴼᴹ")),
    "lipom": ((3, "", "脂ᴸᴵ"), (2, "", "瘤ᴼᴹ")),
    "miom": ((2, "", "肌"), (2, "", "瘤ᴼᴹ")),
}
_READING_COMPOUND = re.compile(
    r"(?<![\w@%'’‐‑-])((mikrostruktur|taoism|motorcikl|ĥinuj|katalunlingvuj)oj?n?"
    r"|(deekster|iuspec)aj?n?|(reenir)(?:i|[aiou]s|u|oj?n?)"
    r"|(hemolizin|vaginism)(?:[oa]j?n?|en?)|(fibrom|lipom|cinar)ajn|(miom)aj?n|(ostom)an)(?![\w@%'’‐‑-])", re.I)
_READING_CONTEXT = re.compile(
    r"(?<![\w@%'’])((organ|magazen|plum|kanal|riz|versi)([oa]j?n?|en?))(?![\w@%'’‐‑-])", re.I)


def _reading_hint(stem, left, right):
    """Use positive cues for an alternate sense, in the same sentence only."""
    def before(pattern):
        return re.search(pattern + r"[ \t]*\Z", left, re.I)

    def after(pattern):
        return re.match(r"[ \t]*" + pattern, right, re.I)

    if stem == 'organ':
        if before(r"\b(?:administraj?|gvidaj?)n?"):
            return 'agency'
        if (before(r"\b(?:eldon(?:as|is|os|us|i|u)|redakt(?:as|is|os|ante|i))"
                   r"(?:\s+(?:\w+an|la)){0,2}")
                or before(r"\bmonataj?n?(?:\s+oficialan?)?")
                or before(r"\b(?:numerojn?|numeron?)\s+de\s+(?:la\s+)?")
                or (after(r'de\s+(?:JEI|TEJO|KLEG|UEA)\b') and
                    (before(r'\bsur\s+la') or re.search(r'["«“]|\bn-ro\b', right, re.I)))
                or (after(r'["«“]') and
                    re.search(r'\b(?:subtitol\w*|artikolo\w*|publikiĝ\w*)\b', right, re.I))
                or (after(r'(?:por|de)\s+(?:la\s+)?(?:\w+\s+){0,2}(?:organizoj|ligoj)\b')
                    and re.search(r'\b(?:monata\w*|eldon\w*|organo\s+de\s+\w+)\b', left, re.I))
                or (after(r'de\b.{0,35}\basocio\b')
                    and (re.search(r'\b(?:jarkolekto\w*|numero\w*)\b', left, re.I)
                         or re.search(r'\bn-ro\b', right, re.I)))):
            return 'journal'
    elif stem == 'kanal':
        if (before(r'\b(?:video|jutub[oa]?|youtube|bilibili|televid[oa]?)[‐‑-]?')
                or before(r'\b(?:paganta\s+)?membro\s+de\s+(?:tiu|la)')
                and re.search(r'\b(?:vid[io]\w*|film\w*)\b', right, re.I)
                or re.search(r'\b(?:jutubo|youtube|bilibili)\b', left, re.I)
                and after(r'(?:komence\s+)?(?:cel\w*|publikig\w*|elsend\w*)\b')
                or after(r'(?:entute\s+)?ricev\w*\b.{0,35}\bspektojn?\b')):
            return 'channel'
    elif stem == 'plum':
        if (before(r'\b(?:papero[nj]*\s+kaj|krajone,?\s+jen)')
                or after(r'(?:,\s*krajono|skribo|al\s+plumingo|por\s+(?:skribi|verki))\b')
                or after(r'(?:\(vorto\)\s+)?estas\s+pli\s+forta\s+ol\s+(?:la\s+)?glavo\b')
                or after(r'en\s+\w+\s+manon\s+por\s+(?:skribi|verki)\b')
                or before(r'\birigi\s+la') and after(r'sur\b.{0,28}\bpapero\w*\b')
                or before(r'\bskrib(?:i|as|is|os|us|u|ante)\s+per(?:\s+la)?')):
            return 'pen'
    elif stem == 'magazen':
        if (after(r',\s*kiu\s+vendas\b')
                or after(r'(?:(?:\w+\s+){0,5}montro[‐‑-]?fenestr\w*|'
                         r'plen\w*\s+je\s+(?:\w+\s+)?aĉetantoj|,\s*["»”]?\s*la\s+fruktisto)\b')
                or before(r'\b(?:aĉet(?:as|is|os|i|u)|butikum\w*)\s+en\s+(?:la|tiu)')):
            return 'shop'
    elif stem == 'riz':
        if (before(r'\b(?:\w*kuir|\w*varmig|prepar|manĝ)(?:i|as|is|os|us|u|ante)'
                   r'(?:\s+(?:la|tiun|tiujn))?')
                or before(r'\bbazaj\s+manĝoj\s+kiel')
                or after(r'(?:kiel\s+bazmanĝaĵo|(?:estis|estas|estos)\s+preparita|revarmigita[nj]*)\b')
                or before(r'\bmanĝi\s+[\d ]+\s*kilogramojn?\s+da')
                or before(r'\bpreni\s+la') and re.search(r'\bpoton?\b', right, re.I)):
            return 'rice'
    elif stem == 'versi':
        if after(r'de\s+(?:la\s+)?(?:okazaĵo|evento|historio|rakonto|legendo)\w*\b'):
            return None
        if (before(r'\b(?:(?:inter)?ret|(?:\w+)?lingv|esperant|angl|german|franc|pol|japan|ĉin)a[jn]*')
                or after(r'en\s+Esperanto\b')
                or after(r'de\s+(?:la\s+)?(?:Google|ChatGPT|lingvomodelo|tradukilo)\b')
                or before(r'\blaŭvica') and after(r'estis\s+prilaborita\b')):
            return 'version'
    return None


def _reading_spans(text, format_type):
    gloss = format_type == 'HTML格式_Ruby文字_大小调整'
    plain = format_type == '替换后文字列のみ(仅)保留(简单替换)'
    if not gloss and not plain and '汉字替换' not in format_type:
        return {}
    results = {}
    for m in _READING_COMPOUND.finditer(text):
        word = m[1]
        if not (word.islower() or word.istitle() or word.isupper()):
            continue
        adjective = m[6] or m[7] or m[8]
        if adjective:
            parts = (_ADJECTIVE_NOTES if gloss else _ADJECTIVE_SYMBOLS).get(adjective.lower())
            if not parts:  # ostoman already uses the correct kanji.
                continue
        else:
            parts = _READING_PARTS[(m[2] or m[3] or m[4] or m[5]).lower()]
        if not parts[0][1 if gloss else 2]:
            continue
        chunks = []
        start = 0
        for length, note, glyph in parts:
            end = start + length
            if plain:
                chunks.append(glyph)
            else:
                fmt, widths = _brief_ruby_formatter()
                chunks.append(fmt(word[start:end], note if gloss else glyph, format_type, widths))
            start = end
        results[m] = ''.join(chunks) + word[start:]
    if gloss:
        for m in _READING_CONTEXT.finditer(text):
            if not (m[1].islower() or m[1].istitle() or m[1].isupper()):
                continue
            stem = m[2].lower()
            if stem != 'kanal' and m.start() and text[m.start() - 1] in '-‐‑':
                continue
            if m[3].lower()[0] != 'o' and stem not in ('plum', 'magazen'):
                continue
            left = re.split(r'[.!?;\r\n]', text[max(0, m.start() - 120):m.start()])[-1]
            right = re.split(r'[.!?;\r\n]', text[m.end():m.end() + 94], 1)[0]
            note = _READING_NOTES.get(_reading_hint(stem, left, right))
            if note:
                fmt, widths = _brief_ruby_formatter()
                results[m] = fmt(m[2], note, format_type, widths) + m[3]
    return results


# Only whole, unmarked words. Preserve the chemical components pent, okt,
# the sport polo and all ordinary notes that already match the intended sense.
# A whole noun can also be a member of a hyphenated compound.
# Require a letter across each hyphen. Keep the previous boundaries for
# unrelated forms, standalone marks, numeric identifiers and broken joins.
_KYOTO_FORM = re.compile(
    r"(?<![\w@%'’])((?<![‐‑-])(?:pent(?:as|is|os|us|u)?|mio|malnovpola|polinoj|polo|okt|areopologoj?n?|"
    r"(?a:filantrop(?:(?:in(?:et)?|is[mt])(?:[ao]j?n?|en?)|i(?:aj?n?|en?))))"
    r"(?![‐‑-])|(?:(?<![‐‑-])|(?<=[a-zĉĝĥĵŝŭ][‐‑-]))(?a:filantropinoj?n?)"
    r"(?:(?![‐‑-])|(?=[‐‑-][a-zĉĝĥĵŝŭ])))(?![\w@%])", re.I)
_PHILANTHROPY_NOTES = ('愛', '人間', '女性', '小さい')
_KYOTO_AREA_NOTES = ('区域', '集合数', '学者')
_KYOTO_OCTOBER = '１０月'


def _kyoto_form_spans(text, format_type):
    gloss = format_type == 'HTML格式_Ruby文字_大小调整'
    plain = format_type == '替换后文字列のみ(仅)保留(简单替换)'
    if not gloss and not plain and '汉字替换' not in format_type:
        return {}
    results = {}
    for m in _KYOTO_FORM.finditer(text):
        word = m[1]
        key = word.lower()
        if not (word.islower() or word.istitle() or word.isupper()):
            continue
        if gloss and not (key == 'okt' or key.startswith(('areopolog', 'filantropin'))):
            continue
        left = text[max(0, m.start() - 70):m.start()].split('\n')[-1]
        right = text[m.end():m.end() + 45].split('\n')[0]
        if key == 'okt':
            # English-style month/day/year, or "la 12a (~13a) de okt."
            if not (re.match(r'\.?[ \t]+(?:0?[1-9]|[12][0-9]|3[01]),[ \t]+[12]\d{3}\b', right)
                    or (right.startswith('.') and re.search(
                        r'\b(?:0?[1-9]|[12][0-9]|3[01])a(?:[ \t]+\([~–-]?\d{1,2}a\))?[ \t]+de[ \t]+$',
                        left, re.I))):
                continue
            parts = ((3, _KYOTO_OCTOBER if gloss else '十月'),)
        elif key.startswith('areopolog'):
            # Keep are + op + o, and read the specialist as in geo/log/o.
            area, group, specialist = _KYOTO_AREA_NOTES if gloss else ('面ᴬ', '组', '学家')
            parts = ((3, area), (2, group), (1, ''), (3, specialist))
        elif key.startswith('filantrop'):
            # Preserve fil + antrop ('love of people'). In particular,
            # filantrop-in-on does not end in the chemical root non.
            love, people, female, small = _PHILANTHROPY_NOTES if gloss else ('爱ᶠ', '人ᴬ', '女', '小')
            parts = ((3, love), (6, people))
            tail = key[9:]
            if tail.startswith('in'):
                parts += ((2, female),)
                if tail.startswith('inet'):
                    parts += ((2, small),)
            elif tail.startswith(('ism', 'ist')):
                parts += ((3, '主义' if tail.startswith('ism') else '家'),)
        elif key.startswith('pent'):
            if key == 'pent' and not re.match(r"['’][ \t]+nenia\b", right, re.I):
                continue
            parts = ((4, '悔'),)
        elif key == 'mio':
            if not re.search(r'\bĉies[ \t]+unuopa[ \t]+$', left, re.I):
                continue
            parts = ((2, '我'),)
        elif key == 'malnovpola':
            parts = ((3, '反'), (3, '新'))
        elif key == 'polinoj':
            parts = ((3, ''), (2, '女'))
        else:
            # The demonym has no independent hanzi. Keep the quoted name.
            if not (word == 'Polo' and re.search(r'\bnomu[ \t]+min[ \t]+‘$', left, re.I)
                    and right.startswith('’')):
                continue
            results[m] = word
            continue
        chunks, pos = [], 0
        for size, value in parts:
            chunk = word[pos:pos + size]
            if value:
                if plain:
                    chunk = value
                else:
                    fmt, widths = _brief_ruby_formatter()
                    chunk = fmt(chunk, value, format_type, widths)
            chunks.append(chunk)
            pos += size
        results[m] = ''.join(chunks) + word[pos:]
    return results


# Ordinary, unmarked glosses only. Keep the educational kanji splits,
# explicit boundaries, other inflections and the fixed edition unchanged.
_KYOTO_NOTE_WORD = re.compile(
    # Also allow the attested hyphenated adjective post-sendependiĝan.
    r"(?:(?<![\w@%'’‐‑-])|(?<=(?<![\w@%'’‐‑-])post-)(?=sendependiĝan))"
    r"((?a:amorfaj?n?|ateis[mt]oj?n?|esperante|reprezentado|reprezenteblaj)|"
    r"(?a:(?:sporangi|pedagogi)oj?n?)|sendepend(?:a[jn]?|e|ec(?:an?|on?)|iĝ(?:an|is|o))|"
    r"direktivoj|kolektivo|objektivaj?|organiziĝi|kunorganizis|organizanto|recitu)"
    r"(?![\w@%'’‐‑-])", re.I)
# Kontakto 2026:2, p. 11. A pen name and a pun on bezonas occur only
# in the exact heading. Ordinary bizono and marked roots stay independent.
_KYOTO_BYLINE = re.compile(r"(?<![\w@%'’‐‑-])BIZONO[ \t]+BIZONAS[ \t]+VIN!")
_KYOTO_BYLINE_WORD = re.compile(r"(BIZONO|BIZONAS)")
_KYOTO_NOTE_PARTS = {
    **{'pedagogi' + ending: (('pedagogi', '教育学'),)
       for ending in ('o', 'on', 'oj', 'ojn')},
    'bizono': (('bizono', '[筆名]ビゾノ'),),
    'bizonas': (('bizon', '[洒落]必要とする'), ('as', '現在形')),
    **{stem + ending + suffix: ((stem, note),)
       for stem, ending, note in (('amorf', 'a', '無定形の'), ('ateism', 'o', '無神論'),
                                  ('ateist', 'o', '無神論者'))
       for suffix in ('', 'n', 'j', 'jn')},
    'esperante': (('esper', '(を)希望する'), ('ant', '能動;継続')),
    'reprezentado': (('reprezent', '描写する'), ('ad', '継続')),
    'reprezenteblaj': (('reprezent', '表現する'), ('ebl', '可能')),
    **{'sporangi' + ending: (('sporangi', _COMPONENT_GLOSSES['sporangi'][0][1]),)
       for ending in ('o', 'on', 'oj', 'ojn')},
    'direktivoj': (('direktiv', '指令'),),
    'kolektivo': (('kolektiv', '集団'),),
    'kunorganizis': (('kun', '共に'), ('organiz', '主催する'), ('is', '過去形')),
    'objektiva': (('objektiv', '客観的'),),
    'objektivaj': (('objektiv', '客観的'),),
    'organizanto': (('organiz', '主催する'), ('ant', '能動;継続')),
    'organiziĝi': (('organiz', '組織する'), ('iĝ', 'なる')),
    'recitu': (('recit', '暗唱する'),),
    'sendependa': (('sen', 'なしで'), ('depend', '依存する')),
    'sendependaj': (('sen', 'なしで'), ('depend', '依存する')),
    'sendependan': (('sen', 'なしで'), ('depend', '依存する')),
    'sendepende': (('sen', 'なしで'), ('depend', '依存する')),
    'sendependeca': (('sen', 'なしで'), ('depend', '依存する'), ('ec', '性質')),
    'sendependecan': (('sen', 'なしで'), ('depend', '依存する'), ('ec', '性質')),
    'sendependeco': (('sen', 'なしで'), ('depend', '依存する'), ('ec', '性質')),
    'sendependecon': (('sen', 'なしで'), ('depend', '依存する'), ('ec', '性質')),
    'sendependiĝan': (('sen', 'なしで'), ('depend', '依存する'), ('iĝ', 'なる')),
    'sendependiĝis': (('sen', 'なしで'), ('depend', '依存する'), ('iĝ', 'なる'), ('is', '過去形')),
    'sendependiĝo': (('sen', 'なしで'), ('depend', '依存する'), ('iĝ', 'なる')),
}


def _kyoto_note_spans(text, format_type):
    results = {}
    if format_type != 'HTML格式_Ruby文字_大小调整':
        return results
    headings = _KYOTO_BYLINE.finditer(text)
    matches = list(_KYOTO_NOTE_WORD.finditer(text))
    for heading in headings:
        matches.extend(_KYOTO_BYLINE_WORD.finditer(text, heading.start(), heading.end()))
    for mark in matches:
        word = mark[1]
        if not (word.islower() or word.istitle() or word.isupper()):
            continue
        key = word.lower()
        # Disambiguate only within the same clause and occurrence. The
        # language adverb and genuine re+prezent keep the default reading.
        if key == 'esperante':
            left = text[max(0, mark.start() - 48):mark.start()]
            right = text[mark.end():mark.end() + 48]
            if word != 'esperante' or not (
                    (re.search(r',[ \t]+$', left)
                     and re.match(r'[ \t]+(?:malfermi|pacon)\b', right))
                    or (re.search(r'\bfirme[ \t]+$', left, re.I)
                        and re.match(r'[ \t]+helpi\b', right))
                    or (re.search(r'\btion,[ \t]+$', left, re.I)
                        and re.match(r',[ \t]+ke\b', right))):
                continue
        if key == 'reprezentado':
            right = text[mark.end():mark.end() + 80]
            if not re.match(r'[ \t]+de[ \t]+[\w-]+[ \t]+en[ \t]+la[ \t]+'
                            r'(?:esperanta[ \t]+)?gazetaro\b', right, re.I):
                continue
        if key == 'reprezenteblaj':
            left = text[max(0, mark.start() - 48):mark.start()]
            if not re.search(r'\btekstoj[ \t]+estu[ \t]+ĝuste[ \t]+$', left, re.I):
                continue
        if key == 'recitu':
            # A sentence from memory, not a general instruction to cite again.
            left = text[max(0, mark.start() - 64):mark.start()]
            right = text[mark.end():mark.end() + 48]
            if not (re.search(r'\bokulojn[ \t]+kaj[ \t]+$', left, re.I)
                    and re.match(r'[ \t]+unu[ \t]+frazon\b', right, re.I)):
                continue
        fmt, widths = _brief_ruby_formatter()
        pos, chunks = 0, []
        for part, note in _KYOTO_NOTE_PARTS[key]:
            end = pos + len(part)
            chunks.append(fmt(word[pos:end], note, format_type, widths))
            pos = end
        results[mark] = ''.join(chunks) + word[pos:]
    return results


# Spellings stay separate from the reading of these unmarked occurrences.
# A marked re+cit or kred+it remains under the caller's control.
_KYOTO_CARD_OR_READING = re.compile(
    r"(?<![\w@%'’‐‑-])(kreditkartoj?n?|recitas|romanigoj?n?)(?![\w@%'’‐‑-])", re.I)


def _card_and_reading_spans(text, format_type):
    gloss = format_type == 'HTML格式_Ruby文字_大小调整'
    plain = format_type == '替换后文字列のみ(仅)保留(简单替换)'
    if not gloss and not plain and '汉字替换' not in format_type:
        return {}
    spans = {}
    for mark in _KYOTO_CARD_OR_READING.finditer(text):
        word = mark[1]
        if not (word.islower() or word.istitle() or word.isupper()):
            continue
        key = word.lower()
        if key.startswith('kredit'):
            if gloss:
                fmt, widths = _brief_ruby_formatter()
                spans[mark] = (fmt(word[:6], '[商]信用', format_type, widths)
                               + fmt(word[6:10], 'カード', format_type, widths) + word[10:])
        elif key == 'recitas':
            # Keep the ordinary re+cit interpretation outside this recitation.
            if (gloss and re.match(r'[ \t]*:', text[mark.end():mark.end() + 12])
                    and re.search(r'\bmanon sur la bruston kaj[ \t]+$',
                                  text[max(0, mark.start() - 64):mark.start()], re.I)):
                fmt, widths = _brief_ruby_formatter()
                spans[mark] = (fmt(word[:5], '暗唱する', format_type, widths)
                               + fmt(word[5:], '現在形', format_type, widths))
        else:
            # Transcription of Chinese, not turning a work into a novel.
            # Keep roman in Latin script, preserving the existing ig and ending.
            right = text[mark.end():mark.end() + 72]
            if not re.match(r'[ \t]+de[ \t]+la[ \t]+ĉina(?=[ \t]*($|[.,;:!?)\]\r\n])|[ \t]+(?:lingvo|sekvas)\b)', right, re.I):
                continue
            if plain:
                spans[mark] = word[:5] + '使' + word[7:]
            else:
                fmt, widths = _brief_ruby_formatter()
                stem = fmt(word[:5], 'ローマ字', format_type, widths) if gloss else word[:5]
                spans[mark] = (stem + fmt(word[5:7], '化' if gloss else '使',
                                          format_type, widths) + word[7:])
    return spans


def _kyoto_sense_spans(text, format_type):
    gloss = format_type == 'HTML格式_Ruby文字_大小调整'
    plain = format_type == '替换后文字列のみ(仅)保留(简单替换)'
    if not gloss and not plain and '汉字替换' not in format_type:
        return {}
    results = {}
    for m in _KYOTO_SENSE_WORD.finditer(text):
        word = m[1]
        key = word.lower()
        if not (word.islower() or word.istitle() or word.isupper()):
            continue
        if gloss != (key in ('boro', 'popo', 'mino', 'ĝiro', 'ĝiri', 'ĉelo')):
            continue
        left = text[max(0, m.start() - 90):m.start()].split('\n')[-1]
        right = text[m.end():m.end() + 90].split('\n')[0]
        if right.startswith(('-', '‐', '‑')) and key != 'premi':
            continue
        if left.endswith(('-', '‐', '‑')) and key != 'popo':
            continue
        if not gloss:
            if key == 'premi':
                if re.match(r'[-‐‑]ceremonioj?n?\b', right, re.I):
                    if plain:
                        results[m] = '奖'
                    else:
                        fmt, widths = _brief_ruby_formatter()
                        results[m] = fmt(word, '奖', format_type, widths)
            elif key == 'jukata':
                if re.search(r'\bvestaĵojn?\s+kiel\s+$', left, re.I):
                    results[m] = word
            elif word.islower():
                if (re.search(r'\b(?:koninda|infano de|sentas sin|la lasta estas|'
                              r'kontribuon de|gastiganto (?:\w+ ){0,2}por|polinoj amas po)\s+$', left, re.I)
                        or re.search(r'\b(?:[Ll]i|[Ŝŝ]i|[Pp]atro|[Ff]rato|Zamenhof) estas\s+$', left)
                        or re.match(r'\s+vojaĝanta\b', right, re.I)
                        or (key == 'polon' and re.search(r'\bkoncerne la\s+$', left, re.I)
                            and re.match(r'\s+en [A-ZĈĜĤĴŜŬ]\w+\b', right))):
                    results[m] = word
            continue
        sense = None
        if key == 'boro':
            if (re.search(r'\b(?:blua nuanco kaj la|ĉeesto de|kvanto de)\s+$', left, re.I)
                    or re.search(r'\bB\s+$', left) and re.match(r'\s+donas la bluan\b', right, re.I)):
                sense = 'boron'
        elif key == 'popo':
            if (re.search(r'\b[kj][-‐‑]$', left, re.I)
                    or re.search(r'\bĵazo,\s*$', left, re.I)
                    or re.match(r'\s+kaj rokenrolo\b', right, re.I)):
                sense = 'music'
        elif key == 'mino':
            if (re.search(r'\btanko,\s*$', left, re.I) and
                    (re.search(r'\bkanono,\s+tanko,\s*$', left, re.I)
                     or re.match(r',\s*toksgaso\b', right, re.I))):
                sense = 'mine'
        elif key == 'ĝiro' and re.search(r'\bbanka\s+$', left, re.I):
            sense = 'transfer'
        elif key == 'ĝiri' and re.match(
                r'\s+(?:(?:vian|la)\s+)?(?:subtenon|monon|pagon|donacon)\s+al\s+'
                r'(?:la\s+)?(?:\w+-)?konto\b', right, re.I):
            sense = 'remit'
        elif key == 'ĉelo':
            if re.search(r'\bfratulino\b[^.!?;]*\baparta\s+$', left, re.I):
                sense = 'room'
            elif re.match(r'\s+estas fermita ene de (?:\w+\s+)?hidraŭlikaj premiloj\b', right, re.I):
                sense = 'cell'
        if sense:
            fmt, widths = _brief_ruby_formatter()
            results[m] = fmt(word[:-1], _KYOTO_SENSES[sense], format_type, widths) + word[-1]
    return results


def _reviewed_inflections(text, local_rules, format_type):
    gloss = format_type == 'HTML格式_Ruby文字_大小调整'
    if not gloss and '汉字替换' not in format_type and format_type != '替换后文字列のみ(仅)保留(简单替换)':
        return [], {}
    rules = _INFLECTED_GLOSSES if gloss else _INFLECTED_HAN
    matches, selected, nouns = [], {}, {}
    # Look through underscores only for the two complete forms below.
    # The scan is length-preserving; inspect actual neighbours on the input.
    for match in _RECHECK_WORD.finditer(text.replace('_', ' ')):
        word = match[1]
        key = word.lower()
        regular = word.islower() or word.istitle() or word.isupper()
        left = text[match.start()-1:match.start()] if match.start() else ''
        right = text[match.end():match.end()+1]
        delimited = regular and key in _DELIMITED_ACCUSATIVES
        if not delimited and '_' in (left, right):
            continue
        if not gloss and (word in _KANJI_SPELLINGS or (regular and key in _KANJI_UNMAPPED)):
            parts = ()
        elif regular and key in _NOUN_ORDINARY:
            if _JOINED_ROOT.match(right) and not (delimited and right in ('-', '_')):
                continue
            if _JOINED_ROOT.match(left) and not (delimited and left in ('-', '_')):
                # Do not interpret a bare suffix, an explicit boundary or
                # the middle of a longer compound as an ordinary noun.
                if not (left == '-' and key in _REVIEWED_NOUN_TAILS
                        and match.start() >= 2 and text[match.start()-2].isalpha()):
                    continue
            stem = _NOUN_ORDINARY[key]
            _, kanji, notes = _NOUN_PARADIGMS[stem]
            if key[len(stem):] in (notes if gloss else kanji).split():
                nouns[word] = stem
                matches.append(match)
            continue
        elif regular and key in _IDENTIFIER_ENDINGS:
            if _JOINED_ROOT.match(left) or _JOINED_ROOT.match(right):
                continue
            parts = _IDENTIFIER_ENDINGS[key]
            if not gloss:
                if parts == ('feminist',):
                    parts = ('femin', 'ist')
                elif parts == ('biont',):
                    parts = ('bi', 'ont')
        elif regular and key in rules:
            parts = rules[key]
        elif not gloss and key == 'sendota' and regular:
            # Keep sen + dot in other contexts, even elsewhere in this line.
            if not (re.search(r'\bletero[ \t]+$', text[max(0, match.start()-16):match.start()], re.I)
                    or re.match(r'[ \t]+letero\b', text[match.end():match.end()+16], re.I)):
                continue
            parts = ('send', 'ot')
        elif not gloss and key in ('polo', 'poloj') and regular:
            # A nationality in a parallel list. Keep the ball game elsewhere.
            if not re.match(r',[ \t]+germano' + ('j' if key == 'poloj' else '') + r'\b',
                            text[match.end():match.end()+24], re.I):
                continue
            parts = ()
        else:
            continue
        matches.append(match)
        # Render the original spelling, including titlecase and final -ojn.
        start = 0
        segments = []
        for part in parts:
            segments.append(word[start:start + len(part)])
            start += len(part)
        selected[word] = (segments, word[start:])
    if not matches:
        return [], {}
    needed = {s for segments, _ in selected.values() for s in segments}
    atoms = {k: v for k, v, _ in local_rules if k in needed}
    if gloss:
        # Noun senses, as in their singular forms.
        noun_notes = {
            'biont': '生物体',
            'drink': '飲む',
            'general': '将軍',
            'kaŝ': '隠す',
            'kler': '教養',
            'komplez': '心遣い',
            'kon': '知る',
            'observ': '観察する',
            'prezent': '差し出す',
            'rigard': '見る',
            'silab': '音節',
            'simetri': '対称',
            'trink': '飲む',
        }
        for part in needed:
            if part.lower() in noun_notes:
                formatter, widths = _brief_ruby_formatter()
                atoms[part] = formatter(part, noun_notes[part.lower()], format_type, widths)
    else:
        for part in needed:
            if part.lower() in ('pol', 'rektor', 'benediktan'):
                atoms[part] = part
            elif part.lower() == 'milion':
                # The local rule is for mili + on, not the cardinal number.
                formatter, widths = _brief_ruby_formatter()
                atoms[part] = formatter(part, '百万', format_type, widths)
    result = {word: ''.join(atoms[s] for s in parts) + ending
              for word, (parts, ending) in selected.items() if all(s in atoms for s in parts)}
    if not gloss:
        # The learner split of biont is bi + ont (being), not the future
        # participle. Preserve the two ordinary noun segments.
        for word, (segments, ending) in selected.items():
            if word in result and word.lower().startswith('biont') and len(segments) == 2:
                bi, ont = segments
                if bi.lower() == 'bi' and ont.lower() == 'ont':
                    formatter, widths = _brief_ruby_formatter()
                    result[word] = atoms[bi] + formatter(ont, '在ᴼ', format_type, widths) + ending
    result.update(_render_nouns(nouns, local_rules, format_type))
    return [m for m in matches if m[1] in result], result


def _butyl_adjective(word, gloss, format_type):
    """The three attested chemical collocations use but + alkyl -il."""
    if gloss:
        return _medical_ruby(word[:5], "ブチル基") + word[5:]
    if '汉字替换' in format_type:
        return (f'<ruby>丁<rt class="L_L">{word[:3]}</rt></ruby>'
                f'<ruby>基<rt class="XXL_L">{word[3:5]}</rt></ruby>' + word[5:])
    return '丁基' + word[5:]


def _but_forms(text, global_rules, format_type, marks=None):
    """Select complete reviewed forms, retaining the bundled language's ruby."""
    gloss = format_type == 'HTML格式_Ruby文字_大小调整'
    if not gloss and format_type != '替换后文字列のみ(仅)保留(简单替换)' and '汉字替换' not in format_type:
        return {}
    spans = {m.span() for m in marks} if marks is not None else None
    anchors, forms, residents = {}, {}, []
    for token in _BUT_WORD.finditer(text):
        src = token[1]
        if ('@' in src) != (spans is not None):
            continue
        word = src.replace('@', '')
        if word not in (word.lower(), word.capitalize(), word.upper()):
            continue
        marked = ''
        if spans is not None:
            parts = list(AT_PATTERN.finditer(text, *token.span()))
            if not parts or any(p.span() not in spans for p in parts):
                continue
            if src.count('@') != 2 and not re.fullmatch(r'(?:@but@@il@|@butan@@an@)[ao]j?n?', src, re.I):
                continue
            marked = parts[0][1].lower()
        # The demonym has a second -an-. Keep marked lowercase forms
        # under the user's explicit decomposition and gloss rules.
        if ((word[0].isupper() or not marked) and _BHUTANESE.fullmatch(src)
                and marked in ('', 'butan', 'butanan', 'an', word.lower())):
            residents.append((token, word))
            continue
        form = _BUT_FORM.fullmatch(word)
        bare_butan = word.lower() == 'butan' and marked
        if form or bare_butan:
            stem, end = (word, '') if bare_butan else form.groups()
            root = stem.lower()
            if end.lower().startswith('a') and root not in ('butan', 'butil'):
                continue
            if marked and marked not in (root, word.lower(), 'but'):
                if not (root == 'butanol' and marked == 'butan'):
                    continue
            # As for sal/on and @salon@, the explicit long root takes
            # precedence only when marked. Keep butono and its forms intact.
            if marked == 'buton':
                anchors[token] = (word + ('O' if word.isupper() else 'o'), 1, '')
                continue
            # Keep the existing agricultural butila as the default. Never
            # override @but@ilaj or @but@@il@aj with a chemical reading.
            if (root == 'butil' and end.lower().startswith('a') and marked != 'but'
                    and _BUTYL_CONTEXT.match(text, token.end())):
                forms[token] = _butyl_adjective(word, gloss, format_type)
                continue
            if root == 'but':
                anchors[token] = (stem + ('I' if stem.isupper() else 'i'), 1, end)
            elif root == 'butan':
                # Butano (Bhutan) is a separate dictionary entry. @But@ano
                # explicitly names the chemical prefix even at sentence start.
                if ((stem[0].isupper() and marked != 'but') or
                        (not marked and _BHUTAN_ADJECTIVE_CONTEXT.match(text, token.start()))):
                    if gloss:
                        anchors[token] = (stem if stem[0].isupper() else 'Butan', 0, end)
                    else:
                        forms[token] = word
                elif gloss:
                    anchors[token] = ('butan', 0, end)
                else:
                    anchors[token] = (stem[:3], 0, word[3:])
            elif root == 'butanon':
                # butanon in isolation is also the accusative of butano.
                anchors[token] = (stem + end[0], 1, end)
            else:
                anchors[token] = (stem, 0, end)
        elif word.lower() == 'but' and gloss:
            forms[token] = _medical_ruby(word, '炭素4個')
        elif not marked and not gloss and re.fullmatch(r'but(?:i|[aiou]s|u)', word, re.I):
            anchors[token] = (word[:3] + ('I' if word.isupper() else 'i'), 1, word[3:])
    if anchors or residents:
        # Never borrow a generated or per-user correction as the stem of
        # another word. Direct manual corrections keep their normal priority.
        wanted = {key for key, _, _ in anchors.values()}
        if residents:
            wanted.add('ano')
            if gloss:
                wanted.add('Butan')
        ordinary = {}
        for old, new, tag in global_rules:
            key = old.strip(' ')
            if key in wanted and not re.fullmatch(r'\$9\d{6}\$', tag.strip()):
                ordinary.setdefault(key, new.strip(' '))
                if len(ordinary) == len(wanted):
                    break
        for token, word in residents:
            if 'ano' in ordinary and (not gloss or 'Butan' in ordinary):
                country = ordinary['Butan'].replace('>Butan<', '>' + word[:5] + '<', 1) if gloss else word[:5]
                member = ordinary['ano'][:-1].replace('>an<', '>' + word[5:7] + '<', 1)
                forms[token] = country + member + word[7:]
        for token, (key, cut, suffix) in anchors.items():
            if key in ordinary:
                rendered = ordinary[key]
                if key in ('butan', 'Butan') and gloss:
                    rendered = rendered.replace('>' + key + '<', '>' + token[1].replace('@', '')[:5] + '<', 1)
                forms[token] = rendered[:len(rendered) - cut] + suffix
    return forms


# Scheme-qualified URLs are data, including @ in paths, percent-encoded
# octets, and x-system lookalikes. Never recognize bare domains as URLs.
_HTTP_START = re.compile(r'(?<![a-zA-Z0-9_])https?://', re.I | re.ASCII)
_URL_CLOSE = {'(': ')', '[': ']', '{': '}'}


def _http_regions(text):
    stop = 0
    for match in _HTTP_START.finditer(text):
        if match.start() < stop:
            continue
        start = match.start()
        end = match.end()
        opened = []
        while end < len(text):
            ch = text[end]
            if ch.isspace() or ch in '<>"“”‘’«»「」『』，。！？、（）【】' + chr(96):
                break
            if ch in _URL_CLOSE:
                opened.append(_URL_CLOSE[ch])
            elif ch in ')]}':
                if not opened or opened.pop() != ch:
                    break
            end += 1
        stop = end
        while end > match.end() and text[end - 1] in ".,;:!?*'":
            end -= 1
        # Outside the URI, %...% and @...@ may enclose a phrase ending in
        # this address. Keep any closing marker available to that parser.
        marker = text[end - 1]
        if (marker in '%@' and start and
                (text[start - 1] == marker or
                 text.count(marker, text.rfind('\n', 0, start) + 1, start) % 2)):
            end -= 1
        if end > match.end() and text[match.end()] not in '/?#':
            yield start, end


def _protect_http(text, raw, selections):
    # Keep source coordinates stable for explicit senses. Use normalized
    # offsets but restore raw spelling, including cx, ^ and accented letters.
    urls = {}
    counter = 0
    parts, cursor = [], 0
    for (start, end), (a, b) in zip(_http_regions(text), _http_regions(raw)):
        url = raw[a:b]
        if (text[start:end] != convert_to_circumflex(url)
                or any(start < item['end'] and end > item['start'] for item in selections)):
            continue
        while True:
            counter += 1
            token = '\ue000' + str(counter).zfill(end - start - 2) + '\ue001'
            if token not in text:
                break
        if len(token) != end - start:
            continue
        urls[token] = url
        parts.extend((text[cursor:start], token))
        cursor = end
    if not urls:
        return text, urls, selections
    parts.append(text[cursor:])
    masked = ''.join(parts)
    if selections:
        from esp_occurrence_senses import source_digest
        digest = source_digest(text)
        if any(item['source_sha256'] != digest for item in selections):
            raise ValueError('Source changed after sense selection')
        replacement = source_digest(masked)
        selections = [dict(item, source_sha256=replacement) for item in selections]
    return masked, urls, selections


def _convert_outside_http(text, char_dict):
    pieces, cursor = [], 0
    for start, end in _http_regions(text):
        pieces.extend((replace_esperanto_chars(text[cursor:start], char_dict), text[start:end]))
        cursor = end
    pieces.append(replace_esperanto_chars(text[cursor:], char_dict))
    return ''.join(pieces)


def _protect_input_regions(text, skip_tokens, local_tokens, local_rules,
                           global_rules, html_mode, reviewed_local_decompositions: bool = False, explicit_occurrences=(), assignment_edition=None, format_type=''):
    source, used = text, set()
    escape = _escape_input_symbols if html_mode else lambda value: value
    if explicit_occurrences:
        from esp_occurrence_senses import capture_explicit_occurrences
        text, skipped = capture_explicit_occurrences(
            text, explicit_occurrences, PERCENT_PATTERN,
            _marker_tokens(skip_tokens, '%', source, used), escape,
        )
    else:
        text, skipped = _capture_marker_spans(
            text, list(PERCENT_PATTERN.finditer(text)),
            _marker_tokens(skip_tokens, '%', source, used), escape,
        )
    if reviewed_local_decompositions and assignment_edition == "current":
        if "@" in text:
            # In ze/in/o the in is literal. Preserve explicit @ze@@in@o.
            text = re.sub(r"(?<![\w@%'’])@(ze)@(in)(?=oj?n?(?![\w@%'’]))",
                          r"@\1\2@", text, flags=re.I)
            # Keep the verb ending inside the local gloss rules, e.g.
            # @dronis@ must retain the past-tense annotation on is.
            verb_parts = (r"@\1@@\2@" if format_type == "HTML格式_Ruby文字_大小调整"
                          else r"@\1@\2")
            text = _MARKED_VERB.sub(verb_parts, text)
            # Preserve the existing family annotation and the grammatical
            # ending in @rinocer@edoj. Explicit @rinocer@@ed@oj stays split.
            text = re.sub(r"(?<![\w@%'’])@(rinocer)@(ed)(?=[ao]j?n?(?![\w@%'’]))",
                          r"@\1\2@", text, flags=re.I)
            # krak + tint is unrelated to the archaic noun krakt/o.
            text = re.sub(r"(?<![\w@%'’])@(kraktint)(i)@(?![\w@%'’])",
                          r"@\1@\2", text, flags=re.I)
            # Keep the suffix available to the regular grammar rules. In
            # particular @klimatiziĝi@ must not read ĝi as a pronoun.
            text = re.sub(r"(?<![\w@%'’])@(a?klimatiz)((?:il|it|ad|int|ant|ist|ism|ebl|iĝ|igx|ig)"
                          r"(?:[ao]j?n?|en?|i)?)@(?![\w@%'’])",
                          r"@\1@\2", text, flags=re.I)
            text = re.sub(r"(?<![\w@%'’])@(a?klimatiz)(il|it|ad)@(?=[ao]j?n?(?![\w@%'’]))",
                          r"@\1@\2", text, flags=re.I)
            # Let a complete Trapo/baŝoo keep its case-specific sense, and
            # trap/an/o its own reading. Do not alter @trap@@an@o.
            text = re.sub(r"(?<![\w@%'’])@(trap(?:an)?|baŝo)@(oj?n?)(?![\w@%'’])",
                          r"@\1\2@", text, flags=re.I)
            text = re.sub(r"(?<![\w@%'’])@(trap)@(anoj?n?)(?![\w@%'’])",
                          r"@\1\2@", text, flags=re.I)
            text = re.sub(r"(?<![\w@%'’])@(anakardi|dipterokarp)@(ac)(?=[ao]j?n?(?![\w@%'’]))",
                          r"@\1\2@", text, flags=re.I)
            if format_type == "HTML格式_Ruby文字_大小调整":
                text = re.sub(r"(?<![\w@%'’])@(a?klimatiz)@([aiou]s)(?![\w@%'’])",
                              r"@\1@@\2@", text, flags=re.I)
            # @baŝo@ is the plant root. Only the complete inflected tarp
            # nouns @baŝon@, @baŝoj@ and @baŝojn@ have the shorter root baŝ.
            text = re.sub(r"(?<![\w@%'’])@(baŝ|basx)(o(?:n|jn?))@(?![\w@%'’])",
                          r"@\1@\2", text, flags=re.I)
            # Preserve the family and order readings when just
            # the root was marked. Adjacent explicit markers stay independent.
            text = re.sub(r"(?<![\w@%'’])@(katart)@(ed)(?=(?:[ao]j?n?|en?)(?![\w@%'’]))",
                          r"@\1\2@", text, flags=re.I)
            text = re.sub(r"(?<![\w@%'’])@(strig)@(ed|oform)(?=[ao]j?n?(?![\w@%'’]))",
                          r"@\1\2@", text, flags=re.I)
            # Keep the explicit boundary in @kopaiv@ujo and mark uj separately.
            text = re.sub(r"(?<![\w@%'’])@(kopaiv)@(uj)([ao]j?n?|en?)(?![\w@%'’])",
                          r"@\1@@\2@\3", text, flags=re.I)
            text = _REVIEWED_WHOLE_FORM.sub(r"@\1@\2", text)
        if "HX" in text or "UX" in text:
            text = _POUCH_CAPITAL_X.sub(
                lambda m: m[0].replace("HX", "Ĥ").replace("UX", "Ŭ"), text)
        if "AJX" in text:
            text = _ICON_CAPITAL_X.sub(lambda m: m[0].replace("AJX", "AĴ"), text)
        if "@" in text and "ikon" in text.lower():
            # A lone boundary beside art can otherwise lose the stem to ten.
            text = _ICON_PART.sub(lambda m: "@" + (m[1] or m[3]) + "@@" + (m[2] or m[4]) + "@", text)
    ephedrine = (reviewed_local_decompositions and assignment_edition == "current"
                 and "efedr" in text.lower() and "@" in text)
    if ephedrine:
        # A bare prefix beside the independent stem would split into pseŭd+o.
        text = _EPHEDRINE_ATOM_PREFIX.sub(r"@\1@", text)
    matches = _at_enclosed_matches(text, [token for token, _ in skipped] if explicit_occurrences else ())
    compounds = (reviewed_local_decompositions and assignment_edition == 'current' and
                 ('anas' in text.lower() or 'egab' in text.lower() or '@eg@' in text.lower()))
    if compounds and matches:
        # Moving one delimiter leaves every neighboring match at the same offset.
        expanded = _expand_duck_fir_marks(text, matches)
        if expanded != text:
            text = expanded
            matches = _at_enclosed_matches(text, [t for t, _ in skipped] if explicit_occurrences else ())
    if (matches and reviewed_local_decompositions and assignment_edition == "current"
            and any(mark in text.lower() for mark in ("@met@", "@et@", "@prop@", "@heks@",
                                                       "@etan", "@propan", "@heksan", "@tujol", "@naft"))):
        expanded = _expand_chemical_marks(text, matches)
        if expanded != text:
            text = expanded
            matches = _at_enclosed_matches(text, [t for t, _ in skipped] if explicit_occurrences else ())
    overrides = {}
    if matches and reviewed_local_decompositions and assignment_edition == "current" and "uter" in text.lower():
        matches, overrides = _medical_uterit_spans(text, matches, local_rules, global_rules)
    if (matches and reviewed_local_decompositions and assignment_edition == 'current'
            and 'tetra' in text.lower()
            and (format_type == '替换后文字列のみ(仅)保留(简单替换)' or '汉字替换' in format_type)):
        overrides.update(_tetra_bird_overrides(text, matches, global_rules))
    if matches and reviewed_local_decompositions and assignment_edition == "current" and "@metr@" in text.lower():
        matches, measurements = _measurement_spans(text, matches, global_rules)
        overrides.update(measurements)
    if matches and ephedrine:
        matches, chemical = _reviewed_stem_spans(text, matches, global_rules, _MARKED_EPHEDRINE)
        overrides.update(chemical)
    if matches and reviewed_local_decompositions and assignment_edition == "current" and "@ikon@" in text.lower():
        matches, icons = _reviewed_stem_spans(text, matches, global_rules, _MARKED_ICON)
        overrides.update(icons)
    if matches and reviewed_local_decompositions and assignment_edition == "current":
        if "@reo@" in text.lower():
            matches, flow = _reviewed_stem_spans(text, matches, global_rules, _MARKED_FLOW)
            overrides.update(flow)
        if 'but' in text.lower():
            selected = _but_forms(text, global_rules, format_type, matches)
            if selected:
                replaced = {p.span() for m in selected for p in AT_PATTERN.finditer(text, *m.span())}
                matches = [m for m in matches if m.span() not in replaced] + list(selected)
                matches.sort(key=lambda m: m.start())
                overrides.update({m.start(): result for m, result in selected.items()})
        if format_type == 'HTML格式_Ruby文字_大小调整':
            overrides.update(_marked_numeric_glosses(text, matches, global_rules))
            # Ordinary naŭto is a ninth. A marked naŭt has the nautical
            # reading 航ᴺᴬ. Keep whole naŭtik and naŭtil entries independent.
            for mark in matches:
                if re.fullmatch(r'naŭt(?:oj?n?)?', mark[1], re.I):
                    fmt, widths = _brief_ruby_formatter()
                    overrides[mark.start()] = (
                        fmt(mark[1][:4], _KYOTO_SENSES['navigation'], format_type, widths)
                        + mark[1][4:])
        overrides.update(_reviewed_atom_overrides(text, matches, format_type))
        overrides.update(_marked_noun_overrides(text, matches, format_type))
        overrides.update(_marked_paradigm_readings(text, matches, local_rules, format_type))
        overrides.update(_marked_component_readings(matches, format_type))
        for mark, pattern in (("@met@", _SPLIT_METHYL), ("@prop@", _PROP_PREFIX)):
            if mark in text.lower():
                matches, split = _reviewed_stem_spans(text, matches, global_rules, pattern)
                overrides.update(split)
    payloads = [text[m.start(1):m.end(1)] for m in matches]
    if reviewed_local_decompositions and assignment_edition == 'current':
        exact_forms = _LOCALIZED_GLOBAL_EXACT_REVIEWED | _CURRENT_PECAJ_INFLECTIONS
        exact_forms |= {'zein', 'Zein', 'ZEIN'}
        exact_forms |= _HOMOGRAPH_NOUNS
        exact_forms |= {'rinocered', 'Rinocered', 'RINOCERED', 'kraktint', 'Kraktint', 'KRAKTINT'}
        if format_type == 'HTML格式_Ruby文字_大小调整':
            # Reuse the selected language's ordinary anti/fon and ekologi glosses.
            # The local fallback would read an + tifon or ek + ologi instead.
            exact_forms |= {'antifon', 'Antifon', 'ANTIFON', 'ekologi', 'Ekologi', 'EKOLOGI'}
            # @antibiotik@ requires the whole-word gloss, not an + tibi + o + tik.
            exact_forms |= {'antibiotik', 'Antibiotik', 'ANTIBIOTIK'}
            # Keep the chemistry reading and the connecting o of sfing/o/lipid.
            exact_forms |= {'sfingolipid', 'Sfingolipid', 'SFINGOLIPID'}
            exact_forms |= {'kuriterapi', 'Kuriterapi', 'KURITERAPI'}
            # Read anti/nomi and anti/prot/on with the same glosses as ordinary words.
            exact_forms |= {'antinomi', 'Antinomi', 'ANTINOMI',
                            'antiproton', 'Antiproton', 'ANTIPROTON'}
            # Reuse the language-specific water and wing glosses for complete
            # seaplane stems. Explicit @hidr@ and @plan@ retain their own senses.
            exact_forms |= {'hidroplan', 'Hidroplan', 'HIDROPLAN',
                            'hidroaeroplan', 'Hidroaeroplan', 'HIDROAEROPLAN'}
    else:
        exact_forms = _LOCALIZED_GLOBAL_EXACT_REVIEWED
    finalized = _finalized_global_renderings_for_exact_matches(payloads, global_rules, exact_forms)

    reviewed = _reviewed_local_renderings(payloads, local_rules, reviewed_local_decompositions)
    reviewed.update(_reviewed_exact_ego_renderings(payloads, local_rules, global_rules, reviewed_local_decompositions))
    reviewed.update(_reviewed_word_renderings(payloads, global_rules, reviewed_local_decompositions))
    reviewed.update(_reviewed_corpus_renderings(payloads, local_rules, global_rules, reviewed_local_decompositions))
    if reviewed_local_decompositions and assignment_edition == 'current':
        reviewed.update(_explicit_canonical_renderings(payloads, format_type))
        reviewed.update(_reviewed_word_renderings(payloads, global_rules, True, forms=_LAS_MARKED))
        reviewed.update(_current_compound_renderings(payloads, local_rules))
        if compounds:
            reviewed.update(_duck_fir_renderings(payloads, local_rules, format_type))
        if format_type == '替换后文字列のみ(仅)保留(简单替换)' or '汉字替换' in format_type:
            reviewed.update(_current_trikromi_renderings(payloads, global_rules))
        if format_type == 'HTML格式_Ruby文字_大小调整':
            # In a marked noun the kanji rules already select the whole
            # root fekul. Give it that gloss too, keeping the normal local
            # lookup of any suffix (notably on). Separate marks stay separate.
            for word in set(payloads):
                if re.fullmatch(r'(?ai:fekuloj?n?)', word):
                    fmt, widths = _brief_ruby_formatter()
                    reviewed[word] = (fmt(word[:5], _MARKED_HEADWORD_NOTES['fekul'], format_type, widths)
                                      + safe_replace(word[5:], local_rules))
            # Four approved biological compounds reuse their ordinary gloss, in
            # the requested language. Leave explicit @fag@ and @cit@ alone.
            biological = {}
            for word in payloads:
                match = re.fullmatch(
                    r'(bakteriofag|fagocit|antropofag|makrofag)([ao]j?n?|en?|i|[aiou]s|u)?',
                    word, re.IGNORECASE)
                if match:
                    biological[word] = match[1]
            if biological:
                stems = set(biological.values())
                forms = _finalized_global_renderings_for_exact_matches(stems, global_rules, stems)
                for word, stem in biological.items():
                    if stem not in forms:
                        continue
                    suffix = word[len(stem):]
                    if suffix.lower() in ('as', 'is', 'os', 'us'):
                        suffix = safe_replace(suffix, local_rules)
                    reviewed[word] = forms[stem] + suffix
            reviewed.update(_current_sugar_renderings(payloads, global_rules))
            reviewed.update(_current_exam_renderings(payloads, global_rules))
            # The annotated noun has the correct personal suffix -ul-.
            # A greedy lookup can otherwise select mul (mule).
            nouns = {root: root + ('O' if root.isupper() else 'o')
                     for root in payloads if root.lower() == 'neologismemul'}
            if nouns:
                forms = set(nouns.values())
                full = _finalized_global_renderings_for_exact_matches(forms, global_rules, forms)
                reviewed.update({root: full[noun][:-1] for root, noun in nouns.items()
                                 if noun in full and full[noun].endswith(noun[-1])})
            reviewed.update({stem: _medical_ruby(stem, _MEDICAL_STEMS[stem.lower()])
                             for stem in payloads if stem.lower() in _MEDICAL_STEMS})
            reviewed.update(_current_particle_glosses(payloads, global_rules))
            reviewed.update({stem: _climate_gloss(stem) for stem in payloads
                             if stem.lower() in ('klimatiz', 'aklimatiz')})

    def render_local(payload):
        return _render_localized_payload(payload, local_rules, finalized, reviewed, escape)

    if matches and reviewed_local_decompositions and assignment_edition == 'current':
        matches = _local_noun_context(text, matches, overrides, local_rules, format_type, render_local)
    text, localized = _capture_marker_spans(
        text, matches, _marker_tokens(local_tokens, '@', source, used), render_local, overrides,
    )
    normal_matches = list(_REVIEWED_NORMAL_PATTERN.finditer(text)) if reviewed_local_decompositions else []
    if reviewed_local_decompositions and assignment_edition == 'current' and 'las' in text.lower():
        normal_matches.extend(_LAS_PARTICIPLE_WORD.finditer(text))
        normal_matches.sort(key=lambda match: match.start())
    if reviewed_local_decompositions and assignment_edition == 'current' and 'pecaj' in text.lower():
        normal_matches.extend(_PEC_WORD.finditer(text))
        normal_matches.sort(key=lambda match: match.start())
    if reviewed_local_decompositions and assignment_edition == 'current' and 'somateriojn' in text.lower():
        normal_matches.extend(_SOMATERI_WORD.finditer(text))
        normal_matches.sort(key=lambda match: match.start())
    if reviewed_local_decompositions and assignment_edition == 'current' and 'antifonojn' in text.lower():
        normal_matches.extend(_ANTIFON_WORD.finditer(text))
        normal_matches.sort(key=lambda match: match.start())
    if reviewed_local_decompositions and assignment_edition == 'current' and 'apterigo' in text.lower():
        normal_matches.extend(_APTERIG_WORD.finditer(text))
        normal_matches.sort(key=lambda match: match.start())
    if reviewed_local_decompositions and assignment_edition == 'current' and (
            'venado' in text.lower() or 'anas' in text.lower() or 'ikon' in text.lower()):
        normal_matches.extend(_VENADO_DUCK_WORD.finditer(text))
        normal_matches.sort(key=lambda match: match.start())
    if (reviewed_local_decompositions and assignment_edition == 'current'
            and (format_type == '替换后文字列のみ(仅)保留(简单替换)' or '汉字替换' in format_type)
            and ('asistoli' in text.lower() or 'eŭfoni' in text.lower())):
        normal_matches.extend(_I_STEM_WORD.finditer(text))
        normal_matches.sort(key=lambda match: match.start())
    reviewed_endings = {}
    if reviewed_local_decompositions and assignment_edition == 'current':
        derivatives = list(_REVIEWED_NOUN_DERIVATIVES.finditer(text))
        if derivatives:
            # Use only built-in rules. Direct user corrections take priority below.
            nouns = {m: (m[2] or m[3]) + ('O' if m[1].isupper() else 'o') for m in derivatives}
            wanted = set(nouns.values())
            dictionary = {k: v[:-1] for k, v, token in global_rules if k in wanted
                          and v.endswith(k[-1]) and not re.fullmatch(r'\$9\d{6}\$', token.strip())}
            for match, noun in nouns.items():
                if noun in dictionary:
                    word = match[1]
                    reviewed_endings[word] = dictionary[noun] + word[len(noun) - 1:]
                    normal_matches.append(match)
            normal_matches.sort(key=lambda m: m.start())
    if (reviewed_local_decompositions and assignment_edition == 'current'
            and any(word in text.lower() for word in ('metriajn', 'anaerobi', 'kreksajn', 'focenajn', 'spamistojn', 'tragantojn'))):
        forms = [m for m in _REVIEWED_THREE_LETTER_ENDINGS.finditer(text)
                 if format_type != 'HTML格式_Ruby文字_大小调整' or not m[1].lower().startswith('anaerobi')]
        stems = {m[1][:-3] for m in forms}
        anchors = _finalized_global_renderings_for_exact_matches(stems, global_rules, stems)
        reviewed_endings.update({m[1]: anchors[m[1][:-3]] + m[1][-3:] for m in forms if m[1][:-3] in anchors})
        normal_matches.extend(m for m in forms if m[1] in reviewed_endings)
        normal_matches.sort(key=lambda m: m.start())
    # Keep the ordinary gastr/o/nom(i) spelling (including the linking o).
    # Protect the exact word so astr(o)nom(i) cannot consume everything after g.
    if reviewed_local_decompositions and assignment_edition == 'current' and 'gastronom' in text.lower():
        forms = list(_GASTRONOM_WORD.finditer(text))
        stems = {m[2] for m in forms}
        if stems:
            anchors = {old: new for old, new, _ in global_rules if old in stems}
            for match in forms:
                word, stem = match[1], match[2]
                if stem in anchors:
                    reviewed_endings[word] = anchors[stem] + word[len(stem):]
                    normal_matches.append(match)
            normal_matches.sort(key=lambda match: match.start())
    if (reviewed_local_decompositions and assignment_edition == 'current'
            and any(key in text.lower() for key in ('klimatiz', 'kuriterapi', 'der', 'kokolit'))):
        gloss = format_type == 'HTML格式_Ruby文字_大小调整'
        forms = list(_BOTANICAL_ENDING.finditer(text))
        forms.extend(_MAL_CLIMATE.finditer(text))
        forms.extend((_CLIMATE_GLOSS if gloss else _AIR_CONDITIONING).finditer(text))
        stems = {m[2] for m in forms}
        tenses = {m[1][len(m[2]):] for m in forms if 'klimatiz' in m[2].lower() and len(m[1]) > len(m[2])}
        if stems:
            stems.update(part for m in forms if m[2].lower().startswith('mal')
                         for part in (m[2][:3], m[2][3:]))
            stems.update(m[2][4:] for m in forms if m[2].lower() == 'kuriterapi')
            atoms = {old: new for old, new, _ in local_rules if old in stems or old in tenses}
            for match in forms:
                word, stem = match[1], match[2]
                suffix = word[len(stem):]
                if gloss and stem.lower() in ('klimatiz', 'aklimatiz'):
                    reviewed_endings[word] = _climate_gloss(stem) + atoms.get(suffix, suffix)
                elif stem.lower().startswith('mal') and stem[:3] in atoms and (gloss or stem[3:] in atoms):
                    # Reuse the two independent stems after mal. Retain the
                    # a in Esperanto text and retain the tense annotation.
                    root = _climate_gloss(stem[3:]) if gloss else atoms[stem[3:]]
                    tail = atoms.get(suffix, suffix) if gloss and suffix.lower() in ('as', 'is', 'os', 'us') else suffix
                    reviewed_endings[word] = atoms[stem[:3]] + root + tail
                elif stem.lower() == 'kuriterapi' and stem[4:] in atoms:
                    reviewed_endings[word] = stem[:4] + atoms[stem[4:]]
                elif stem in atoms:
                    reviewed_endings[word] = atoms[stem] + suffix
                else:
                    continue
                normal_matches.append(match)
            normal_matches.sort(key=lambda match: match.start())
    duck_fir = {}
    if compounds:
        matches = list(_DUCK_FIR_WORD.finditer(text))
        duck_fir = _duck_fir_renderings((m.group(1) for m in matches), local_rules, format_type)
        normal_matches.extend(m for m in matches if m.group(1) in duck_fir)
        normal_matches.sort(key=lambda match: match.start())
    compounds_found = {}
    inflections = {}
    if reviewed_local_decompositions and assignment_edition == 'current' and 'safrankolor' in text.lower():
        matches = list(_SAFRANKOLOR_WORD.finditer(text))
        compounds_found = _current_compound_renderings((m.group(1) for m in matches), local_rules)
        normal_matches.extend(m for m in matches if m.group(1) in compounds_found)
        normal_matches.sort(key=lambda match: match.start())
    if (reviewed_local_decompositions and assignment_edition == 'current'
            and (format_type == '替换后文字列のみ(仅)保留(简单替换)' or '汉字替换' in format_type)
            and 'ikon' in text.lower()):
        matches = list(_ICON_COMPOUND_WORD.finditer(text))
        icons = _current_compound_renderings((m[1] for m in matches), local_rules, _ICON_COMPOUNDS)
        compounds_found.update(icons)
        normal_matches.extend(m for m in matches if m[1] in icons)
        normal_matches.sort(key=lambda match: match.start())
    if (reviewed_local_decompositions and assignment_edition == 'current'
            and (format_type == '替换后文字列のみ(仅)保留(简单替换)' or '汉字替换' in format_type)
            and 'hipokastano' in text.lower()):
        matches = list(_DISTINCT_NOUN_WORD.finditer(text))
        nouns = {m[1]: _DISTINCT_NOUN_FORMS[m[1]] for m in matches}
        if nouns:
            needed = {stem for stem, _ in nouns.values()}
            atoms = {k: v for k, v, _ in local_rules if k in needed}
            compounds_found.update({word: atoms[stem] + suffix
                                    for word, (stem, suffix) in nouns.items() if stem in atoms})
            normal_matches.extend(m for m in matches if m[1] in compounds_found)
            normal_matches.sort(key=lambda match: match.start())
    if (reviewed_local_decompositions and assignment_edition == 'current'
            and format_type == 'HTML格式_Ruby文字_大小调整' and 'meteorism' in text.lower()):
        terms = list(_MEDICAL_WORD.finditer(text))
        compounds_found.update({match[1]: _meteorism_ruby(match[1]) for match in terms})
        normal_matches.extend(terms)
        normal_matches.sort(key=lambda match: match.start())
    if (reviewed_local_decompositions and assignment_edition == 'current'
            and format_type == 'HTML格式_Ruby文字_大小调整' and 'anaerobi' in text.lower()):
        terms = list(_ANAEROBIC_WORD.finditer(text))
        compounds_found.update({m[1]: _medical_ruby(m[1][:8], _MEDICAL_STEMS['anaerobi']) + m[1][8:]
                                for m in terms})
        normal_matches.extend(terms)
        normal_matches.sort(key=lambda match: match.start())
    if reviewed_local_decompositions and assignment_edition == 'current':
        found, rendered = _kyoto_words(text, local_rules, format_type)
        checked, inflections = _reviewed_inflections(text, local_rules, format_type)
        if 'sam-klasan' in text.lower():
            # Preserve both sides of sam-klas-an-o in one operation.
            joined = list(_SAM_CLASSMATE.finditer(text))
            if joined:
                prefixes = {k: v for k, v, _ in local_rules if k.lower() == 'sam'}
                endings = _render_nouns({m[1][4:]: 'klasan' for m in joined}, local_rules, format_type)
                for m in joined:
                    if m[1][:3] in prefixes and m[1][4:] in endings:
                        checked.append(m)
                        inflections[m[1]] = prefixes[m[1][:3]] + '-' + endings[m[1][4:]]
        # The second pass can otherwise read tionon as tion + the fraction
        # suffix on, or apply a chemical correction to pronouns elsewhere.
        if 'tion' in text.lower():
            terms = [m for m in _TION_WORD.finditer(text)
                     if m[1].islower() or m[1].istitle() or m[1].isupper()]
            stems = {m[1][:-1] for m in terms if len(m[1]) == 4}
            if stems:
                # Keep the ordinary (short) gloss of tio rather than importing
                # the alternate gloss used for explicitly marked passages.
                for old, new, _ in global_rules:
                    if old in stems:
                        stems.remove(old)
                        suffix = 'N' if old.isupper() else 'n'
                        inflections[old + suffix] = new + suffix
                        if not stems:
                            break
            chemicals = {m[1] for m in terms if len(m[1]) > 4}
            inflections.update(_render_local_inflections(chemicals, local_rules, format_type))
            checked.extend(m for m in terms if m[1] in inflections)
        if 'naft' in text.lower():
            terms = [m for m in _NAFT_FORMS.finditer(text)
                     if m[1].islower() or m[1].istitle() or m[1].isupper()]
            inflections.update(_render_local_inflections({m[1] for m in terms}, local_rules, format_type))
            checked.extend(m for m in terms if m[1] in inflections)
        if 'naftat' in text.lower():
            for match in _NAFT_ACID.finditer(text):
                word = match[1]
                if not (word.islower() or word.istitle() or word.isupper()):
                    continue
                if format_type == '替换后文字列のみ(仅)保留(简单替换)':
                    result = '原油盐ᴬ' + word[6:]
                elif format_type == 'HTML格式_Ruby文字_大小调整' or '汉字替换' in format_type:
                    fmt, widths = _brief_ruby_formatter()
                    labels = (('ナフタレンの略', '酸名') if format_type == 'HTML格式_Ruby文字_大小调整'
                              else ('原油', '盐ᴬ'))
                    result = (fmt(word[:4], labels[0], format_type, widths)
                              + fmt(word[4:6], labels[1], format_type, widths) + word[6:])
                else:
                    continue
                inflections[word] = result
                checked.append(match)
        if checked:
            found.extend(checked)
            rendered.update(inflections)
        if found:
            compounds_found.update(rendered)
            normal_matches.extend(found)
            normal_matches.sort(key=lambda m: m.start())
    if reviewed_local_decompositions and assignment_edition == 'current' and 'sene' in text.lower():
        # Avoid the earlier ene rule swallowing the final three letters.
        # Keep sen's existing annotation or glyph and the original ending.
        terms = list(_SENE_WORD.finditer(text))
        if terms:
            stems = {m[1][:-1] for m in terms}
            atoms = {old: new for old, new, _ in local_rules if old in stems}
            for match in terms:
                word = match[1]
                if word[:-1] in atoms:
                    compounds_found[word] = atoms[word[:-1]] + word[-1]
                    normal_matches.append(match)
            normal_matches.sort(key=lambda m: m.start())
    occurrence_positions = {}
    if reviewed_local_decompositions and assignment_edition == 'current' and 'but' in text.lower():
        selected = _but_forms(text, global_rules, format_type)
        compounds_found.update({m[1]: result for m, result in selected.items()})
        # Two copies of butila in one line may have different senses.
        occurrence_positions = {m.start(): result for m, result in selected.items()}
        normal_matches.extend(selected)
        normal_matches.sort(key=lambda m: m.start())
    if reviewed_local_decompositions and assignment_edition == 'current':
        readings = _kyoto_sense_spans(text, format_type)
        readings.update(_card_and_reading_spans(text, format_type))
        readings.update(_kyoto_note_spans(text, format_type))
        readings.update(_kyoto_form_spans(text, format_type))
        readings.update(_reading_spans(text, format_type))
        if readings:
            occupied = {m.start() for m in normal_matches}
            for mark, value in readings.items():
                if mark.start() not in occupied:
                    normal_matches.append(mark)
                    occurrence_positions[mark.start()] = value
            normal_matches.sort(key=lambda m: m.start())
    # Do not pre-empt a longer explicit correction (including a legacy phrase
    # entry) by capturing a reviewed word inside its input span.
    if normal_matches:
        for old, replacement, placeholder in global_rules:
            # A preserved compound name or itinerary takes precedence over
            # an isolated word. Do not expose its neighbours to substring rules.
            if inflections and old == replacement:
                phrase = old.strip(' ')
                if (' ' in phrase or '-' in phrase) and phrase in text:
                    for span in re.finditer(re.escape(phrase), text):
                        normal_matches = [m for m in normal_matches
                                          if m[1] not in inflections
                                          or not (span.start() <= m.start() and m.end() <= span.end())]
            if old.strip(' ') and re.fullmatch(r'\$9\d{6}\$', placeholder.strip(' ')):
                # A stray mixed-case variant elsewhere can generate automatic
                # 911xxxx entries. Keep the climate and but/ distinctions for
                # these, but continue to honour explicit manual corrections.
                if (assignment_edition == 'current' and placeholder.strip().startswith('$911')
                        and ('klimatiz' in old.lower() or
                             (old.strip() in compounds_found and
                              (_BUT_WORD.fullmatch(old.strip()) or _SENE_WORD.fullmatch(old.strip()))))):
                    continue
                for manual in re.finditer(re.escape(old.strip(' ')), text):
                    # A generated correction for a shorter fragment (e.g. Hiro)
                    # does not invalidate a complete foreign name (Hiroko).
                    generated = (assignment_edition == 'current'
                                 and placeholder.strip().startswith('$911'))
                    normal_matches = [match for match in normal_matches
                                      if match.end() <= manual.start() or match.start() >= manual.end()
                                      or (generated and (match[1] in _KYOTO_FOREIGN or match[1] in inflections
                                                          or match.start() in occurrence_positions)
                                          and match.start() <= manual.start() and manual.end() <= match.end())]
            if not normal_matches:
                break
    normal_renderings = _reviewed_word_renderings(
        [match.group(1) for match in normal_matches], global_rules, reviewed_local_decompositions,
        forms=_NORMAL_WORD_FORMS,
    )
    normal_renderings.update(compounds_found)
    normal_renderings.update(reviewed_endings)
    normal_renderings.update(duck_fir)
    text, corrected = _capture_marker_spans(
        text, normal_matches, _marker_tokens([], '@', source, used), normal_renderings.__getitem__, occurrence_positions,
    )
    return escape(text), localized + corrected, skipped

# @...@ intentionally has its own, often broader, gloss semantics (for
# example @kaj@ means "と;そして" while the global word means "と").  Exact
# global reuse is therefore limited to this reviewed boundary-correction set;
# see _analysis_20260625/localized_global_exact_reviewed.json.
_LOCALIZED_GLOBAL_EXACT_ROOTS = (
    'ddt', 'fortran', 'golfo', 'hiv', 'khz', 'mhz', 'pat!',
    'racionalism', 'racionalist', 'spiritism', 'spiritist',
    'hokkajdon',
)
_LOCALIZED_GLOBAL_EXACT_REVIEWED = frozenset(
    form
    for root in _LOCALIZED_GLOBAL_EXACT_ROOTS
    for form in (root, root.capitalize(), root.upper())
)

def find_at_enclosed_strings_for_localized_replacement(text: str) -> List[str]:
    """Return nonempty single-line @ payloads, including word-internal spans."""
    return [text[m.start(1):m.end(1)] for m in _at_enclosed_matches(text)]


# The explicit bare root @pecaj@ keeps its botanical sense. A fully
# inflected word can reuse the correct ordinary entry, including its ending.
_CURRENT_PECAJ_INFLECTIONS = frozenset(
    form for suffix in ('o', 'on', 'oj', 'ojn', 'n')
    for word in ('pecaj' + suffix,)
    for form in (word, word.capitalize(), word.upper())
)

def _finalized_global_renderings_for_exact_matches(
    matches: List[str],
    replacements_final_list: List[Tuple[str, str, str]],
    exact_forms=_LOCALIZED_GLOBAL_EXACT_REVIEWED,
) -> Dict[str, str]:
    """Return each matched word's already-finalized global rendering.

    The global rule order is the boundary authority (first match wins).  Only a
    rule whose Esperanto source, apart from structural ASCII edge spaces, is
    exactly the @...@ payload is eligible.  Reusing its finalized ``new`` core
    also preserves the language's own gloss and the class/<br> layout computed
    from the final ruby text; the local atom list remains a compatibility
    fallback when no exact global rule exists.
    """
    wanted = set(matches) & exact_forms
    finalized = {}
    if not wanted or not replacements_final_list:
        return finalized
    for rule in replacements_final_list:
        if not isinstance(rule, (list, tuple)) or len(rule) < 2:
            continue
        old, new = rule[0], rule[1]
        if not isinstance(old, str) or not isinstance(new, str):
            continue
        left = len(old) - len(old.lstrip(' '))
        right = len(old) - len(old.rstrip(' '))
        end = len(old) - right if right else len(old)
        core = old[left:end]
        if not core or core not in wanted or core in finalized:
            continue
        new_left = len(new) - len(new.lstrip(' '))
        new_right = len(new) - len(new.rstrip(' '))
        if (new_left, new_right) != (left, right):
            raise ValueError(
                f"global exact rule has mismatched structural spaces: {old!r}"
            )
        new_end = len(new) - new_right if new_right else len(new)
        finalized[core] = new[new_left:new_end]
        if len(finalized) == len(wanted):
            break
    unresolved = sorted(wanted - set(finalized))
    if unresolved:
        raise ValueError(
            f"reviewed @local target lacks an exact global rule: {unresolved!r}"
        )
    return finalized

def create_replacements_list_for_localized_replacement(text, placeholders: List[str], 
                                                       replacements_list_for_localized_string: List[Tuple[str, str, str]],
                                                       replacements_final_list: List[Tuple[str, str, str]] = None, reviewed_local_decompositions: bool = False)-> List[List[str]]:
    # テキストから@で囲まれた部分を抽出
    matches = find_at_enclosed_strings_for_localized_replacement(text)
    finalized_global = _finalized_global_renderings_for_exact_matches(
        matches, replacements_final_list or []
    )
    reviewed = _reviewed_local_renderings(
        matches, replacements_list_for_localized_string, reviewed_local_decompositions
    )
    reviewed.update(_reviewed_word_renderings(
        matches, replacements_final_list or [], reviewed_local_decompositions
    ))
    reviewed.update(_reviewed_exact_ego_renderings(
        matches, replacements_list_for_localized_string, replacements_final_list or [], reviewed_local_decompositions
    ))
    reviewed.update(_reviewed_corpus_renderings(
        matches, replacements_list_for_localized_string, replacements_final_list or [],
        reviewed_local_decompositions
    ))
    tmp_replacements_list_for_localized_string = []
    # プレースホルダーとマッチを対応させる
    for i, match in enumerate(matches):
        if i < len(placeholders):
            replaced_match = _render_localized_payload(
                match, replacements_list_for_localized_string, finalized_global, reviewed, lambda value: value
            )
            # print(match,replaced_match)
            tmp_replacements_list_for_localized_string.append([f"@{match}@", placeholders[i],replaced_match])# ここに、置換後の
        else:
            break  # プレースホルダーが足りなくなった場合は終了
    return tmp_replacements_list_for_localized_string


# ================================
# 5) メインの複合文字列(漢字)置換関数
# ================================


# Keep full dictionary explanations for lookup. Only the bundled current
# phonetic ruby uses the reviewed shorter wording; match the exact sense.
from functools import lru_cache as _ruby_cache

_RUBY_PAIR = re.compile(r"<ruby>((?:[^<]|<br>)+)<rt\b[^>]*>((?:[^<]|<br>)+)</rt></ruby>")


@_ruby_cache(maxsize=1)
def _brief_ruby_notes():
    data = Path(__file__).resolve().parent / "app_data"
    return json.loads((data / "brief_ruby_notes.json").read_text("utf-8"))


@_ruby_cache(maxsize=1)
def _brief_ruby_formatter():
    import importlib.util

    app = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location(
        "_brief_formatter", app / "esp_replacement_json_make_module.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    widths = json.loads((app / "app_data/char_widths.json").read_text("utf-8"))
    return module.output_format, widths


def _brief_ruby(match):
    base, note = (s.replace("<br>", "") for s in match.groups())
    if len(note) <= 3 * sum(ch.isalpha() for ch in base):
        return match[0]
    choices = _brief_ruby_notes().get(base.lower(), {})
    short = choices.get(note)
    if short is None:
        return match[0]
    formatter, widths = _brief_ruby_formatter()
    return formatter(base, short, "HTML格式_Ruby文字_大小调整", widths)



# Recover only the spellings of stranded pure words before placeholders
# lose their readings. Padded spaces mark real boundaries. Protected %...%,
# @...@, explicit senses, digits and foreign letters cannot match this shape.
_PURE_PH = re.compile(r"\$!*[A-Za-z0-9_]+\$")
_PURE_CONSONANT = "b-df-hj-np-tv-zĉĝĥĵŝŭB-DF-HJ-NP-TV-ZĈĜĤĴŜŬ"
_PURE_STRANDED = re.compile(
    rf"(?<= )[{_PURE_CONSONANT}]?{_PURE_PH.pattern}"
    rf"(?:{_PURE_PH.pattern}|[a-zĉĝĥĵŝŭA-ZĈĜĤĴŜŬ])*(?= )"
)


def _repair_stranded_pure(text, origins):
    candidates = {}
    for match in _PURE_STRANDED.finditer(text):
        token = match[0]
        if token in candidates:
            continue
        first = _PURE_PH.search(token)
        key, value = origins.get(first[0], ("", ""))
        # Either the first consonant was left outside the replacement, or
        # the matched dictionary rule itself stranded that consonant.
        lead = token[:first.start()]
        if not re.match(rf"[{_PURE_CONSONANT}][\u3400-\u9fff]", lead + value):
            continue
        if (lead + key)[:1] != (lead + value)[:1] or re.search(r"\$9\d{6}\$", token):
            continue  # preserve explicit and reviewed rules
        tail = ""
        if key.endswith("-") and value.endswith("-"):
            # A prefix rule can consume the separator (e.g. re- in Pre-war).
            word = lead + key[:-1]
            tail = "-" + token[first.end():]
        else:
            word = _PURE_PH.sub(lambda ph: origins.get(ph[0], ("?",))[0], token)
        # Keep the ordinary word sen + e even when its first consonant looks isolated.
        if word.lower() == "sene" or not re.fullmatch(r"[a-zĉĝĥĵŝŭA-ZĈĜĤĴŜŬ]{3,30}", word):
            continue
        candidates[token] = (word, tail)
    if not candidates:
        return text

    # A mixed Latin/kanji base, or a line break inside the reading, does
    # not produce a usable spelling for the HTML detector. Check the actual
    # atom and case in the matched rule; do not guess from a glyph alone.
    try:
        from esp_deployed_overlay import current_overlay
        app = Path(__file__).resolve().parent
        overlay = current_overlay(app)
        data = str(app / "app_data")
        atoms = overlay._build_root_dict(data, overlay.KANJI_CSV, overlay.KANJI_FMT)
        render = overlay._replacement_helper().output_format
        widths = json.loads((app / "app_data" / "char_widths.json").read_text(encoding="utf-8"))
    except (ImportError, OSError, ValueError, KeyError):
        return text

    def readable(token):
        for ph in _PURE_PH.finditer(token):
            old, new = origins.get(ph[0], ("", ""))
            for end in range(len(old), 1, -1):
                ruby = atoms.get(old[:end].lower())
                if not ruby:
                    continue
                base = ruby.partition("<rt")[0].removeprefix("<ruby>")
                if old[:end].isupper():
                    base = base.upper()
                if base and new.startswith(base):
                    if re.search(r"[A-Za-z]", base) or "<br>" in render(old[:end], base, overlay.KANJI_FMT, widths):
                        return False
                    break
        return True

    candidates = {k: v for k, v in candidates.items() if readable(k)}
    corrections = {}
    # Mirror the spelling variants and ordering of the HTML auto-overlay.
    # Change only occurrences with the verified defect, never a substring.
    for word in sorted({w for w, _ in candidates.values()}):
        try:
            decomp = overlay.autofix_decomp(word, data, "current")
            if not decomp or decomp.replace("/", "").lower() != word.lower():
                continue
            for surface, html in overlay.build_correction(decomp, data, "current")["kanji"]:
                bare = re.sub(r"<rt[^>]*>.*?</rt>", "", html, flags=re.S | re.I)
                corrections.setdefault(surface, re.sub(r"</?ruby>", "", bare, flags=re.I))
        except (ImportError, OSError, ValueError, KeyError):
            continue

    def repair(match):
        word, tail = candidates.get(match[0], ("", ""))
        fixed = corrections.get(word)
        if not fixed:
            return match[0]
        # Do not turn a surviving grammatical ending into a new glyph.
        # These suffixes also have independent entries in the root table.
        before = _PURE_PH.sub(lambda ph: origins.get(ph[0], ("", ""))[1], match[0])
        for ending in ("ajn", "an", "on", "en"):
            if before.lower().endswith(ending) and not fixed.lower().endswith(ending):
                return match[0]
        return fixed + tail

    return _PURE_STRANDED.sub(repair, text)


def orchestrate_comprehensive_esperanto_text_replacement(
    text, 
    placeholders_for_skipping_replacements: List[str], 
    replacements_list_for_localized_string: List[Tuple[str, str, str]] , 
    placeholders_for_localized_replacement: List[str] , 
    replacements_final_list: List[Tuple[str, str, str]] , 
    replacements_list_for_2char: List[Tuple[str, str, str]] , 
    format_type: str, reviewed_local_decompositions: bool = False, explicit_occurrences=(), assignment_edition=None, capture_autofix=False
    ):
    """
    複数の変換ルールに従ってエスペラント文を文字列(漢字)置換するメイン関数。

    ステップ:
      1) unify_halfwidth_spaces(text)     : 特殊な空白を半角スペースへ
      2) convert_to_circumflex(text)      : ĉ, ĝ, ĥ, ĵ, ŝ, ŭ への統一
      3) %...% で囲まれた部分を置換スキップ (placeholders_for_skipping_replacements で保護)
      4) @...@ で囲まれた部分を局所置換 (replacements_list_for_localized_string)
      5) 大域置換 (replacements_final_list)
      6) 二文字語根の置換を最大12回実施 (replacements_list_for_2char)
      7) プレースホルダーの復元
      8) もし format_type に "HTML" が含まれるなら、空白' 'や改行'\n'について、HTML形式用に変換

    Args:
        text: 変換対象のエスペラント文
        placeholders_for_skipping_replacements:  %...% 用のプレースホルダー一覧
        replacements_list_for_localized_string:  @...@ 用の置換ルール (old, new, placeholder)
        placeholders_for_localized_replacement:  @...@ 用のプレースホルダー一覧
        replacements_final_list:                 大域置換用の (old, new, placeholder) のリスト
        replacements_list_for_2char:             2文字語根用の (old, new, placeholder) リスト
        format_type:  "HTML" が含まれているとHTMLルビ化などの処理を行う

    Returns:
        置換後のテキスト（HTML形式の場合もある）
    """

    # 1, 2) 半角スペースを標準化し、エスペラント文字表現を字上符形式に統一
    text = unify_halfwidth_spaces(text)# 半角スペースと視覚的に区別がつきにくい特殊な空白文字を標準的なASCII半角スペース(U+0020)に置換する。 ただし、全角スペース(U+3000)は置換対象に含めていない。
    raw_urls = (text if reviewed_local_decompositions and assignment_edition == 'current'
                and '://' in text else None)
    text = convert_to_circumflex(text)# テキストを字上符形式（ĉ, ĝ, ĥ, ĵ, ŝ, ŭなど）に統一。
    # 2.4) 異常入力耐性: 番兵文字chr(1)が入力に混入していた場合は除去(単語融合の防止)
    text = text.replace(chr(1), '')
    # 2.45) 改行正規化: CRLF/CR を LF へ(CR は _KEEP に含まれず、行末2字語根の発火を阻害するため)
    text = text.replace(chr(13) + chr(10), chr(10)).replace(chr(13), chr(10))
    urls = {}
    if raw_urls is not None:
        text, urls, explicit_occurrences = _protect_http(text, raw_urls, explicit_occurrences)
    # Recognize original input spans before HTML escaping or replacement.
    # Percent protection takes priority; repeated text elsewhere is not a match.
    text, localized_parts, intact_parts = _protect_input_regions(
        text, placeholders_for_skipping_replacements,
        placeholders_for_localized_replacement,
        replacements_list_for_localized_string, replacements_final_list,
        "HTML" in format_type, reviewed_local_decompositions=reviewed_local_decompositions,
        explicit_occurrences=explicit_occurrences, assignment_edition=assignment_edition, format_type=format_type,
    )
    # 4.5) 約物パディング(v2): 約物の両側に番兵付き仮想スペースを挿入し、2字語根standalone
    # (' x 'パターン)が「両隣が非文字」の境界でも発火するようにする(出力前に除去・表示不変)。
    # ※%...%保護と@...@局所置換より後に実行する(保護窓50字と@の入力位置を維持と、約物入り
    #   局所規則をrawテキストで照合するため。プレースホルダ %1854%/@5134@ は % @ 数字が
    #   下記_KEEPに含まれるためパディングで壊れない)。
    # _KEEP(パディング除外)の設計根拠:
    #   英字26+字上符12=語の構成文字 / ラテン拡張(À-Ö,Ø-ö,ø-ɏ)=外国固有名詞(ę,ś,ü等)の内部を
    #   境界化しない(Międzygórze等の偽ルビ防止。CJK/かなは境界のまま=中kaj国は発火) /
    #   数字+%+@=プレースホルダ整合に必須(序数3anの無害性は実測済みだが整合上も除外) /
    #   ASCII/U+2019アポストロフィ=詩的語尾省略と定冠詞l'/l’に使うため
    #   基本温存(右側と閉じ引用は下で個別処理) / 空白改行番兵=構造上必須
    _BOL = chr(1)
    import re as _re
    _HAT12 = chr(264) + chr(265) + chr(284) + chr(285) + chr(292) + chr(293) + chr(308) + chr(309) + chr(348) + chr(349) + chr(364) + chr(365)
    _LATEXT = chr(192) + '-' + chr(214) + chr(216) + '-' + chr(246) + chr(248) + '-' + chr(591)
    _APOSTROPHES = chr(39) + chr(8217)
    _KEEP = 'A-Za-z0-9' + _HAT12 + _LATEXT + chr(37) + chr(64) + _APOSTROPHES + ' ' + chr(10) + chr(13) + chr(1)
    _PAD = _re.compile('([^' + _KEEP + '])')
    text = _PAD.sub(lambda _mo: ' ' + _BOL + _mo.group(1) + _BOL + ' ', text)
    # アポストロフィの右側限定パディング(直後が文字): dank'al / dank’al
    # のal・'Mi / ’Mi 引用開きが発火。記号自体は原表記のまま保つ。
    # 左側温存により省略形(l'/kor'/dank')とアポストロフィ入り辞書エントリは無傷。
    _LTR = 'A-Za-z' + _HAT12 + _LATEXT
    _APOS_R = _re.compile('[' + _APOSTROPHES + '](?=[' + _LTR + '])')
    text = _APOS_R.sub(lambda _mo: _mo.group(0) + _BOL + ' ', text)
    # 閉じ引用 mi' 型: o省略形になり得ない2字語根に限り左側もパディング(du/en/ve は duo/eno/veo の
    # 省略があり得るため対象外)。
    _APOS_L = _re.compile('(?<![' + _LTR + '])((?:[Mm]i|[Vv]i|[Nn]i|[Ll]i|[' + chr(348) + chr(349) + ']i|[' + chr(284) + chr(285) + ']i|[Aa]l|[Dd]e|[Ee]l|[' + chr(264) + chr(265) + ']e|[' + chr(264) + chr(265) + ']u|[Ss]e|[Kk]e|[Jj]e|[Dd]a|[Nn]e|[Hh]o|[Oo]k))([' + _APOSTROPHES + '])(?![' + _LTR + '])')
    text = _APOS_L.sub(lambda _mo: _mo.group(1) + ' ' + _BOL + _mo.group(2), text)
    # 行頭(文頭・改行直後)の2字語根対応: 各行頭/行末に番兵付き仮想スペースを挿入
    text = _BOL + ' ' + text.replace(chr(10), ' ' + _BOL + chr(10) + _BOL + ' ') + ' ' + _BOL
    # 5) メインとなる置換対象文字列をplaceholderへ置換
    valid_replacements = {}
    # 約物入り見出し(bandar-seri-begavano等3,500件超)は、テキスト側がパディング済みのため
    # 生キーでは一致しない。見出し側にも同じパディングを適用した照合キーを【初回のみ前計算】し
    # (リストは起動時ロードで使い回されるためid基準キャッシュ)、ループ内はO(1)辞書引きで
    # フォールバック照合する。置換の優先順序(リスト順)は完全維持。
    # 値キー(old文字列→パディング済みold)のモジュール級キャッシュ。パディングは文字列の
    # 純関数なのでstaleし得ず、サイズは約物入り見出しの異なり数(~3.5K+補正数)で有界。
    # 旧実装は id(リスト) キーだったが、st.cache_data がStreamlit再実行毎に新コピーを返し
    # merge_overlay も新リストを返すため、再実行毎に~3.3MBずつ無制限成長していた。
    _pgc = globals().setdefault('_PUNCT_GG_CACHE', {})
    _pmap = {}
    _sub = lambda _mo: ' ' + _BOL + _mo.group(1) + _BOL + ' '
    for _o, _n, _p in replacements_final_list:
        if (_PAD.search(_o) is not None or _APOS_R.search(_o) is not None
                or _APOS_L.search(_o) is not None):
            # Version the cache key because rule-key normalization now mirrors
            # all three text-side boundary transformations, not only _PAD.
            _cache_key = ('v4', _o)
            _v = _pgc.get(_cache_key)
            if _v is None:
                _v = _PAD.sub(_sub, _o)
                _v = _APOS_R.sub(lambda _mo: _mo.group(0) + _BOL + ' ', _v)
                _v = _APOS_L.sub(
                    lambda _mo: _mo.group(1) + ' ' + _BOL + _mo.group(2), _v
                )
                _pgc[_cache_key] = _v
            _pmap[_o] = _v
    _pure_origins = ({} if reviewed_local_decompositions and assignment_edition == "current"
                     and format_type == "替换后文字列のみ(仅)保留(简单替换)" else None)

    def _remember_global_replacement(placeholder, new, old):
        # Boundary spaces are structural and may be consumed by a later
        # punctuation/component rule.  The $...$ core is globally unique, so
        # restore that stable token and leave any surviving outer spaces in
        # place instead of leaking an unrecoverable raw placeholder.
        core = placeholder.strip(' ')
        replacement = new.strip(' ')
        prior = valid_replacements.get(core)
        if prior is not None and prior != replacement:
            raise ValueError(f"conflicting global placeholder core: {core!r}")
        valid_replacements[core] = replacement
        if _pure_origins is not None:
            _pure_origins[core] = (old.strip(" "), replacement)

    for old, new, placeholder in replacements_final_list:
        if old in text:
            text = text.replace(old, placeholder)
            # Structural edge spaces are word boundaries, not consumed text.
            # A second pass covers neighboring equal words sharing one space.
            if old.startswith(' ') and old.endswith(' ') and old not in placeholder:
                text = text.replace(old, placeholder)
            _remember_global_replacement(placeholder, new, old)
        else:
            _p_old = _pmap.get(old)
            if _p_old is not None and _p_old in text:
                text = text.replace(_p_old, placeholder)
                if old.startswith(' ') and old.endswith(' ') and _p_old not in placeholder:
                    text = text.replace(_p_old, placeholder)
                _remember_global_replacement(placeholder, new, old)
    # 6) 2文字語根の置換。Placeholderに隣接した2文字語根のみ置換する設計(202412)。
    #    通常置換のプレースホルダーを境界として、未処理の短語根を順に拾う。
    #    通常置換で既に確定した分解はここでは変更しない。
    #    同梱データでは周回識別子を $ の内側へ置き、次の隣接語根の境界を保つ。
    #    自作JSONは従来の配置を維持する。反復上限は12周のまま。
    two_char_rounds = []
    _round = 0
    while _round < 12:  # 安全上限(通常2〜3ラウンドで収束)
        _d = {}
        _mk = "!" * _round  # 周回ごとの一意化。配置は同梱/自作JSONで下記のとおり区別。
        for old, new, placeholder in replacements_list_for_2char:
            if old in text:
                ph = (re.sub(r"(\$+)(?=\d)", lambda match: match[1] + _mk,
                             placeholder, count=1) if reviewed_local_decompositions
                      else _mk + placeholder + _mk)
                text = text.replace(old, ph)
                _d[ph] = new
                if _pure_origins is not None:
                    # An edge $ belongs to the adjacent token in a 2-letter rule.
                    _pure_origins["$" + ph.strip(" $") + "$"] = (old.strip(" $"), new.strip(" $"))
        if not _d:
            break
        two_char_rounds.append(_d)
        _round += 1

    # print(text)# ⇑ここまでがplaceholderによる置換作業。以降⇓は、placeholderを置換後の文字列に置き換える作業。

    # 7) ここからplaceholderを最終的な文字列に復元していく(後のラウンドから=挿入の逆順がポイント)
    if _pure_origins:
        text = _repair_stranded_pure(text, _pure_origins)
    for _d in reversed(two_char_rounds):
        for placeholder, new in reversed(_d.items()):
            text = text.replace(placeholder, new)
    for placeholder, new in valid_replacements.items():
        text = text.replace(placeholder, new)
    # Remove only the actual delimiters captured above, never literal markers
    # inside protected text or unrelated occurrences of the same payload.
    # A local choice such as @sia@ can leave a leading bare consonant.
    # Scan only the global pass for automatic fixes. At this point the
    # protected spans are still opaque placeholders, including nested %...%.
    scan = text if capture_autofix and localized_parts else None
    for token, rendered in localized_parts:
        text = text.replace(token, rendered)
    if (reviewed_local_decompositions and assignment_edition == "current"
            and format_type == "HTML格式_Ruby文字_大小调整" and "<ruby>" in text):
        text = _RUBY_PAIR.sub(_brief_ruby, text)
    for token, original in intact_parts:
        text = text.replace(token, original)
    # 行頭番兵の除去(仮想スペースごと)
    text = text.replace(' ' + _BOL, '').replace(_BOL + ' ', '').replace(_BOL, '')
    for token, url in urls.items():
        text = text.replace(token, _escape_input_symbols(url) if "HTML" in format_type else url)
    # 8) 必要に応じてHTML用の整形を実施
    if "HTML" in format_type:
        text = text.replace('&#38;', '&amp;').replace('&#60;', '&lt;').replace('&#62;', '&gt;')
        text = text.replace("\n", "<br>\n")
        # text = wrap_text_with_ruby(text, chunk_size=10)
        text = re.sub(r"   ", "&nbsp;&nbsp;&nbsp;", text)  # 3つ以上の空白を変換
        text = re.sub(r"  ", "&nbsp;&nbsp;", text)  # 2つ以上の空白を変換
    
    if capture_autofix:
        return text, text if scan is None else scan
    return text

# ================================
# 6) multiprocessing 関連
# ================================
def process_segment(lines: List[str],
                    
    placeholders_for_skipping_replacements: List[str] , replacements_list_for_localized_string: List[Tuple[str, str, str]] , 
    placeholders_for_localized_replacement: List[str] , replacements_final_list: List[Tuple[str, str, str]] , 
    replacements_list_for_2char: List[Tuple[str, str, str]] , format_type: str, reviewed_local_decompositions: bool = False, assignment_edition=None, capture_autofix=False):# orchestrate_comprehensive_esperanto_text_replacementの引数をそのまま持って来た。

    # 文字列のリストを結合してから置換処理を実行 linesには\nが含まれていない状態の文字列群が格納されている。
    segment = ''.join(lines)# 202502変更
    result = orchestrate_comprehensive_esperanto_text_replacement(
    segment, placeholders_for_skipping_replacements, replacements_list_for_localized_string, 
    placeholders_for_localized_replacement, replacements_final_list, replacements_list_for_2char, format_type, reviewed_local_decompositions=reviewed_local_decompositions, assignment_edition=assignment_edition, capture_autofix=capture_autofix)# ここでメインの文字列(漢字)置換関数'orchestrate_comprehensive_esperanto_text_replacement'の実行!

    return result


def parallel_process(text: str, num_processes: int , 

    placeholders_for_skipping_replacements: List[str] , replacements_list_for_localized_string: List[Tuple[str, str, str]] , 
    placeholders_for_localized_replacement: List[str] , replacements_final_list: List[Tuple[str, str, str]] , 
    replacements_list_for_2char: List[Tuple[str, str, str]] , format_type: str, reviewed_local_decompositions: bool = False, explicit_occurrences=(), assignment_edition=None, capture_autofix=False):# orchestrate_comprehensive_esperanto_text_replacementの引数をそのまま持って来た。
    """
    与えられた text を行単位で分割し、'process_segment' をマルチプロセスで並列実行した結果を結合。
    """
    # Selected source offsets refer to the whole normalized document. Keep
    # that document intact instead of rebasing spans across worker segments.
    if explicit_occurrences:
        return orchestrate_comprehensive_esperanto_text_replacement(
            text, placeholders_for_skipping_replacements,
            replacements_list_for_localized_string,
            placeholders_for_localized_replacement, replacements_final_list,
            replacements_list_for_2char, format_type,
            reviewed_local_decompositions=reviewed_local_decompositions,
            explicit_occurrences=explicit_occurrences, assignment_edition=assignment_edition, capture_autofix=capture_autofix,
        )
    if num_processes <= 1:
        # ここで「シングルコアで orche～ を直呼び」する
        return orchestrate_comprehensive_esperanto_text_replacement(
            text,
            placeholders_for_skipping_replacements,
            replacements_list_for_localized_string,
            placeholders_for_localized_replacement,
            replacements_final_list,
            replacements_list_for_2char,
            format_type, reviewed_local_decompositions=reviewed_local_decompositions, assignment_edition=assignment_edition, capture_autofix=capture_autofix
        )
    
    lines = re.findall(r'.*?\n|.+$', text)# 202502変更 '\n'を末尾に残したまま分割。(split('\n')は、'\n'を消してしまう。)
    num_lines = len(lines)

    # 行数が 0または1 の場合は単純に処理して返す (エラー回避の安全策)
    # （text.split('\n')で空でも [""] になるため num_lines=1 になるケースが多いです）
    if num_lines <= 1:
        # 並列化の意味がほぼないので、そのまま処理
        return orchestrate_comprehensive_esperanto_text_replacement(
            text,
            placeholders_for_skipping_replacements,
            replacements_list_for_localized_string,
            placeholders_for_localized_replacement,
            replacements_final_list,
            replacements_list_for_2char,
            format_type, reviewed_local_decompositions=reviewed_local_decompositions, assignment_edition=assignment_edition, capture_autofix=capture_autofix
        )

    # 通常ケース: 行数が2以上
    lines_per_process = max(num_lines // num_processes, 1)
    # 各プロセスに割り当てる行のリストを決定
    ranges = [(i * lines_per_process, (i + 1) * lines_per_process) for i in range(num_processes)]
    # 最後に残り全部を割り当て
    ranges[-1] = (ranges[-1][0], num_lines)  # 最後のプロセスが残り全てを処理

    with multiprocessing.Pool(processes=num_processes) as pool:
        # 並列処理を実行
        results = pool.starmap(process_segment,
            [(lines[start:end],
                placeholders_for_skipping_replacements,replacements_list_for_localized_string,placeholders_for_localized_replacement,
                replacements_final_list,replacements_list_for_2char,format_type, reviewed_local_decompositions, assignment_edition, capture_autofix)
                for (start, end) in ranges])
    # 結果を結合
    if capture_autofix:
        return ''.join(x[0] for x in results), ''.join(x[1] for x in results)
    return ''.join(results)# 202502変更


## 追加

def apply_ruby_html_header_and_footer(processed_text: str, format_type: str) -> str:
    """
    指定された出力形式に応じて、processed_text に対するHTMLヘッダーとフッターを適用する。
    
    Args:
        processed_text (str): 既に生成された置換後のテキスト（HTMLの一部）。
        format_type (str): 出力形式。例えば、'HTML格式_Ruby文字_大小调整' など。
        
    Returns:
        str: ヘッダーとフッターが付加された最終的なHTMLテキスト。
    """
    if format_type in ('HTML格式_Ruby文字_大小调整','HTML格式_Ruby文字_大小调整_汉字替换'):
        # html形式におけるルビサイズの変更形式
        ruby_style_head="""<!DOCTYPE html>
<html lang="ja">
  <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>エスペラント語根分解ルビ注釈テキスト</title>
    <style>

    html, body {
      -webkit-text-size-adjust: 100%;
      -moz-text-size-adjust: 100%;
      -ms-text-size-adjust: 100%;
      text-size-adjust: 100%;
    }

  
      :root {
        --ruby-color: blue;
        --ruby-font-size: 0.5em;
      }
      html {
        font-size: 100%; /* 多くのブラウザは16px相当が標準 */
      }

      .text-M_M {
        font-size: 1rem!important; 
        font-family: Arial, sans-serif;
        line-height: 2.0 !important;  /* text-M_Mのline-heightとrubyのline-heightは一致させる必要がある。 */
        display: block; /* ブロック要素として扱う */
        position: relative;
      }
  
      /* ▼ ルビ（フレックスでルビを上に表示） */
      ruby {
        display: inline-flex;
        flex-direction: column;
        align-items: center;
        vertical-align: top !important;
        line-height: 2.0 !important;
        margin: 0 !important;
        padding: 0 !important;
        font-size: 1rem !important;
      }
  
      /* ▼ 追加マイナス余白（ルビサイズ別に上書き） */
      rt {
        display: block !important;
        font-size: var(--ruby-font-size);
        color: var(--ruby-color);
        line-height: 1.05;/*ルビを改行するケースにおけるルビの行間*/
        text-align: center;
        /* margin-top: 0.2em !important;   
        transform: translateY(0.4em) !important; */
      }
      rt.XXXS_S {
        --ruby-font-size: 0.3em;
        margin-top: -8.3em !important;/* ルビの高さ位置はここで調節する。 */
        transform: translateY(-0em) !important;
      }    
      rt.XXS_S {
        --ruby-font-size: 0.3em;
        margin-top: -7.2em !important;/* ルビの高さ位置はここで調節する。 */
        transform: translateY(-0em) !important;
      }
      rt.XS_S {
        --ruby-font-size: 0.3em;
        margin-top: -6.1em !important;
        transform: translateY(-0em) !important;
      }
      rt.S_S {
        --ruby-font-size: 0.4em;
        margin-top: -4.85em !important;
        transform: translateY(-0em) !important;
      }
      rt.M_M {
        --ruby-font-size: 0.5em;
        margin-top: -4.00em !important;
        transform: translateY(-0.0em) !important;
      }
      rt.L_L {
        --ruby-font-size: 0.6em; 
        margin-top: -3.55em !important;
        transform: translateY(-0.0em) !important;
      }
      rt.XL_L {
        --ruby-font-size: 0.7em;
        margin-top: -3.20em !important;
        transform: translateY(-0.0em) !important;
      }
      rt.XXL_L {
        --ruby-font-size: 0.8em;
        margin-top: -2.80em !important;
        transform: translateY(-0.0em) !important;
      }
  
    </style>
  </head>
  <body>
  <p class="text-M_M">
"""
        ruby_style_tail = "</p></body></html>"
    elif format_type in ('HTML格式','HTML格式_汉字替换'):
        ruby_style_head = """<style>
ruby rt {
    color: blue;
}
</style>
"""
        ruby_style_tail = "<br>"
    else:
        ruby_style_head = ""
        ruby_style_tail = ""
    
    return ruby_style_head + processed_text + ruby_style_tail


# --- 使用例 ---
# たとえば、既に生成済みの processed_text がある場合
# format_type = 'HTML格式_Ruby文字_大小调整'
# final_text = apply_ruby_style(processed_text, format_type)
# st.write(final_text)  # または st.components.v1.html(final_text, height=500)
