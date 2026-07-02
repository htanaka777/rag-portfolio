"""文書の取り込み（インデックス構築）。

data_dir 配下の PDF / Word / Excel / テキストを読み込み、チャンク分割・埋め込みして
Qdrant に格納する。シンプルさを優先し、毎回コレクションを作り直す全再構築方式。
"""
import json
import os

import openpyxl
from llama_index.core import SimpleDirectoryReader, StorageContext, VectorStoreIndex
from llama_index.core.readers.base import BaseReader
from llama_index.core.schema import Document
from llama_index.readers.file import DocxReader, PyMuPDFReader

from .config import settings
from .store import (
    configure_llama_index,
    get_qdrant_client,
    get_vector_store,
)


class LabeledExcelReader(BaseReader):
    """列見出しを各セルに付与する Excel リーダー。

    既定の表読み込みは値だけを羅列するため、'7800 45' のように
    どの数値が何の列か分からなくなり LLM が回答できない。
    本リーダーは各行を「列名: 値, 列名: 値」形式にして意味を保持する。
    シートごとに 1 ドキュメントを生成し、メタデータにシート名を持たせる。
    """

    def load_data(self, file, extra_info=None):
        wb = openpyxl.load_workbook(file, data_only=True, read_only=True)
        documents = []
        for ws in wb.worksheets:
            rows = [r for r in ws.iter_rows(values_only=True) if any(c is not None for c in r)]
            if not rows:
                continue

            header = [str(c).strip() if c is not None else "" for c in rows[0]]
            n_cols = sum(1 for h in header if h)

            lines = []
            if n_cols >= 2:
                # 表形式：1行を「列名: 値」で表現
                for row in rows[1:]:
                    cells = [
                        f"{h}: {v}" if h else str(v)
                        for h, v in zip(header, row)
                        if v not in (None, "")
                    ]
                    if cells:
                        lines.append(", ".join(cells))
            else:
                # 単一列の自由記述：そのまま 1 行ずつ
                for row in rows:
                    for v in row:
                        if v not in (None, ""):
                            lines.append(str(v))

            text = f"シート「{ws.title}」\n" + "\n".join(lines)
            metadata = dict(extra_info or {})
            metadata["sheet_name"] = ws.title
            documents.append(Document(text=text, metadata=metadata))
        wb.close()
        return documents


# 取り込み対象の拡張子と専用リーダー
SUPPORTED_EXTS = [".pdf", ".docx", ".xlsx", ".txt", ".md"]

FILE_EXTRACTORS = {
    ".pdf": PyMuPDFReader(),
    ".docx": DocxReader(),
    ".xlsx": LabeledExcelReader(),
}

# ファイルごとの最終更新時刻を記録するステートファイル（JSON 形式）
_STATE_FILENAME = ".index_state.json"


def _state_path() -> str:
    return os.path.join(settings.data_dir, _STATE_FILENAME)


