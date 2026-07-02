"""RAG 問い合わせ UI (Streamlit)。

API バックエンドにチャット形式で問い合わせ、回答と出典を表示する。
"""
import os

import requests
import streamlit as st

API_BASE_URL = os.environ.get("API_BASE_URL", "http://api:8000")
LLM_MODEL = os.environ.get("LLM_MODEL", "gemma3:4b")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "bge-m3")
REQUEST_TIMEOUT = 600  # CPU 実行は応答が長い場合があるため余裕を持たせる

st.set_page_config(page_title="社内ドキュメント RAG", page_icon="📚", layout="centered")


def api_get(path: str):
    return requests.get(f"{API_BASE_URL}{path}", timeout=30)


def api_post(path: str, json: dict, timeout: int = REQUEST_TIMEOUT):
    return requests.post(f"{API_BASE_URL}{path}", json=json, timeout=timeout)


# ---------- サイドバー ----------
with st.sidebar:
    st.header("⚙️ 管理")

    st.caption("使用モデル")
    st.code(f"LLM:   {LLM_MODEL}\nEmbed: {EMBED_MODEL}", language="text")

    # ヘルスチェック
    try:
        health = api_get("/health").json()
        indexed = health.get("collection_exists", False)
        st.success("API: 接続OK")
        st.caption(f"インデックス: {'作成済み ✅' if indexed else '未作成 ⚠️'}")
    except Exception as e:  # noqa: BLE001
        st.error(f"API に接続できません: {e}")

    st.divider()

    st.caption("全体: 全ファイルを再構築 / 差分: 変更・追加分のみ更新")

    if st.button("📥 全体インデックス（全再構築）", use_container_width=True):
        with st.spinner("data フォルダを取り込み中…（初回は時間がかかります）"):
            try:
                res = api_post("/ingest", json={}, timeout=1800)
                if res.ok:
                    data = res.json()
                    st.success(
                        f"取り込み完了: {data['indexed_files']} ファイル / "
                        f"{data['indexed_chunks']} チャンク"
                    )
                else:
                    st.error(f"失敗: {res.json().get('detail', res.text)}")
            except Exception as e:  # noqa: BLE001
                st.error(f"エラー: {e}")

    if st.button("🔄 差分インデックス（変更分のみ）", use_container_width=True):
        with st.spinner("変更ファイルを確認して取り込み中…"):
            try:
                res = api_post("/ingest/incremental", json={}, timeout=1800)
                if res.ok:
                    data = res.json()
                    added = data.get("added", 0)
                    modified = data.get("modified", 0)
                    deleted = data.get("deleted", 0)
                    chunks = data.get("indexed_chunks", 0)
                    if added + modified + deleted == 0:
                        st.info("変更ファイルなし（インデックス更新不要）")
                    else:
                        st.success(
                            f"差分取り込み完了: 追加 {added} / 更新 {modified} / 削除 {deleted} ファイル"
                            f"（{chunks} チャンク生成）"
                        )
                else:
                    st.error(f"失敗: {res.json().get('detail', res.text)}")
            except Exception as e:  # noqa: BLE001
                st.error(f"エラー: {e}")

    # 取り込み済みファイル一覧
    try:
        docs = api_get("/documents").json()
        st.caption(f"取り込み済みファイル（{docs['count']} 件）")
        if docs["files"]:
            for f in docs["files"]:
                st.markdown(f"- {f}")
        else:
            st.caption("（まだありません）")
    except Exception:  # noqa: BLE001
        pass

    st.divider()
    if st.button("🗑️ 会話をクリア", use_container_width=True):
        st.session_state.messages = []
        st.rerun()


# ---------- メイン: チャット ----------
st.title("📚 社内ドキュメント RAG")
st.caption(
    "data フォルダ内の PDF / Excel / Word / テキストを根拠に、日本語で回答します。"
)

if "messages" not in st.session_state:
    st.session_state.messages = []

# 履歴の描画
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("sources"):
            with st.expander(f"🔎 出典 {len(msg['sources'])} 件"):
                for i, s in enumerate(msg["sources"], 1):
                    loc = f"（{s['location']}）" if s.get("location") else ""
                    score = f" / 類似度 {s['score']}" if s.get("score") is not None else ""
                    st.markdown(f"**{i}. {s['filename']}**{loc}{score}")
                    st.caption(s["snippet"])

# 入力
if prompt := st.chat_input("質問を入力してください（例：有給休暇は何日もらえますか？）"):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("検索して回答を生成中…"):
            try:
                res = api_post("/query", json={"question": prompt})
                if res.ok:
                    data = res.json()
                    answer = data["answer"]
                    sources = data.get("sources", [])
                    st.markdown(answer)
                    if sources:
                        with st.expander(f"🔎 出典 {len(sources)} 件"):
                            for i, s in enumerate(sources, 1):
                                loc = f"（{s['location']}）" if s.get("location") else ""
                                score = (
                                    f" / 類似度 {s['score']}"
                                    if s.get("score") is not None
                                    else ""
                                )
                                st.markdown(f"**{i}. {s['filename']}**{loc}{score}")
                                st.caption(s["snippet"])
                    st.session_state.messages.append(
                        {"role": "assistant", "content": answer, "sources": sources}
                    )
                else:
                    detail = res.json().get("detail", res.text)
                    st.error(f"エラー: {detail}")
                    st.session_state.messages.append(
                        {"role": "assistant", "content": f"⚠️ {detail}"}
                    )
            except Exception as e:  # noqa: BLE001
                st.error(f"エラー: {e}")
