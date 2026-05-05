import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

load_dotenv()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Message(BaseModel):
    ts: str | None = None
    role: Literal["user", "assistant", "tool"]
    content: str


class SaveRequest(BaseModel):
    context: str | None = None
    messages: list[Message] = Field(default_factory=list)


class RecallRequest(BaseModel):
    messages: list[Message] = Field(default_factory=list)
    limit: int = 8


class ShowRequest(BaseModel):
    source_ids: list[str] = Field(default_factory=list)


def _pair_rounds(messages: list[Message]) -> list[list[Message]]:
    rounds: list[list[Message]] = []
    current: list[Message] = []
    seen_user = False
    for m in messages:
        current.append(m)
        if m.role == "user":
            seen_user = True
        elif m.role == "assistant" and seen_user:
            rounds.append(current)
            current = []
            seen_user = False
    if current:
        if rounds:
            rounds[-1].extend(current)
        else:
            rounds.append(current)
    return rounds


def trim_recent_rounds(messages: list[Message], max_rounds: int) -> list[Message]:
    if max_rounds <= 0:
        return messages
    rounds = _pair_rounds(messages)
    kept = rounds[-max_rounds:]
    return [m for group in kept for m in group]


def render_messages(messages: list[Message]) -> str:
    lines: list[str] = []
    for m in messages:
        ts = m.ts or _utc_now()
        lines.append(f"[{ts}] {m.role}: {m.content}")
    return "\n".join(lines)


def parse_transcript(transcript: str) -> list[dict[str, str | None]]:
    items: list[dict[str, str | None]] = []
    for raw_line in transcript.splitlines():
        line = raw_line.strip()
        if not line or not line.startswith("["):
            continue
        end = line.find("] ")
        if end == -1:
            continue
        ts = line[1:end]
        rest = line[end + 2 :]
        role_sep = rest.find(": ")
        if role_sep == -1:
            continue
        role = rest[:role_sep]
        content = rest[role_sep + 2 :]
        items.append({"ts": ts, "role": role, "content": content})
    return items


def _load_hindsight_classes():
    try:
        from hindsight_api import MemoryEngine
        from hindsight_api.models import RequestContext
        return MemoryEngine, RequestContext
    except ModuleNotFoundError:
        repo_root = Path(__file__).resolve().parents[2]
        api_src = repo_root / "hindsight-api-slim"
        if api_src.exists():
            sys.path.insert(0, str(api_src))
            from hindsight_api import MemoryEngine
            from hindsight_api.models import RequestContext
            return MemoryEngine, RequestContext
        raise


class HSService:
    def __init__(self) -> None:
        MemoryEngine, RequestContext = _load_hindsight_classes()
        self._RequestContext = RequestContext
        self.bank_id = os.getenv("HINDSIGHT_BANK_ID", "hs-main")
        self.recall_max_rounds = int(os.getenv("HS_RECALL_MAX_ROUNDS", "6"))
        self.save_fallback_rounds = int(os.getenv("HS_SAVE_FALLBACK_ROUNDS", "12"))
        self.memory = MemoryEngine(run_migrations=True)

    async def initialize(self) -> None:
        await self.memory.initialize()

    async def close(self) -> None:
        await self.memory.close()

    def _ctx(self):
        return self._RequestContext(internal=True)

    async def save(self, req: SaveRequest) -> dict:
        if not req.messages:
            raise HTTPException(status_code=400, detail="messages required")
        transcript = render_messages(req.messages)
        doc_id = f"hs-{uuid4().hex[:12]}"
        await self.memory.retain_async(
            bank_id=self.bank_id,
            content=transcript,
            context=req.context or "",
            document_id=doc_id,
            request_context=self._ctx(),
        )
        return {"source_id": doc_id, "status": "ok"}

    async def recall(self, req: RecallRequest) -> dict:
        if not req.messages:
            raise HTTPException(status_code=400, detail="messages required")
        window = trim_recent_rounds(req.messages, self.recall_max_rounds)
        query = render_messages(window)
        resp = await self.memory.recall_async(
            bank_id=self.bank_id,
            query=query,
            max_tokens=4096,
            budget="mid",
            request_context=self._ctx(),
        )
        facts = []
        lines = []
        for r in (resp.results or [])[: req.limit]:
            source_id = getattr(r, "document_id", None)
            relevance = getattr(r, "relevance", None)
            fact_type = getattr(r, "fact_type", None)
            facts.append({
                "text": r.text,
                "source_id": source_id,
                "score": relevance,
                "category": fact_type,
            })
            lines.append(f"- {r.text} [source: {source_id}]")
        return {"text": "\n".join(lines), "facts": facts, "used_messages": len(window)}

    async def show(self, req: ShowRequest) -> dict:
        if not req.source_ids:
            raise HTTPException(status_code=400, detail="source_ids required")
        items = []
        text_parts = []
        for sid in req.source_ids:
            try:
                doc = await self.memory.get_document(sid, self.bank_id, request_context=self._ctx())
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Failed to fetch {sid}: {e}")
            if not doc:
                raise HTTPException(status_code=404, detail=f"Document not found: {sid}")
            original_text = doc.get("original_text", "") or ""
            parsed = parse_transcript(original_text)
            items.append({"source_id": sid, "messages": parsed, "original_text": original_text})
            text_parts.append(f"[{sid}]\n{original_text}")
        return {"text": "\n\n".join(text_parts), "items": items}


service = HSService()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await service.initialize()
    try:
        yield
    finally:
        await service.close()


app = FastAPI(title="hs", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    return {
        "ok": True,
        "mode": "single-process-memory-engine",
        "bank_id": service.bank_id,
        "recall_max_rounds": service.recall_max_rounds,
        "save_fallback_rounds": service.save_fallback_rounds,
    }


@app.post("/save")
async def save(req: SaveRequest) -> dict:
    return await service.save(req)


@app.post("/recall")
async def recall(req: RecallRequest) -> dict:
    return await service.recall(req)


@app.post("/show")
async def show(req: ShowRequest) -> dict:
    return await service.show(req)
