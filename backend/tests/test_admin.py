import pytest
from conftest import ADMIN


def ask(client, question, mode="single", conversation_id=None):
    body = {"question": question, "mode": mode, **({"conversation_id": conversation_id} if conversation_id else {})}
    r = client.post("/api/ask", json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("path", ["/api/admin/summary", "/api/admin/turns"])
@pytest.mark.parametrize("auth", [None, ("admin", "wrong"), ("root", "s3cret")])
def test_admin_endpoints_reject_missing_or_wrong_credentials(client, path, auth):
    assert client.get(path, auth=auth).status_code == 401


def test_summary_reports_turn_metrics_from_postgres(client):
    chat = ask(client, "First?", mode="chat")
    ask(client, "Second?", mode="chat", conversation_id=chat["conversation_id"])
    ask(client, "Cached?")
    ask(client, "cached")  # answer-cache hit

    s = client.get("/api/admin/summary", auth=ADMIN).json()

    assert s["conversations"] == 3
    assert s["turns"] == 4
    assert s["cache"]["hit_rate"] == 0.25
    assert s["tokens_in_total"] > 0 and s["tokens_in_avg"] == s["tokens_in_total"] / 4
    assert set(s["stage_avg_ms"]) == {"retrieval", "rerank", "generation"}
    assert s["by_model"][0]["model"] == "stub-gen" and s["by_model"][0]["turns"] == 4
    assert sorted((m["mode"], m["turns"]) for m in s["by_mode"]) == [("chat", 2), ("single", 2)]
    assert len(s["by_day"]) == 1 and s["by_day"][0]["turns"] == 4

    only_chat = client.get("/api/admin/summary", params={"mode": "chat"}, auth=ADMIN).json()
    assert only_chat["turns"] == 2
    future = client.get("/api/admin/summary", params={"from": "2999-01-01"}, auth=ADMIN).json()
    assert future["turns"] == 0


def test_turns_list_filters_and_detail_shows_retrieved_chunks(client):
    ask(client, "Which agent roles exist?")
    ask(client, "What benchmarks are used?", mode="chat")

    page = client.get("/api/admin/turns", params={"q": "benchmark"}, auth=ADMIN).json()
    assert page["total"] == 1
    item = page["items"][0]
    assert item["question"] == "What benchmarks are used?" and item["mode"] == "chat"
    assert item["model"] == "stub-gen" and item["cached"] is False and item["tokens_in"] > 0

    assert client.get("/api/admin/turns", params={"mode": "single"}, auth=ADMIN).json()["total"] == 1
    assert client.get("/api/admin/turns", params={"from": "2999-01-01"}, auth=ADMIN).json()["total"] == 0
    today = item["created_at"][:10]
    assert client.get("/api/admin/turns", params={"from": today, "to": today}, auth=ADMIN).json()["total"] == 2

    detail = client.get(f"/api/admin/turns/{item['turn_id']}", auth=ADMIN).json()
    assert set(detail["latency_ms"]) == {"retrieval", "rerank", "generation", "total"}
    assert [r["rank"] for r in detail["retrieved"]] == [1, 2, 3, 4, 5]
    assert detail["retrieved"][0]["chunk_id"] == "c7"
    assert detail["retrieved"][0]["rerank_score"] == 1.0


def test_health_reports_each_service(client):
    h = client.get("/api/health").json()
    assert set(h["services"]) == {"postgres", "redis", "opensearch", "vllm_embed", "vllm_rerank", "ollama"}
    assert h["status"] == "ok"
