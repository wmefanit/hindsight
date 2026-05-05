# `.hs.jsonl` sidecar format

One Pi session file:

```text
2026-05-05T00-54-39-760Z_xxx.jsonl
2026-05-05T00-54-39-760Z_xxx.hs.jsonl
```

Minimal checkpoint event:

```json
{"type":"hs_checkpoint","version":1,"last_saved_entry_id":"982ecabb","saved_at":"2026-05-05T03:10:00Z"}
```

Rules:
- append only
- read last `hs_checkpoint`
- checkpoint anchors to Pi entry id, not round number
- if missing or compacted away: fallback to recent fixed rounds
