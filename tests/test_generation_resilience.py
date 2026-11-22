from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from app.services import rag_engine


@pytest.fixture(autouse=True)
def fresh_circuit(monkeypatch):
    monkeypatch.setattr(
        rag_engine, "_generation_circuit", rag_engine.GenerationCircuit()
    )


async def test_repeated_outages_open_and_then_recover(monkeypatch):
    import asyncio

    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    chain = Mock()
    chain.ainvoke = AsyncMock(side_effect=provider_error(503))
    with pytest.raises(httpx.HTTPStatusError):
        await rag_engine.invoke_chain_with_retry(chain, {})
    with pytest.raises(rag_engine.CircuitBreakerOpenError):
        await rag_engine.invoke_chain_with_retry(chain, {})
    assert chain.ainvoke.await_count == 3
    rag_engine._generation_circuit.open_until = 1.0
    chain.ainvoke.side_effect = None
    chain.ainvoke.return_value = {"answer": "restored"}
    assert await rag_engine.invoke_chain_with_retry(chain, {}) == {"answer": "restored"}
    assert rag_engine._generation_circuit.failures == 0


def provider_error(status):
    response = httpx.Response(
        status, request=httpx.Request("POST", "https://example.test")
    )
    return httpx.HTTPStatusError(
        "provider unavailable", request=response.request, response=response
    )


@pytest.mark.parametrize(
    "error", [provider_error(429), provider_error(503), TimeoutError()]
)
async def test_transient_failure_retries_and_recovers(error, monkeypatch):
    import asyncio

    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    chain = Mock()
    chain.ainvoke = AsyncMock(side_effect=[error, {"answer": "ready"}])
    assert await rag_engine.invoke_chain_with_retry(chain, {}) == {"answer": "ready"}
    assert chain.ainvoke.await_count == 2


async def test_permanent_failure_is_not_retried(monkeypatch):
    import asyncio

    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    chain = Mock()
    chain.ainvoke = AsyncMock(side_effect=provider_error(404))
    with pytest.raises(httpx.HTTPStatusError):
        await rag_engine.invoke_chain_with_retry(chain, {})
    assert chain.ainvoke.await_count == 1


async def test_stream_failure_after_first_chunk_does_not_become_an_answer():
    async def stream(_):
        yield {"answer": "partial"}
        raise provider_error(503)

    chain = Mock(astream=Mock(side_effect=stream))
    received = []
    with pytest.raises(httpx.HTTPStatusError):
        async for event in rag_engine.astream_chain_with_retry(chain, {}):
            received.append(event)
    assert received == [{"answer": "partial"}]
    chain.astream.assert_called_once()
