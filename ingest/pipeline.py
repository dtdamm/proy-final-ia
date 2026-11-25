"""Ingest the Article: Docling -> Chunks (text, Markdown tables, Figure descriptions) -> Ollama
embeddings -> OpenSearch (BM25 + kNN index and the hybrid search pipeline).

Run by the `ingest` Compose service. It does nothing when the index already has Chunks embedded with
EMBED_MODEL. When the index holds Chunks from another embedding model, it re-embeds those stored
Chunks (no Docling run) and recreates the index."""

import asyncio
import base64
import hashlib
import io
import json
import logging
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass

import httpx
from docling_core.transforms.chunker.hierarchical_chunker import ChunkingDocSerializer, ChunkingSerializerProvider
from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer
from docling_core.transforms.serializer.markdown import MarkdownTableSerializer
from docling_core.types.doc import DocItemLabel, DoclingDocument, PictureItem, SectionHeaderItem, TitleItem

from app.config import Settings, get_settings
from app.retrieval import PIPELINE_BODY, Retriever, index_body

log = logging.getLogger("ingest")

EMBED_BATCH = 32
SECTION_SEP = " > "
FIGURE_PROMPT = (
    "This is a figure from a scientific article about LLM-based multi-agent systems for code generation. "
    "Its caption is: {caption}\nDescribe what the figure shows in 3 to 6 sentences: its type, the elements "
    "and labels it contains, and the relationship or trend it conveys. Do not invent numbers you cannot read."
)

# A figure describer gets the figure image and its caption and returns the Figure description.
DescribeFigure = Callable[[object, str], str]


@dataclass
class Chunk:
    chunk_id: str
    section: str
    page: int
    kind: str  # text | table | figure
    text: str


def _chunk_id(kind: str, page: int, text: str) -> str:
    return hashlib.sha1(f"{kind}|{page}|{text}".encode()).hexdigest()[:16]


class _MarkdownTables(ChunkingSerializerProvider):
    def get_serializer(self, doc):
        return ChunkingDocSerializer(doc=doc, table_serializer=MarkdownTableSerializer())


def _figures(doc: DoclingDocument, describe_figure: DescribeFigure) -> list[Chunk]:
    """One Chunk per figure: caption plus a vision-model description, under the enclosing section."""
    path: list[tuple[int, str]] = []  # (level, heading)
    chunks = []
    for item, _ in doc.iterate_items():
        if isinstance(item, (SectionHeaderItem, TitleItem)):
            level = getattr(item, "level", 0)
            path = [(lv, h) for lv, h in path if lv < level] + [(level, item.text)]
        elif isinstance(item, PictureItem):
            image = item.get_image(doc)
            if image is None:
                continue
            caption = item.caption_text(doc)
            description = describe_figure(image, caption)
            text = f"{caption}\nFigure description: {description}".strip()
            page = item.prov[0].page_no if item.prov else 0
            section = SECTION_SEP.join(h for lv, h in path if not isinstance(lv, int) or lv > 0) or "Article"
            chunks.append(Chunk(_chunk_id("figure", page, text), section, page, "figure", text))
    return chunks


def build_chunks(doc: DoclingDocument, tokenizer: BaseTokenizer, describe_figure: DescribeFigure) -> list[Chunk]:
    chunker = HybridChunker(tokenizer=tokenizer, serializer_provider=_MarkdownTables(), merge_peers=True)
    chunks = []
    for c in chunker.chunk(doc):
        pages = [p.page_no for it in c.meta.doc_items for p in it.prov]
        kind = "table" if any(it.label == DocItemLabel.TABLE for it in c.meta.doc_items) else "text"
        page = min(pages) if pages else 0
        text = chunker.contextualize(c)  # headings prepended: helps BM25 and the embedding
        chunks.append(Chunk(_chunk_id(kind, page, text), SECTION_SEP.join(c.meta.headings or []) or "Article", page, kind, text))
    return chunks + _figures(doc, describe_figure)


def ollama_describer(base_url: str, model: str) -> DescribeFigure:
    def describe(image, caption: str) -> str:
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG")
        body = {
            "model": model,
            "stream": False,
            "messages": [{
                "role": "user",
                "content": FIGURE_PROMPT.format(caption=caption or "(none)"),
                "images": [base64.b64encode(buf.getvalue()).decode()],
            }],
        }
        r = httpx.post(f"{base_url}/api/chat", json=body, timeout=600)
        r.raise_for_status()
        return r.json()["message"]["content"].strip()

    return describe


