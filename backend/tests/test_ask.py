from conftest import sse_events


def ask(client, question, mode="single", conversation_id=None):
    body = {"question": question, "mode": mode}
    if conversation_id:
        body["conversation_id"] = conversation_id
    r = client.post("/api/ask", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_single_question_is_answered_with_citations_from_reranked_chunks(client):
    out = ask(client, "What is a multi-agent system?")

    assert out["answer"] == "Answer from 7 Section, page 7."
    assert out["unanswerable"] is False
    assert out["cached"] is False
    # The stub reranker reverses hybrid order, so the top reranked Chunk is the last of the 7 hits.
    # A cited id that retrieval never returned is dropped.
    assert out["citations"] == [{"chunk_id": "c7", "section": "7 Section", "page": 7, "text": "chunk text 7"}]
    m = out["metrics"]
    assert m["model"] == "stub-gen"
    assert m["tokens_in"] > 0 and m["tokens_out"] > 0
    assert set(m["latency_ms"]) == {"retrieval", "rerank", "generation", "total"}

    conv = client.get(f"/api/conversations/{out['conversation_id']}").json()
    assert conv["mode"] == "single"
    assert [t["turn_id"] for t in conv["turns"]] == [out["turn_id"]]
    assert conv["turns"][0]["question"] == "What is a multi-agent system?"
    assert conv["turns"][0]["citations"] == out["citations"]


def test_repeated_single_question_is_served_from_the_answer_cache(client, servers):
    first = ask(client, "What is a multi-agent system?")
    second = ask(client, "  what is a MULTI-AGENT system ")

    assert second["cached"] is True
    assert second["answer"] == first["answer"]
    assert second["citations"] == first["citations"]
    assert second["conversation_id"] != first["conversation_id"]
    assert second["metrics"]["tokens_in"] == 0
    assert servers.calls["search"] == 1


def test_repeated_question_reuses_the_cached_query_embedding(client, servers):
    first = ask(client, "Which agents?", mode="chat")
    ask(client, "Which agents?", mode="chat", conversation_id=first["conversation_id"])

    assert servers.calls["search"] == 2
    assert servers.calls["embed"] == 1


def test_chat_mode_sends_earlier_turns_and_single_mode_does_not(client, generator):
    first = ask(client, "First question?", mode="chat")
    second = ask(client, "And the second?", mode="chat", conversation_id=first["conversation_id"])
    assert second["conversation_id"] == first["conversation_id"]
    assert generator.prompts[-1] == ["First question?", "And the second?"]

    ask(client, "Standalone?", mode="single")
    assert generator.prompts[-1] == ["Standalone?"]

    conv = client.get(f"/api/conversations/{first['conversation_id']}").json()
    assert [t["question"] for t in conv["turns"]] == ["First question?", "And the second?"]


def test_unanswerable_question_is_refused_without_citations(client, generator):
    generator.unanswerable = True
    out = ask(client, "¿Cuál es la capital de Francia?")

    assert out["unanswerable"] is True
    assert out["citations"] == []
    assert out["answer"] == "El artículo no trata ese tema."


def test_answer_without_searching_is_retried_after_a_search(client, generator, servers):
    generator.skip_search_once = True
    out = ask(client, "According to Fig. 2a, which year had the most studies?")

    assert servers.calls["search"] >= 1
    assert out["unanswerable"] is False
    assert out["citations"] != []


def test_unknown_conversation_is_404(client):
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/conversations/{missing}").status_code == 404
    r = client.post("/api/ask", json={"question": "q", "mode": "chat", "conversation_id": missing})
    assert r.status_code == 404


def test_failed_turn_returns_502_and_is_recorded(client, servers):
    servers.fail_search = True
    r = client.post("/api/ask", json={"question": "Will this fail?", "mode": "single"})
    assert r.status_code == 502

    items = client.get("/api/admin/turns", auth=("admin", "s3cret")).json()["items"]
    assert [(i["question"], i["answer"]) for i in items] == [("Will this fail?", None)]


def test_stream_emits_token_deltas_then_the_full_response(client):
    with client.stream("POST", "/api/ask/stream", json={"question": "Stream it?", "mode": "single"}) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        events = sse_events(r.read().decode())

    kinds = [k for k, _ in events]
    assert kinds[-1] == "done" and kinds.count("token") >= 2
    done = events[-1][1]
    assert "".join(d["delta"] for k, d in events if k == "token") == done["answer"]
    assert done["answer"] == "Answer from 7 Section, page 7."
    assert client.get(f"/api/conversations/{done['conversation_id']}").status_code == 200


def test_stream_reports_errors_as_an_error_event(client, servers):
    servers.fail_search = True
    with client.stream("POST", "/api/ask/stream", json={"question": "Fail?", "mode": "single"}) as r:
        events = sse_events(r.read().decode())
    assert events[-1][0] == "error"
    assert events[-1][1]["message"]
