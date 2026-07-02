"""問い合わせ（検索 + 生成）。

Qdrant に格納済みのインデックスから関連チャンクを検索し、Gemma で回答を生成する。
回答とあわせて出典（ファイル名・位置・スコア・抜粋）を返す。
"""
from llama_index.core import VectorStoreIndex

from .config import settings
from .store import collection_exists, configure_llama_index, get_vector_store


def _extract_location(metadata: dict) -> str | None:
    """メタデータからページ番号やシート名など人間が読める位置情報を取り出す。"""
    for key in ("page_label", "page", "source", "sheet_name", "sheet"):
        value = metadata.get(key)
        if value not in (None, ""):
            label = "ページ" if key in ("page_label", "page") else "シート"
            return f"{label} {value}"
    return None


def query(question: str, top_k: int | None = None) -> dict:
    """質問に回答し、出典付きの結果を返す。"""
    if not collection_exists():
        raise RuntimeError(
            "インデックスが未作成です。先に /ingest を実行してください。"
        )

    configure_llama_index()
    k = top_k or settings.top_k

    index = VectorStoreIndex.from_vector_store(vector_store=get_vector_store())
    query_engine = index.as_query_engine(similarity_top_k=k)

    response = query_engine.query(question)

    sources = []
    for node_with_score in response.source_nodes:
        node = node_with_score.node
        metadata = node.metadata or {}
        text = node.get_content() or ""
        snippet = text.strip().replace("\n", " ")
        if len(snippet) > 300:
            snippet = snippet[:300] + "…"
        sources.append(
            {
                "filename": metadata.get("file_name", "不明"),
                "location": _extract_location(metadata),
                "score": (
                    round(float(node_with_score.score), 4)
                    if node_with_score.score is not None
                    else None
                ),
                "snippet": snippet,
            }
        )

    return {
        "answer": str(response).strip(),
        "sources": sources,
    }
