"""Reranker off (RERANK_ENABLED=false) or unreachable: the agent gets the hybrid top RERANK_TOP_K."""

import pytest

from app.config import Settings
from conftest import ADMIN


@pytest.fixture
def settings(db):
    return Settings(database_url=db, admin_password="s3cret", generator_model="stub-gen", rerank_enabled=False)


def test_rerank_disabled_uses_hybrid_order_and_reports_disabled(client, servers):
    out = client.post("/api/ask", json={"question": "What is a multi-agent system?", "mode": "single"}).json()

    assert servers.calls["rerank"] == 0
    assert out["citations"][0]["chunk_id"] == "c1"  # hybrid top, not the reranked c7
    assert out["metrics"]["latency_ms"]["rerank"] == 0
    detail = client.get(f"/api/admin/turns/{out['turn_id']}", auth=ADMIN).json()
    assert [r["chunk_id"] for r in detail["retrieved"]] == ["c1", "c2", "c3", "c4", "c5"]
    assert all(r["rerank_score"] is None for r in detail["retrieved"])
    h = client.get("/api/health").json()
    assert h["services"]["vllm_rerank"] == "disabled" and h["status"] == "ok"


def test_unreachable_reranker_falls_back_to_hybrid_order(settings, client, servers):
    settings.rerank_enabled = True
    servers.fail_rerank = True
    out = client.post("/api/ask", json={"question": "What is a multi-agent system?", "mode": "single"}).json()

    assert servers.calls["rerank"] == 1
    assert out["citations"][0]["chunk_id"] == "c1"
    assert out["metrics"]["latency_ms"]["rerank"] == 0
