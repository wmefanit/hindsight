# hs

HS product layer on top of Hindsight library.

Scope now:
- `/save`: retain normalized transcript block into Hindsight
- `/recall`: query with recent message window, return facts + source ids + prompt text
- `/show`: fetch source transcript by source ids

Notes:
- Single service. No separate Hindsight HTTP server.
- HS initializes `MemoryEngine` in-process.
- Keep Pi session state in sidecar `*.hs.jsonl`
- Do not add doc-view/title-summary layer yet
- Use Hindsight as raw fact engine
- Recall only uses recent fixed rounds, not whole session

## Run

```bash
cd /mnt/data/code/hindsight/hs
cp .env.example .env
python -m uvicorn hs.app:app --host 0.0.0.0 --port 8890
```

## API

### POST /save
Input: normalized transcript block

### POST /recall
Input: recent message window
Output: `text` + `facts[]` with `source_id`

### POST /show
Input: `source_ids[]`
Output: source transcript
