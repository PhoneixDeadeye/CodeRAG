"""SSE streaming chat endpoint."""

from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timezone
import logging
import json

from app.core.database import (
    get_db,
    User,
    Repository,
    ChatSession,
    ChatMessage,
    AsyncSessionLocal,
)
from app.services.auth import get_optional_user, get_guest_session_id
from app.api.errors import ai_service_error_message
from app.api.rate_limiter import (
    enforce_chat_limit,
    estimate_chat_token_reservation,
    reserve_provider_tokens,
)
from app.core.utils import generate_github_link
import app.services.rag_engine as rag_engine
from app.services.chat_service import resolve_chat_repo

router = APIRouter(prefix="/api/v1", tags=["streaming"])
logger = logging.getLogger("CodeRAG")


class StreamingChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=5000)
    repo_id: Optional[str] = None
    session_id: Optional[str] = None


@router.post("/chat/stream")
async def chat_stream(
    request: StreamingChatRequest,
    connection: Request,
    db: AsyncSession = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
    guest_session_id: Optional[str] = Depends(get_guest_session_id),
) -> StreamingResponse:
    """Streaming chat endpoint using Server-Sent Events (SSE)."""
    if user:
        budget_principal = user.id
    elif guest_session_id:
        budget_principal = f"guest:{guest_session_id}"
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Start a guest session or sign in before using chat.",
        )

    async def enforce_request_chat_limit() -> None:
        if user:
            await enforce_chat_limit(user.organization_id or user.id)
        else:
            await enforce_chat_limit(f"guest-ip:{connection.client.host}")
            await enforce_chat_limit(f"guest:{guest_session_id}")

    # Resolve session & repo
    session: Optional[ChatSession] = None
    repo: Optional[Repository] = None

    if request.session_id:
        query = select(ChatSession).join(
            Repository, ChatSession.repo_id == Repository.id
        )
        query_filter = [ChatSession.id == request.session_id]
        if user:
            query_filter.append(ChatSession.user_id == user.id)
        elif guest_session_id:
            # Guest sessions have no user_id, so their repository owner is
            # the authoritative tenant boundary.
            query_filter.extend(
                (ChatSession.user_id.is_(None), Repository.guest_id == guest_session_id)
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )

        result = await db.execute(query.filter(*query_filter))
        session = result.scalars().first()
        if session:
            result = await db.execute(
                select(Repository).filter(
                    Repository.id == session.repo_id,
                    Repository.user_id == user.id
                    if user
                    else Repository.guest_id == guest_session_id,
                )
            )
            repo = result.scalars().first()
        if not session or not repo:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found.",
            )

    if not session:
        repo = await resolve_chat_repo(db, user, guest_session_id, request.repo_id)

    if not session and not repo and not request.repo_id:

        async def no_repository_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': 'No repository available.'})}\n\n"

        return StreamingResponse(no_repository_stream(), media_type="text/event-stream")

    if not repo or repo.status != "ready":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Repository not ready ({repo.status if repo else 'missing'}).",
        )

    await enforce_request_chat_limit()
    recent_msgs = []
    if session:
        result = await db.execute(
            select(ChatMessage)
            .filter(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.created_at.desc())
            .limit(10)
        )
        recent_msgs = list(result.scalars().all())
    await reserve_provider_tokens(
        budget_principal,
        "chat",
        estimate_chat_token_reservation(
            request.query,
            [msg.content for msg in reversed(recent_msgs)],
        ),
    )

    if not session:
        session = ChatSession(
            organization_id=user.organization_id if user else None,
            user_id=user.id if user else None,
            repo_id=repo.id,
            name=f"Chat {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}",
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

    # Save user message
    user_msg = ChatMessage(session_id=session.id, role="user", content=request.query)
    db.add(user_msg)
    await db.commit()

    # Setup chain
    chain = rag_engine.get_cached_qa_chain(repo.vector_collection_name)
    if not chain:

        async def error_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': 'Could not load QA chain'})}\n\n"

        return StreamingResponse(error_stream(), media_type="text/event-stream")

    # Load only messages that predate this request. The chain adds the current
    # question itself after retriever setup.
    chain.memory.clear()
    for msg in reversed(recent_msgs):
        if msg.role == "user":
            chain.memory.chat_memory.add_user_message(msg.content)
        else:
            chain.memory.chat_memory.add_ai_message(msg.content)

    # Capture IDs before generator (avoids holding db session reference)
    session_id = session.id
    repo_url = repo.url
    source_revision = repo.source_revision
    repo_id = repo.id

    async def event_generator():
        """Stream tokens via SSE. Uses its own DB session to avoid lifecycle leaks."""
        full_answer = ""
        full_sources = []
        try:
            yield f"data: {json.dumps({'type': 'session_id', 'content': session_id})}\n\n"

            async for chunk in rag_engine.astream_chain_with_retry(
                chain, {"question": request.query}
            ):
                if isinstance(chunk, dict):
                    if "answer" in chunk:
                        token = chunk["answer"]
                        if token:
                            full_answer += token
                            yield f"data: {json.dumps({'type': 'token', 'content': token})}\n\n"

                    if "source_documents" in chunk:
                        sources = []
                        for doc in chunk["source_documents"]:
                            file_path = doc.metadata.get("source", "")
                            start_line = doc.metadata.get("start_line", 0)
                            end_line = doc.metadata.get("end_line", 0)
                            sources.append(
                                {
                                    "page_content": doc.page_content,
                                    "source": file_path,
                                    "start_line": start_line,
                                    "end_line": end_line,
                                    "metadata": {**doc.metadata, "repo_id": repo_id},
                                    "github_link": generate_github_link(
                                        repo_url,
                                        file_path,
                                        start_line,
                                        end_line,
                                        doc.metadata.get("source_revision")
                                        or source_revision,
                                    ),
                                }
                            )
                        full_sources = sources
                        yield f"data: {json.dumps({'type': 'sources', 'content': sources})}\n\n"

            # Save AI message using a fresh session (not the request-scoped one)
            if full_answer:
                async with AsyncSessionLocal() as save_db:
                    ai_msg = ChatMessage(
                        session_id=session_id,
                        role="assistant",
                        content=full_answer,
                        sources=full_sources or None,
                    )
                    save_db.add(ai_msg)
                    result = await save_db.execute(
                        select(ChatSession).filter(ChatSession.id == session_id)
                    )
                    sess = result.scalars().first()
                    if sess:
                        sess.updated_at = datetime.now(timezone.utc)
                    await save_db.commit()

            yield f"data: {json.dumps({'type': 'done'})}\n\n"

        except Exception as e:
            logger.exception("Streaming chat error")
            yield f"data: {json.dumps({'type': 'error', 'message': ai_service_error_message(e)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
