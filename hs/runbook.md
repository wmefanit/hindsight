# hs runbook

## Start hs

Single service. HS loads Hindsight `MemoryEngine` in-process.

Note: `HINDSIGHT_API_RERANKER_PROVIDER=rrf` uses pure algorithmic reranking, avoids local model dependency.
For current `emb2` gateway, use OpenAI-compatible embeddings with `HINDSIGHT_API_EMBEDDINGS_OPENAI_OUTPUT_DIMENSIONS=1536` to stay under pgvector HNSW 2000-dim limit.

```bash
cd /mnt/data/code/hindsight
export $(grep -v '^#' hs/.env | xargs)
python -m uvicorn hs.app:app --host 0.0.0.0 --port 8890
```

## Verify

```bash
curl http://127.0.0.1:8890/health
```

## API smoke

```bash
curl -X POST http://127.0.0.1:8890/save \
  -H 'content-type: application/json' \
  -d '{
    "context":"learnings",
    "messages":[
      {"ts":"2026-05-05T10:00:00Z","role":"user","content":"auth tests fail in CI"},
      {"ts":"2026-05-05T10:00:03Z","role":"assistant","content":"looks like TEST_DATABASE_URL missing"}
    ]
  }'
```
