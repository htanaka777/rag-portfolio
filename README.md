# 📚 ローカル文書 RAG システム（PDF / Excel / Word / テキスト対応）

フォルダに置いた **PDF・Excel・Word・テキスト**を取り込み、ローカル LLM（**Gemma**）に
**日本語で質問**できる RAG（Retrieval-Augmented Generation）システムです。

- **すべてローカルで完結** — 外部 API・クラウドにデータを一切送信しません
- **`docker compose up` 一発で起動** — 面倒な環境構築は不要
- **出典付きで回答** — どのファイルのどの箇所を根拠にしたかを必ず表示

> 機密文書を社外に出さずに「社内ナレッジ検索 AI」を構築したい、という用途を想定したポートフォリオ作品です。

## 目次

1. [クイックスタート](#-クイックスタート)
2. [画面と使い方](#-画面と使い方)
3. [API リファレンス](#-api-リファレンス)
4. [アーキテクチャ](#-アーキテクチャ)
5. [設定](#-設定env)
6. [パフォーマンス（GPU）](#-パフォーマンスについて)
7. [トラブルシューティング](#-トラブルシューティング)
8. [技術スタック](#-技術スタック)
9. [ディレクトリ構成](#-ディレクトリ構成)
10. [今後の拡張](#-今後の拡張ロードマップ)

---

## 🚀 クイックスタート

**前提**: Docker Desktop（または Docker + Docker Compose）。
初回はモデルのダウンロードに数 GB の通信が発生します。

以下のコマンドは macOS / Linux / Windows PowerShell 共通です。

### 1. 起動する

```bash
cp .env.example .env          # 設定ファイルを用意（そのままでOK）
docker compose up -d --build  # 初回はビルド + モデル取得で時間がかかります

docker compose logs -f ollama-init   # "Models ready." と出たら準備完了
```

### 2. 文書を置く

`data/` フォルダに PDF / Excel / Word / テキストを置きます。
まずはサンプルで試す場合：

```bash
cp sample_docs/* data/
```

### 3. ブラウザで質問する

http://localhost:8501 を開き、

1. サイドバーの **「📥 全体インデックス」** を押して文書を取り込む
2. チャット欄に質問を入力する

**質問の例**（サンプル文書の場合）：

- 「有給休暇は何日もらえますか？」
- 「ワイヤレスイヤホン WX-10 の単価と在庫数は？」
- 「6月の定例会議で決まったことは？」

---

## 💬 画面と使い方

| 画面                           | URL                        |
|--------------------------------|----------------------------|
| 問い合わせ UI（Streamlit）     | http://localhost:8501      |
| API ドキュメント（Swagger UI） | http://localhost:8000/docs |

### インデックスの更新（サイドバーのボタン）

| ボタン           | 動作                                   | 使いどころ            |
|------------------|----------------------------------------|-----------------------|
| 全体インデックス | `data/` の全ファイルを取り込み直す     | 初回・設定変更後      |
| 差分インデックス | 追加・更新・削除されたファイルのみ反映 | 2回目以降の文書更新時 |

差分インデックスはファイルの更新日時を記録しておき、変わったものだけを処理するため、
文書が増えても高速に更新できます。

### 回答の見方

回答の下の「🔎 出典」を開くと、根拠にしたファイル名・該当箇所（ページ / シート名）・
類似度・本文の抜粋が確認できます。文書に書かれていないことを質問した場合は、
推測せずに「提供された資料からは分かりません」と答えます。

---

## 🔌 API リファレンス

UI を使わずに API 直接でも操作できます。

| メソッド | パス                  | 説明                                   |
|----------|-----------------------|----------------------------------------|
| `GET`    | `/health`             | 稼働確認・使用モデル・インデックス有無 |
| `POST`   | `/ingest`             | `data/` を全再インデックス（全再構築） |
| `POST`   | `/ingest/incremental` | 変更・追加ファイルのみ再インデックス   |
| `GET`    | `/documents`          | 取り込み済みファイル一覧               |
| `POST`   | `/query`              | 質問に出典付きで回答                   |

### 取り込み

macOS / Linux / Git Bash:

```bash
curl -X POST http://localhost:8000/ingest               # 全体
curl -X POST http://localhost:8000/ingest/incremental   # 差分
```

Windows PowerShell:

```powershell
Invoke-RestMethod -Uri http://localhost:8000/ingest -Method Post               # 全体
Invoke-RestMethod -Uri http://localhost:8000/ingest/incremental -Method Post   # 差分
```

### 質問

macOS / Linux / Git Bash:

```bash
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "有給休暇は何日もらえますか？"}'
```

Windows PowerShell:

```powershell
$body = @{ question = "有給休暇は何日もらえますか？" } | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8000/query -Method Post `
  -ContentType "application/json; charset=utf-8" -Body $body
```

レスポンス例:

```json
{
  "answer": "入社初年度は10日付与され、勤続年数に応じて増え、6年6か月以降は年20日が上限です。",
  "sources": [
    { "filename": "社内FAQ.txt", "location": null, "score": 0.82,
      "snippet": "Q. 有給休暇は何日付与されますか？ A. 入社初年度は10日付与されます。…" }
  ]
}
```

---

## 🏗 アーキテクチャ

Docker Compose 上の 4 サービスで構成しています。

```
   +--------------+          +--------------+          +--------------+
   |      ui      |  query   |     api      |  search  |    qdrant    |
   |  Streamlit   | -------> |  FastAPI +   | -------> |  Vector DB   |
   |  (Chat UI)   | <------- |  LlamaIndex  | <------- |              |
   +--------------+  answer  +------+-------+  chunks  +--------------+
                                    |
                                    |  embed / generate
                                    v
                            +--------------+
                            |    ollama    |
                            |  Gemma 3 +   |
                            |    bge-m3    |
                            +--------------+

   ※ api は ./data 内の文書（PDF / Excel / Word / テキスト）を読み込んでインデックス化します。
```

| サービス | 役割                                 | 技術                 |
|----------|--------------------------------------|----------------------|
| `ui`     | チャット形式の問い合わせ画面         | Streamlit            |
| `api`    | 取り込み・検索・回答生成の REST API  | FastAPI + LlamaIndex |
| `qdrant` | ベクトル検索データベース             | Qdrant               |
| `ollama` | LLM(Gemma) と埋め込み(bge-m3) の実行 | Ollama               |

### 処理フロー

1. **取り込み**：`data/` の文書を読み込み → チャンク分割 → `bge-m3` で埋め込み → Qdrant に保存
2. **問い合わせ**：質問を埋め込み → Qdrant で類似チャンクを検索 → Gemma が文脈をもとに回答 → 出典付きで返却

### 工夫した点

- **Excel の表データ対策** — 既定の読み込みでは「7800 45」のような数値の羅列になり、
  どれが単価でどれが在庫か LLM が判別できません。本システムは列見出しを各セルに付与する
  独自リーダー（`商品名: ワイヤレスイヤホン WX-10, 単価(円): 7800, 在庫数: 45`）で取り込み、
  表データでも正確に回答できるようにしています。
- **ハルシネーション対策** — 回答は必ず出典付き。文脈に答えがない場合は「分かりません」と
  答えるようシステムプロンプトで制御しています。

---

## ⚙️ 設定（`.env`）

| 変数                           | 既定値       | 説明                                                        |
|--------------------------------|--------------|-------------------------------------------------------------|
| `LLM_MODEL`                    | `gemma3:4b`  | 生成に使う LLM。軽量化は `gemma3:1b`、高品質は `gemma3:12b` |
| `EMBED_MODEL`                  | `bge-m3`     | 埋め込みモデル（日本語対応）                                |
| `QDRANT_COLLECTION`            | `documents`  | ベクタDBのコレクション名                                    |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `512` / `64` | チャンク分割サイズ                                          |
| `TOP_K`                        | `4`          | 検索で取得するチャンク数                                    |
| `REQUEST_TIMEOUT`              | `300`        | LLM 生成のタイムアウト（秒）                                |

### モデルを切り替える

```bash
# .env の LLM_MODEL を変更後、モデルを取得して API を再起動
docker compose exec ollama ollama pull gemma3:1b
docker compose restart api
```

### 別フォルダの文書を使う

`docker-compose.yml` の `api` サービスのマウント左側を、使いたいフォルダに変更します。

```yaml
    volumes:
      - C:/path/to/your/docs:/data   # ← 任意の実フォルダに差し替え
```

---

## ⚡ パフォーマンスについて

本構成は移植性を重視して **CPU 実行**を前提にしています。応答速度はマシンとモデルサイズに依存します。

- 体感を軽くしたい場合は `.env` で `LLM_MODEL=gemma3:1b` に変更
- **NVIDIA GPU** がある場合は、`docker-compose.yml` の `ollama` サービスに以下を追加して高速化できます：

  ```yaml
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]
  ```

- **AMD GPU** で高速化したい場合は、Ollama をホスト OS にネイティブ導入して GPU を使い、
  `.env` の `OLLAMA_BASE_URL` をホスト（例: `http://host.docker.internal:11434`）に向けてください。

---

## ❓ トラブルシューティング

| 症状                                       | 原因と対処                                                                                            |
|--------------------------------------------|-------------------------------------------------------------------------------------------------------|
| PowerShell で `curl -X POST` がエラー      | PowerShell の `curl` は別コマンドの別名。`Invoke-RestMethod` か `curl.exe` を使う（上記の例参照）     |
| ポート 11434 が競合する                    | ホストに Ollama を直接インストール済みの場合に発生。本構成はコンテナ側を **11435** で公開して回避済み |
| 回答が遅い                                 | CPU 実行のため。`LLM_MODEL=gemma3:1b` に変更するか、GPU 利用（上記参照）を検討                        |
| 「提供された資料からは分かりません」ばかり | 文書が未取り込みの可能性。サイドバーの取り込み済みファイル一覧か `GET /documents` で確認              |

---

## 🛠 技術スタック

- **LLM 実行基盤**: Ollama（Gemma）
- **RAG フレームワーク**: LlamaIndex
- **ベクタDB**: Qdrant
- **バックエンド**: FastAPI / Pydantic
- **フロントエンド**: Streamlit
- **文書パーサ**: PyMuPDF(PDF) / docx2txt(Word) / openpyxl + 独自の列見出し付与リーダー(Excel)
- **インフラ**: Docker Compose

---

## 📂 ディレクトリ構成

```
rag-portfolio/
├─ docker-compose.yml      # 全サービス定義
├─ .env.example            # 設定の雛形
├─ data/                   # ← ここに元データを置く
├─ sample_docs/            # 動作確認用サンプル
├─ api/                    # FastAPI + LlamaIndex バックエンド
│  └─ app/
│     ├─ main.py           # エンドポイント
│     ├─ config.py         # 設定
│     ├─ store.py          # LlamaIndex / Qdrant セットアップ
│     ├─ ingest.py         # 取り込み（全体 / 差分）
│     ├─ rag.py            # 検索 + 生成
│     └─ models.py         # スキーマ
└─ ui/
   └─ app.py               # Streamlit チャット
```

