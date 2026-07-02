#!/bin/sh
# 手動でモデルを pull する補助スクリプト。
# 通常は docker compose 起動時に ollama-init が自動で実行するため不要。
# モデルを切り替えた後などに使う。
set -e

LLM_MODEL="${LLM_MODEL:-gemma3:4b}"
EMBED_MODEL="${EMBED_MODEL:-bge-m3}"

echo "Pulling LLM: ${LLM_MODEL}"
docker compose exec ollama ollama pull "${LLM_MODEL}"

echo "Pulling embedding model: ${EMBED_MODEL}"
docker compose exec ollama ollama pull "${EMBED_MODEL}"

echo "Done. Installed models:"
docker compose exec ollama ollama list
