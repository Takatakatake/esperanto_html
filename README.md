# Vere aŭ fantazie とエスペラント変換ツール

『Vere aŭ fantazie』は[読本](https://takatakatake.github.io/esperanto_html/vere-aux-fantazie/)と[中国語注釈版](https://takatakatake.github.io/esperanto_html/vere_aux_fantazie_kun_cxinaj_anotacioj/)から読めます。書籍のHTMLは、それぞれの制作時に保存したものです。

## 現在の漢字割り当てで変換する

[日本語版の変換アプリ](https://esperanto-radiko-cjk-annotator.streamlit.app/)は、一般公開時から同じURLで利用できます。このリポジトリにも日本語版を同梱しています。現在の漢字割り当てと固定旧版を画面で切り替えられます。参照表は[漢字割り当て一覧](https://takatakatake.github.io/kanji_assign/)でも確認できます。

リポジトリ直下で次を実行してください。

```sh
python -m pip install -r requirements.txt
python -m streamlit run Esperanto-Kanji-Ruby-JA/main.py
```

同梱アプリの変換処理と辞書は[一般公開版の確定コミット](https://github.com/Takatakatake/esperanto-radiko-cjk-annotator/tree/0905f7dabf64879345b5a54f956ffa478e8bec3a)に対応します。「最新データのダウンロード」は、表示中の版で使われるこのリポジトリ内のデータを配布します。

## 読本制作時の変換を再現する

2026年7月26日の日本語注釈・分解設定・手動補正・漢字辞書・プログラムは `book_tools/Esperanto-Kanji-Ruby-JA/` に収録しています。当時のリポジトリ直下から起動した場合と同じ設定で使うには、現在のリポジトリ直下から次を実行してください。

```sh
cd book_tools
python -m pip install -r Esperanto-Kanji-Ruby-JA/requirements.txt
python -m streamlit run Esperanto-Kanji-Ruby-JA/main.py
```

制作時のアプリのダウンロード画面には、一般用最新版へのリンクが含まれます。制作時のデータそのものは[保存した7月26日のファイル一式](https://github.com/Takatakatake/esperanto_html/tree/e6317f284b9b464c3b82762fc3b2d79e5fc0863f/Esperanto-Kanji-Ruby-JA)からも取得できます。
