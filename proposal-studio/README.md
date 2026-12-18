# 企画書スタジオ

コードを調べて企画書を作り、Toの生成ZIPも開いて編集できる独立Webアプリです。Python 3.10以上が必要です。

```sh
python -m pip install -r requirements.txt
python -m uvicorn studio.server:app --host 127.0.0.1 --port 8769
```

http://127.0.0.1:8769/ を開きます。「保存」はこのブラウザーへの保存です。共有や長期保管にはZIP出力を使います。解析用のソース本文はサーバーへ送信しますが、サーバーとブラウザーの保存先には解析結果だけを残します。解析対象のコードは実行しません。

## 解析できる言語

| 言語 | 拡張子 | 追加の検出例 |
| --- | --- | --- |
| Python | .py | クラス、関数、継承、定数パスのHTTPデコレーター |
| Rust | .rs | struct、enum、trait、impl、Axum風ルート |
| Kotlin | .kt | クラス、インターフェース、Ktor風ルート、Spring注釈 |
| JavaScript | .js、.jsx、.mjs、.cjs | JSXコンポーネント、Express風ルート、定型Next.js App Router |
| TypeScript | .ts、.tsx、.mts、.cts | 型・インターフェース、TSX、定型Next.js App Router |
| Go | .go | struct、interface、関数、net/httpや定型ルーターのルート |
| Java | .java | class、interface、record、Springのマッピング注釈 |
| C# | .cs | class、interface、record、ASP.NETの属性・Minimal API候補 |
| C | .c、.h | 構造体、列挙体、関数、include |
| C++ | .cpp、.cc、.cxx、.hpp、.hh、.hxx | class、継承、関数、include。C++構文の .h も対応 |

コードに現れる宣言を、ファイル名と行番号付きで記録します。フレームワーク固有の接頭辞、実行時のルート登録、認可の挙動、装置の環境条件は、解析候補を見ながら確認してください。解析結果から企画書の設計クラスやAPI候補を選んで追加できます。C/C++のマクロ展開やリンク解析は行いません。解析対象は1ファイル64 KiB、1つの企画書に100ファイルまでです。フォルダー解析は選択した対応拡張子のファイルを分割送信します。

## セキュリティ・IoTの企画

「前提・異常時・運用」でテーマを選びます。

- セキュリティでは、守る資産、認証・権限境界・ログ・監査、異常時の判断、運用負荷と責任分界を整理します。
- IoTでは、設置環境、温湿度・電源・精度、通信断や再送、設定変更・更新・交換、電力や費用と即時性の関係を整理します。
- 共通項目に、正常時、リスク、検知、復旧、保守、トレードオフ、受け入れ条件があります。未入力項目はMarkdownで「要確認」と表示されます。
- 「To用の企画書本文に反映」を押すと記入済みの設計を企画書の背景・概要に追加します。本文の反映部分はボタンを押すたび更新されます。To用JSONでも読めます。

## Toとの受け渡し

Toが生成したZIP、または `proposal.json` を「ZIP・JSONを開く」から読み込みます。ZIPでは設計用のJSONだけを読み込みます。元の設計、状態遷移、ハードウェア、タイミングなどは企画書のデータとして保持されます。生成コードの起動はTo側の手順に従ってください。

| 出力 | 内容 |
| --- | --- |
| `proposal.json` | Toと共通の企画書形式。既存Toの保存APIには `document` を渡します |
| `PROPOSAL.md` | 人が確認する企画書 |
| `analysis.json` | 全対応言語の出典付き解析データ |
| `SOURCE_ANALYSIS.md` | 解析結果と確認事項のMarkdown |
| `planning.json`・`PLANNING.md` | 前提・異常時・運用の構造データとレビュー用Markdown |

独立アプリのZIPは上記6ファイルと `design/` のSVGを収録し、このアプリで開き直せます。「設計一覧」で状態遷移、機器構成、層別クラス、シーケンス、タイミング図を企画書の保存データから再描画できます。既存Toの編集画面にZIPを自動で読み込む機能はありません。Toに戻す場合は、編集対象プロジェクトで `GET /api/knowledge/projects/{pid}` から現在の版番号を取得し、編集者の認証で `PUT /api/knowledge/projects/{pid}` に `{"version": 現在の版番号, "document": proposal.json の document}` を送ります。To側で受け取ったあと、通常どおり生成できます。

## フォルダー構成

```text
proposal-studio/
├── README.md
├── requirements.txt
├── studio/
│   ├── server.py               # 独立起動、API、静的画面
│   ├── interchange.py          # ToのZIP/JSONの読み込み・出力
│   ├── planning.py             # 前提・異常時・運用のテーマ
│   ├── source_analysis.py      # 既存3言語と共通の解析結果
│   ├── additional_languages.py # 追加7言語の構文木からの抽出
│   ├── facts.py               # 多言語の解析結果
│   ├── to_compat/              # To文書形式の互換モデル
│   └── static/                 # HTML、CSS、JavaScript
└── tests/
```

`studio/to_compat/` のモデルは Toの配布版から取り込んでいます。多言語の解析結果は `analysis.json` に置き、To用文書形式を拡張せずに連携できます。Python・Rust・Kotlinの基本解析はToの解析コードを出発点にしています。

## テスト

```sh
python -m pip install pytest httpx
python -m pytest -q
```