def _load_state() -> dict[str, float]:
    path = _state_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_state(state: dict[str, float]) -> None:
    with open(_state_path(), "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def _list_data_files() -> dict[str, float]:
    """data_dir 内の対象ファイルを {フルパス: mtime} で返す。"""
    result: dict[str, float] = {}
    for dirpath, _, filenames in os.walk(settings.data_dir):
        for fname in filenames:
            if os.path.splitext(fname)[1].lower() in SUPPORTED_EXTS:
                full = os.path.join(dirpath, fname)
                result[full] = os.path.getmtime(full)
    return result


def _delete_from_qdrant(filename: str) -> None:
    """指定ファイル名（basename）に対応するベクトルを Qdrant から削除する。"""
    from qdrant_client import models as qm

    client = get_qdrant_client()
    if not client.collection_exists(settings.qdrant_collection):
        return
    client.delete(
        collection_name=settings.qdrant_collection,
        points_selector=qm.FilterSelector(
            filter=qm.Filter(
                must=[qm.FieldCondition(key="file_name", match=qm.MatchValue(value=filename))]
            )
        ),
    )


def _reset_collection() -> None:
    """既存コレクションを削除して作り直しに備える。"""
    client = get_qdrant_client()
    if client.collection_exists(settings.qdrant_collection):
        client.delete_collection(settings.qdrant_collection)


def ingest() -> dict:
    """data_dir を再インデックスし、結果サマリを返す。"""
    configure_llama_index()

    data_dir = settings.data_dir
    if not os.path.isdir(data_dir):
        raise FileNotFoundError(f"データフォルダが見つかりません: {data_dir}")

    reader = SimpleDirectoryReader(
        input_dir=data_dir,
        recursive=True,
        required_exts=SUPPORTED_EXTS,
        file_extractor=FILE_EXTRACTORS,
        filename_as_id=True,
    )
    documents = reader.load_data()

    if not documents:
        return {"indexed_files": 0, "indexed_chunks": 0, "files": []}

    # 全再構築：既存コレクションを消してから作り直す
    _reset_collection()

    storage_context = StorageContext.from_defaults(vector_store=get_vector_store())
    index = VectorStoreIndex.from_documents(
        documents,
        storage_context=storage_context,
        show_progress=True,
    )

    # 取り込んだファイル名一覧（重複排除）
    files = sorted(
        {
            doc.metadata.get("file_name")
            or os.path.basename(doc.metadata.get("file_path", "") or "")
            for doc in documents
        }
        - {""}
    )

    # 生成チャンク数（ドキュメント -> ノードへ分割した総数）
    nodes = index._docstore.docs if hasattr(index, "_docstore") else {}
    chunk_count = len(nodes) if nodes else len(documents)

    # 次回の差分インデックスのために現在のファイル状態を記録
    _save_state(_list_data_files())

    return {
        "indexed_files": len(files),
        "indexed_chunks": chunk_count,
        "files": files,
    }


def ingest_incremental() -> dict:
    """変更・追加ファイルのみ再インデックス。削除ファイルはベクトルDBから除去する。

    初回実行（状態ファイルなし）は安全のため全再構築にフォールバックする。
    """
    configure_llama_index()

    data_dir = settings.data_dir
    if not os.path.isdir(data_dir):
        raise FileNotFoundError(f"データフォルダが見つかりません: {data_dir}")

    prev_state = _load_state()
    curr_files = _list_data_files()

    # 状態ファイルがない = 初回差分実行。既存データが残っている可能性があるため全再構築
    if not prev_state:
        _reset_collection()
        added_paths = list(curr_files.keys())
        modified_paths: list[str] = []
        deleted_paths: list[str] = []
    else:
        added_paths = [p for p in curr_files if p not in prev_state]
        modified_paths = [p for p in curr_files if p in prev_state and curr_files[p] != prev_state[p]]
        deleted_paths = [p for p in prev_state if p not in curr_files]

    # 削除ファイルのベクトルを Qdrant から除去
    for path in deleted_paths:
        _delete_from_qdrant(os.path.basename(path))

    # 変更ファイルの旧ベクトルを先に削除
    for path in modified_paths:
        _delete_from_qdrant(os.path.basename(path))

    changed = added_paths + modified_paths
    indexed_files: list[str] = []
    indexed_chunks = 0

    if changed:
        reader = SimpleDirectoryReader(
            input_files=changed,
            file_extractor=FILE_EXTRACTORS,
            filename_as_id=True,
        )
        documents = reader.load_data()

        if documents:
            storage_context = StorageContext.from_defaults(vector_store=get_vector_store())
            index = VectorStoreIndex.from_documents(
                documents,
                storage_context=storage_context,
                show_progress=True,
            )
            indexed_files = sorted(
                {
                    doc.metadata.get("file_name")
                    or os.path.basename(doc.metadata.get("file_path", "") or "")
                    for doc in documents
                }
                - {""}
            )
            nodes = index._docstore.docs if hasattr(index, "_docstore") else {}
            indexed_chunks = len(nodes) if nodes else len(documents)

    _save_state(curr_files)

    return {
        "indexed_files": len(indexed_files),
        "indexed_chunks": indexed_chunks,
        "files": indexed_files,
        "added": len(added_paths),
        "modified": len(modified_paths),
        "deleted": len(deleted_paths),
    }


def list_indexed_files() -> list[str]:
    """Qdrant に格納済みのファイル名一覧を返す。"""
    client = get_qdrant_client()
    if not client.collection_exists(settings.qdrant_collection):
        return []

    filenames: set[str] = set()
    offset = None
    while True:
        points, offset = client.scroll(
            collection_name=settings.qdrant_collection,
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        for p in points:
            payload = p.payload or {}
            name = payload.get("file_name")
            if name:
                filenames.add(name)
        if offset is None:
            break

    return sorted(filenames)
