"""FastAPI エントリポイント。

エンドポイント:
  GET  /health     稼働確認
  POST /ingest     data_dir を再インデックス
  GET  /documents  取り込み済みファイル一覧
  POST /query      質問に出典付きで回答
"""
import logging

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from .config import settings
from .ingest import ingest, ingest_incremental, list_indexed_files
from .models import (
    DocumentsResponse,
    HealthResponse,
    IngestIncrementalResponse,
    IngestResponse,
    QueryRequest,
    QueryResponse,
)
from .rag import query
from .store import collection_exists

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("rag-api")


class UTF8JSONResponse(JSONResponse):
    """Content-Type に charset=utf-8 を明示するレスポンス。

    既定の JSONResponse は charset 未指定のため、PowerShell の
    Invoke-RestMethod が日本語を Latin-1 として誤読し文字化けする。
    """

    media_type = "application/json; charset=utf-8"


app = FastAPI(
    title="RAG Portfolio API",
    description="ローカル文書(PDF/Excel/Word/テキスト)に対する RAG 問い合わせ API",
    version="1.0.0",
    default_response_class=UTF8JSONResponse,
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        llm_model=settings.llm_model,
        embed_model=settings.embed_model,
        collection_exists=collection_exists(),
    )


@app.post("/ingest", response_model=IngestResponse)
def run_ingest() -> IngestResponse:
    try:
        result = ingest()
    except FileNotFoundError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("ingest failed")
        raise HTTPException(status_code=500, detail=f"取り込みに失敗しました: {e}")
    return IngestResponse(**result)


@app.post("/ingest/incremental", response_model=IngestIncrementalResponse)
def run_ingest_incremental() -> IngestIncrementalResponse:
    try:
        result = ingest_incremental()
    except FileNotFoundError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("incremental ingest failed")
        raise HTTPException(status_code=500, detail=f"差分取り込みに失敗しました: {e}")
    return IngestIncrementalResponse(**result)


@app.get("/documents", response_model=DocumentsResponse)
def documents() -> DocumentsResponse:
    files = list_indexed_files()
    return DocumentsResponse(files=files, count=len(files))


@app.post("/query", response_model=QueryResponse)
def run_query(req: QueryRequest) -> QueryResponse:
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="question が空です。")
    try:
        result = query(req.question, req.top_k)
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("query failed")
        raise HTTPException(status_code=500, detail=f"問い合わせに失敗しました: {e}")
    return QueryResponse(**result)
