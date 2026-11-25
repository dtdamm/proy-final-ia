"""Test seam: `build_chunks` (DoclingDocument -> Chunks) and `ingest` (Chunks -> OpenSearch).
The document is built in code, the tokenizer counts words, and vLLM/OpenSearch are stubbed."""

import asyncio
import json
from dataclasses import asdict

import httpx
from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer
from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ImageRef, ProvenanceItem, Size, TableCell, TableData
from PIL import Image

from app.config import Settings
from pipeline import Chunk, build_chunks, ingest


class WordTokenizer(BaseTokenizer):
    max_tokens: int = 64

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def get_max_tokens(self) -> int:
        return self.max_tokens

    def get_tokenizer(self):
        return None


def prov(page: int) -> ProvenanceItem:
    return ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, t=0, r=10, b=10), charspan=(0, 0))


def article() -> DoclingDocument:
    doc = DoclingDocument(name="article")
    for p in (1, 2, 3):
        doc.add_page(page_no=p, size=Size(width=100, height=100))
    doc.add_heading("2 Method", level=1, prov=prov(1))
    doc.add_heading("2.1 Search strategy", level=2, prov=prov(1))
    doc.add_text(DocItemLabel.TEXT, "We searched Scopus and arXiv for multi-agent code generation papers.", prov=prov(1))
    cells = [
        TableCell(text=t, start_row_offset_idx=r, end_row_offset_idx=r + 1, start_col_offset_idx=c, end_col_offset_idx=c + 1)
        for r, row in enumerate([["Source", "Papers"], ["Scopus", "42"]])
        for c, t in enumerate(row)
    ]
    doc.add_table(TableData(num_rows=2, num_cols=2, table_cells=cells), prov=prov(2))
    doc.add_heading("3 Results", level=1, prov=prov(3))
    caption = doc.add_text(DocItemLabel.CAPTION, "Fig. 3. Roles of agents in the pipeline.", prov=prov(3))
    image = ImageRef.from_pil(Image.new("RGB", (8, 8), "white"), dpi=72)
    doc.add_picture(image=image, caption=caption, prov=prov(3))
    return doc


def test_build_chunks_keeps_section_path_page_tables_and_figure_descriptions():
    seen = []

    def describe(image, caption):
        seen.append((image.size, caption))
        return "A diagram with a planner, a coder and a tester."

    chunks = build_chunks(article(), WordTokenizer(), describe)

    text = next(c for c in chunks if "Scopus and arXiv" in c.text)
    assert (text.section, text.page) == ("2 Method > 2.1 Search strategy", 1)
    assert next(c for c in chunks if "Roles of agents" in c.text).kind == "text"  # caption chunk

    table = next(c for c in chunks if c.kind == "table")
    assert table.page == 1 and table.section  # a Chunk spanning pages 1-2 keeps its first page == "2 Method > 2.1 Search strategy"
    assert "| Scopus" in table.text and "42" in table.text

    figure = next(c for c in chunks if c.kind == "figure")
    assert (figure.section, figure.page) == ("3 Results", 3)
    assert "Fig. 3. Roles of agents" in figure.text and "planner, a coder and a tester" in figure.text
    assert seen == [((8, 8), "Fig. 3. Roles of agents in the pipeline.")]

    assert len({c.chunk_id for c in chunks}) == len(chunks)


class OpenSearchAndEmbed:
    def __init__(self, count=0, indexed_model="qwen3-embedding:0.6b", stored=()):
        self.count = count
        self.indexed_model = indexed_model
        self.stored = stored
        self.requests: list[tuple[str, str, object]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = request.content.decode()
        self.requests.append((request.method, path, body))
        if path == "/v1/embeddings":
            inputs = json.loads(body)["input"]
            return httpx.Response(200, json={"data": [{"index": i, "embedding": [0.1, 0.2, 0.3, 0.4]} for i, _ in enumerate(inputs)]})
        if path.endswith("/_mapping"):
            meta = {"_meta": {"embed_model": self.indexed_model}} if self.indexed_model else {}
            return httpx.Response(200, json={"article_chunks": {"mappings": meta}})
        if path.endswith("/_search"):
            return httpx.Response(200, json={"hits": {"hits": [{"_source": {**asdict(c), "embedding": [9.0]}} for c in self.stored]}})
        if path.endswith("/_count"):
            return httpx.Response(200 if self.count is not None else 404, json={"count": self.count or 0})
        if path == "/_bulk":
            return httpx.Response(200, json={"errors": False, "items": []})
        return httpx.Response(200, json={"acknowledged": True})


CHUNKS = [Chunk("a1", "2 Method", 1, "text", "alpha"), Chunk("b2", "3 Results", 3, "figure", "beta")]


def run(stub, chunks=CHUNKS):
    settings = Settings(embed_passage_prefix="passage: ")
    http = httpx.AsyncClient(transport=httpx.MockTransport(stub.handler))
    return asyncio.run(ingest(http, settings, lambda: chunks))


def test_ingest_creates_index_with_embedding_dimension_pipeline_and_bulk_indexes():
    stub = OpenSearchAndEmbed(count=None)  # index does not exist yet

    assert run(stub) == 2

    by_path = {(m, p): b for m, p, b in stub.requests}
    assert json.loads(by_path[("POST", "/v1/embeddings")])["input"] == ["passage: alpha", "passage: beta"]
    mapping = json.loads(by_path[("PUT", "/article_chunks")])
    assert mapping["mappings"]["properties"]["embedding"]["dimension"] == 4
    assert mapping["mappings"]["_meta"] == {"embed_model": "qwen3-embedding:0.6b"}
    assert ("PUT", "/_search/pipeline/hybrid-pipeline") in by_path
    lines = [json.loads(line) for line in by_path[("POST", "/_bulk")].splitlines()]
    assert lines[0] == {"index": {"_index": "article_chunks", "_id": "a1"}}
    assert lines[1]["text"] == "alpha" and lines[1]["embedding"] == [0.1, 0.2, 0.3, 0.4]


def test_ingest_skips_when_index_already_has_chunks():
    stub = OpenSearchAndEmbed(count=7)
    called = []

    assert asyncio.run(ingest(httpx.AsyncClient(transport=httpx.MockTransport(stub.handler)), Settings(), lambda: called.append(1) or CHUNKS)) == 0
    assert called == [] and [p for _, p, _ in stub.requests] == ["/article_chunks/_count", "/article_chunks/_mapping"]


def test_ingest_reembeds_stored_chunks_when_the_index_has_another_embedding_model():
    stub = OpenSearchAndEmbed(count=2, indexed_model=None, stored=CHUNKS)  # index written before _meta existed
    called = []

    assert asyncio.run(ingest(httpx.AsyncClient(transport=httpx.MockTransport(stub.handler)), Settings(), lambda: called.append(1) or [])) == 2

    assert called == []  # no Docling run: the stored Chunks are reused
    methods_paths = [(m, p) for m, p, _ in stub.requests]
    assert methods_paths.index(("DELETE", "/article_chunks")) < methods_paths.index(("PUT", "/article_chunks"))
    lines = [json.loads(line) for line in dict(((m, p), b) for m, p, b in stub.requests)[("POST", "/_bulk")].splitlines()]
    assert [l["chunk_id"] for l in lines[1::2]] == ["a1", "b2"] and lines[1]["embedding"] == [0.1, 0.2, 0.3, 0.4]