async def _indexed_chunks(http: httpx.AsyncClient, s: Settings) -> list[Chunk]:
    """The Chunks already in the index, without their embeddings (the Article has a few hundred at most)."""
    body = {"size": 10000, "query": {"match_all": {}}, "_source": {"excludes": ["embedding"]}}
    r = await http.post(f"{s.opensearch_url}/{s.opensearch_index}/_search", json=body)
    r.raise_for_status()
    return [Chunk(**{f: h["_source"][f] for f in Chunk.__dataclass_fields__}) for h in r.json()["hits"]["hits"]]


async def ingest(http: httpx.AsyncClient, s: Settings, load_chunks: Callable[[], list[Chunk]]) -> int:
    """Index the Chunks unless the index already has them embedded with EMBED_MODEL. Returns how many were indexed."""
    index_url = f"{s.opensearch_url}/{s.opensearch_index}"
    r = await http.get(f"{index_url}/_count")
    count = r.json()["count"] if r.status_code == 200 else 0
    if count:
        mapping = (await http.get(f"{index_url}/_mapping")).json()
        indexed_model = mapping[s.opensearch_index]["mappings"].get("_meta", {}).get("embed_model")
        if indexed_model == s.embed_model:
            log.info("index %s already has %d chunks from %s, skipping", s.opensearch_index, count, s.embed_model)
            return 0
        log.info("index %s was embedded with %s, re-embedding with %s", s.opensearch_index, indexed_model, s.embed_model)
        chunks = await _indexed_chunks(http, s)
    else:
        chunks = load_chunks()
    retriever = Retriever(http, s)
    vectors: list[list[float]] = []
    for i in range(0, len(chunks), EMBED_BATCH):
        vectors += await retriever.embed([s.embed_passage_prefix + c.text for c in chunks[i : i + EMBED_BATCH]])

    if r.status_code == 200:  # recreate so the mapping matches the embedding size and model
        (await http.delete(index_url)).raise_for_status()
    (await http.put(index_url, json=index_body(len(vectors[0]), s.embed_model))).raise_for_status()
    (await http.put(f"{s.opensearch_url}/_search/pipeline/{s.opensearch_pipeline}", json=PIPELINE_BODY)).raise_for_status()

    lines = []
    for c, v in zip(chunks, vectors, strict=True):
        lines += [json.dumps({"index": {"_index": s.opensearch_index, "_id": c.chunk_id}}), json.dumps({**asdict(c), "embedding": v})]
    r = await http.post(
        f"{s.opensearch_url}/_bulk", params={"refresh": "true"},
        content="\n".join(lines) + "\n", headers={"Content-Type": "application/x-ndjson"},
    )
    r.raise_for_status()
    if r.json().get("errors"):
        raise RuntimeError(f"bulk indexing failed: {r.text[:500]}")
    log.info("indexed %d chunks (%d figures, %d tables)", len(chunks),
             sum(c.kind == "figure" for c in chunks), sum(c.kind == "table" for c in chunks))
    return len(chunks)


def convert(path: str) -> DoclingDocument:
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.datamodel.settings import settings
    from docling.document_converter import DocumentConverter, PdfFormatOption

    # One page at a time, 2 threads: Docling at its defaults was OOM-killed in a 4 GB Docker VM.
    settings.perf.page_batch_size = 1
    # The Article PDF has a text layer, so OCR is off. Picture images are kept for Figure descriptions.
    opts = PdfPipelineOptions(
        do_ocr=False, do_table_structure=True, generate_picture_images=True, images_scale=1.5,
        layout_batch_size=1, table_batch_size=1, accelerator_options=AcceleratorOptions(num_threads=2),
    )
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}).convert(path).document


def main() -> None:
    from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    s = get_settings()

    def load() -> list[Chunk]:
        tokenizer = HuggingFaceTokenizer.from_pretrained(s.chunk_tokenizer, max_tokens=int(os.environ.get("CHUNK_MAX_TOKENS", "512")))
        doc = convert(os.environ.get("ARTICLE_PATH", "/data/article.pdf"))
        return build_chunks(doc, tokenizer, ollama_describer(s.ollama_base_url, s.vision_model))

    async def run() -> int:
        async with httpx.AsyncClient(timeout=600) as http:
            return await ingest(http, s, load)

    asyncio.run(run())


if __name__ == "__main__":
    main()
