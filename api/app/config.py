"""アプリ設定。環境変数 / .env から読み込む。"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # モデル
    llm_model: str = "gemma3:4b"
    embed_model: str = "bge-m3"

    # 接続先
    ollama_base_url: str = "http://ollama:11434"
    qdrant_url: str = "http://qdrant:6333"
    qdrant_collection: str = "documents"

    # 取り込み・検索
    data_dir: str = "/data"
    chunk_size: int = 512
    chunk_overlap: int = 64
    top_k: int = 4

    # LLM 生成タイムアウト（秒）。CPU 実行は長めに。
    request_timeout: int = 300

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
