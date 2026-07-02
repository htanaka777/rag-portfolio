"""LlamaIndex / Qdrant の共通セットアップ。

LLM・埋め込みモデル・チャンク分割器をグローバル Settings に登録し、
Qdrant をベクタストアとして使うための補助関数を提供する。
"""
from functools import lru_cache

import qdrant_client
from llama_index.core import Settings as LISettings
from llama_index.core.node_parser import SentenceSplitter
from llama_index.embeddings.ollama import OllamaEmbedding
from llama_index.llms.ollama import Ollama
from llama_index.vector_stores.qdrant import QdrantVectorStore

from .config import settings


@lru_cache(maxsize=1)
def get_qdrant_client() -> qdrant_client.QdrantClient:
    """Qdrant 同期クライアント（プロセス内で使い回す）。"""
    return qdrant_client.QdrantClient(url=settings.qdrant_url)


def configure_llama_index() -> None:
    """LLM・埋め込み・チャンク分割器をグローバル Settings に登録する。"""
    LISettings.llm = Ollama(
        model=settings.llm_model,
        base_url=settings.ollama_base_url,
        request_timeout=settings.request_timeout,
        # 日本語で根拠を示して答えるためのシステムプロンプト
        system_prompt=(
            "あなたは社内ドキュメントに基づいて回答する日本語アシスタントです。"
            "提供された文脈（context）の情報のみを根拠として、簡潔かつ正確に日本語で回答してください。"
            "文脈に答えが含まれない場合は、推測せず『提供された資料からは分かりません』と答えてください。"
        ),
    )
    LISettings.embed_model = OllamaEmbedding(
        model_name=settings.embed_model,
        base_url=settings.ollama_base_url,
    )
    LISettings.node_parser = SentenceSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )


def get_vector_store() -> QdrantVectorStore:
    """Qdrant ベクタストアを返す。"""
    return QdrantVectorStore(
        client=get_qdrant_client(),
        collection_name=settings.qdrant_collection,
    )


def collection_exists() -> bool:
    """対象コレクションが存在するか。"""
    try:
        return get_qdrant_client().collection_exists(settings.qdrant_collection)
    except Exception:
        return False
