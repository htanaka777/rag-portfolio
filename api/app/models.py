"""API のリクエスト / レスポンススキーマ。"""
from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    question: str = Field(..., description="ユーザーからの質問")
    top_k: int | None = Field(None, description="検索する文書チャンク数（未指定なら既定値）")


class Source(BaseModel):
    filename: str = Field(..., description="出典ファイル名")
    location: str | None = Field(None, description="ページ番号やシート名などの位置情報")
    score: float | None = Field(None, description="検索スコア（類似度）")
    snippet: str = Field(..., description="該当箇所の抜粋")


class QueryResponse(BaseModel):
    answer: str
    sources: list[Source]


class IngestResponse(BaseModel):
    indexed_files: int = Field(..., description="取り込んだファイル数")
    indexed_chunks: int = Field(..., description="生成したチャンク数")
    files: list[str] = Field(default_factory=list, description="取り込んだファイル名一覧")


class IngestIncrementalResponse(BaseModel):
    indexed_files: int = Field(..., description="追加・更新したファイル数")
    indexed_chunks: int = Field(..., description="生成したチャンク数")
    files: list[str] = Field(default_factory=list, description="追加・更新したファイル名一覧")
    added: int = Field(..., description="新規追加ファイル数")
    modified: int = Field(..., description="変更ファイル数")
    deleted: int = Field(..., description="削除ファイル数")


class DocumentsResponse(BaseModel):
    files: list[str]
    count: int


class HealthResponse(BaseModel):
    status: str
    llm_model: str
    embed_model: str
    collection_exists: bool
