"""Chat endpoints — regular and multi-repo queries."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, field_validator
from typing import Optional, List
from datetime import datetime, timezone
import logging

from app.core.database import (
    get_db,
    User,
    Repository,
    ChatSession,
    ChatMessage,
    UsageLog,
)
from app.services.auth import get_optional_user, get_guest_session_id
from app.core.config import settings
from app.api.rate_limiter import (
    enforce_chat_limit,
    estimate_chat_token_reservation,
    reserve_provider_tokens,
)
from app.api.errors import raise_ai_service_error
from app.core.utils import generate_github_link
import app.services.rag_engine as rag_engine
from app.services.chat_service import resolve_chat_repo

router = APIRouter(prefix="/api/v1", tags=["chat"])
logger = logging.getLogger("CodeRAG")


# -- Models --
class ChatRequest(BaseModel):
    query: str
    repo_id: Optional[str] = None
    repo_ids: Optional[List[str]] = None
    session_id: Optional[str] = None

    @field_validator("query")
    @classmethod
    def validate_query(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Query cannot be empty")
        if len(v) > 5000:
            raise ValueError("Query too long (max 5000 characters)")
        return v.strip()

    @field_validator("repo_ids")
    @classmethod
    def validate_repo_ids(cls, repo_ids: Optional[List[str]]) -> Optional[List[str]]:
        if repo_ids is None:
            return None
        if len(repo_ids) > settings.MAX_REPOS_PER_CHAT:
            raise ValueError(
                f"At most {settings.MAX_REPOS_PER_CHAT} repositories can be queried at once"
            )
        if any(not repo_id or len(repo_id) > 128 for repo_id in repo_ids):
            raise ValueError("Repository IDs must contain 1 to 128 characters")
        if len(set(repo_ids)) != len(repo_ids):
            raise ValueError("Repository IDs must be unique")
        return repo_ids

    def get_repo_ids(self) -> List[str]:
        if self.repo_ids:
            return self.repo_ids
        if self.repo_id:
            return [self.repo_id]
        return []


class SourceDocument(BaseModel):
    page_content: str
    source: str = ""
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    metadata: dict
    github_link: Optional[str] = None
    repo_name: Optional[str] = None


class ChatResponse(BaseModel):
    answer: str
    source_documents: List[SourceDocument]
    session_id: Optional[str] = None
    is_guest: bool = False
    repos_queried: Optional[List[str]] = None


# -- Helpers --
def _format_sources(
    docs: list,
    repo_url: str,
    source_revision: Optional[str] = None,
    repo_id: Optional[str] = None,
) -> List[SourceDocument]:
    """Convert LangChain documents to API response format."""
    sources = []
    for doc in docs:
        file_path = doc.metadata.get("source", "")
        start_line = doc.metadata.get("start_line", 0)
        end_line = doc.metadata.get("end_line", 0)
        metadata = dict(doc.metadata)
        if repo_id:
            metadata.setdefault("repo_id", repo_id)
        sources.append(
            SourceDocument(
                page_content=doc.page_content,
                source=file_path,
                start_line=start_line,
                end_line=end_line,
                metadata=metadata,
                github_link=generate_github_link(
                    repo_url,
                    file_path,
                    start_line,
                    end_line,
                    doc.metadata.get("source_revision") or source_revision,
                ),
            )
        )
    return sources


async def query_multiple_repos(repos: List[Repository], query: str) -> dict:
    """Query multiple repositories and aggregate results."""
    all_sources = []
    repo_answers = []

    for repo in repos:
        try:
            chain = rag_engine.get_cached_qa_chain(repo.vector_collection_name)
            if not chain:
                logger.warning(f"Could not load chain for repo {repo.name}")
                continue

            response = await rag_engine.invoke_chain_with_retry(
                chain, {"question": query}
            )

            if "source_documents" in response:
                for doc in response["source_documents"]:
                    doc.metadata["repo_name"] = repo.name
                    doc.metadata["repo_id"] = repo.id
                    all_sources.append(doc)

            if response.get("answer"):
                repo_answers.append({"repo": repo.name, "answer": response["answer"]})

        except Exception as e:
            logger.error(f"Error querying repo {repo.name}: {e}")

    if len(repo_answers) > 1:
        combined = "Based on analysis across multiple repositories:\n\n"
        for ra in repo_answers:
            combined += f"**From {ra['repo']}:**\n{ra['answer']}\n\n"
        final_answer = combined.strip()
    elif repo_answers:
        final_answer = repo_answers[0]["answer"]
    else:
        final_answer = "No relevant information found in the selected repositories."

    return {
        "answer": final_answer,
        "source_documents": all_sources,
        "repos_queried": [r.name for r in repos],
    }


# -- Endpoints --
@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    connection: Request,
    db: AsyncSession = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
    guest_session_id: Optional[str] = Depends(get_guest_session_id),
):
    """Generate a chat response using RAG engine."""
    is_guest = user is None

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

    # --- MULTI-REPO MODE ---
    repo_ids = request.get_repo_ids()
    if user and request.repo_ids and len(repo_ids) > 1:
        # Resolve each requested repo, verifying ownership
        repos = []
        for rid in repo_ids:
            result = await db.execute(
                select(Repository).filter(
                    Repository.id == rid,
                    Repository.user_id == user.id,
                    Repository.status == "ready",
                )
            )
            repo = result.scalars().first()
            if repo:
                repos.append(repo)

        if not repos:
            raise HTTPException(
                status_code=400,
                detail="None of the requested repositories are available.",
            )

        await enforce_request_chat_limit()
        await reserve_provider_tokens(
            budget_principal,
            "chat",
            estimate_chat_token_reservation(request.query, [], len(repos)),
        )
        try:
            multi_result = await query_multiple_repos(repos, request.query)
            return ChatResponse(
                answer=multi_result["answer"],
                source_documents=[
                    SourceDocument(
                        page_content=doc.page_content,
                        source=doc.metadata.get("source", ""),
                        start_line=doc.metadata.get("start_line"),
                        end_line=doc.metadata.get("end_line"),
                        metadata=doc.metadata,
                        github_link=generate_github_link(
                            next(
                                (
                                    r.url
                                    for r in repos
                                    if r.id == doc.metadata.get("repo_id")
                                ),
                                "",
                            ),
                            doc.metadata.get("source", ""),
                            doc.metadata.get("start_line", 0),
                            doc.metadata.get("end_line", 0),
                            next(
                                (
                                    r.source_revision
                                    for r in repos
                                    if r.id == doc.metadata.get("repo_id")
                                ),
                                None,
                            ),
                        ),
                        repo_name=doc.metadata.get("repo_name"),
                    )
                    for doc in multi_result.get("source_documents", [])
                ],
                repos_queried=multi_result.get("repos_queried"),
                is_guest=False,
            )
        except Exception as e:
            logger.exception("Error during multi-repo chat")
            raise_ai_service_error(e)

    # --- GUEST MODE ---
    if is_guest:
        repo = await resolve_chat_repo(db, None, guest_session_id, request.repo_id)
        if not repo:
            raise HTTPException(
                status_code=400,
                detail="No repository available. Please ingest a repository first.",
            )
        if repo.status != "ready":
            raise HTTPException(
                status_code=400, detail=f"Repository not ready ({repo.status})."
            )

        await enforce_request_chat_limit()
        await reserve_provider_tokens(
            budget_principal,
            "chat",
            estimate_chat_token_reservation(request.query, []),
        )

        chain = rag_engine.get_cached_qa_chain(repo.vector_collection_name)
        if not chain:
            raise HTTPException(status_code=500, detail="Could not load QA chain")

        try:
            response = await rag_engine.invoke_chain_with_retry(
                chain, {"question": request.query}
            )
            return ChatResponse(
                answer=response["answer"],
                source_documents=_format_sources(
                    response.get("source_documents", []),
                    repo.url,
                    repo.source_revision,
                    repo.id,
                ),
                session_id=None,
                is_guest=True,
            )
        except Exception as e:
            logger.exception("Error during guest chat generation")
            raise_ai_service_error(e)

    # --- AUTHENTICATED MODE ---
    session: Optional[ChatSession] = None

    if request.session_id:
        result = await db.execute(
            select(ChatSession).filter(
                ChatSession.id == request.session_id, ChatSession.user_id == user.id
            )
        )
        session = result.scalars().first()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        repo = (
            await resolve_chat_repo(db, user, None, session.repo_id)
            if session.repo_id
            else None
        )
    else:
        repo = await resolve_chat_repo(db, user, None, request.repo_id)
        if not repo and not request.repo_id:
            raise HTTPException(
                status_code=400,
                detail="No active repository found. Please ingest a repository first.",
            )
    if not repo:
        raise HTTPException(
            status_code=404, detail="Repository not found or access denied"
        )
    if repo.status != "ready":
        raise HTTPException(
            status_code=400, detail=f"Repository not ready ({repo.status})."
        )

    await enforce_request_chat_limit()
    recent_msgs = []
    if session is not None:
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

    if session is None:
        session = ChatSession(
            organization_id=user.organization_id,
            user_id=user.id,
            repo_id=repo.id,
            name=f"Chat {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}",
        )
        db.add(session)
        await db.flush()

    # Save user message + log usage
    user_msg = ChatMessage(session_id=session.id, role="user", content=request.query)
    db.add(user_msg)
    try:
        log = UsageLog(
            organization_id=user.organization_id,
            user_id=user.id,
            event_type="chat",
            details=f"Repo: {repo.name}",
        )
        db.add(log)
        await db.commit()
    except Exception:
        await db.rollback()
        logger.warning("Failed to save usage log")

    chain = rag_engine.get_cached_qa_chain(repo.vector_collection_name)
    if not chain:
        raise HTTPException(status_code=500, detail="Could not load QA chain")

    chain.memory.clear()
    for msg in reversed(recent_msgs):
        if msg.role == "user":
            chain.memory.chat_memory.add_user_message(msg.content)
        else:
            chain.memory.chat_memory.add_ai_message(msg.content)

    try:
        response = await rag_engine.invoke_chain_with_retry(
            chain, {"question": request.query}
        )
        source_documents = _format_sources(
            response.get("source_documents", []),
            repo.url,
            repo.source_revision,
            repo.id,
        )
        ai_msg = ChatMessage(
            session_id=session.id,
            role="assistant",
            content=response["answer"],
            sources=[source.model_dump() for source in source_documents] or None,
        )
        db.add(ai_msg)
        session.updated_at = datetime.now(timezone.utc)
        await db.commit()

        return ChatResponse(
            answer=response["answer"],
            source_documents=source_documents,
            session_id=session.id,
            is_guest=False,
        )
    except Exception as e:
        logger.exception("Error during chat generation")
        await db.rollback()
        raise_ai_service_error(e)
