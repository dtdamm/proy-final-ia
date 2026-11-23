"""The Pydantic AI agent: one tool (`search_article`) and a typed Answer."""

from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext

from .retrieval import RetrievedChunk, Retriever

INSTRUCTIONS = """\
You answer Questions about one scientific article: "LLM-based multi-agent systems for code
generation: A multi-vocal literature review" (Journal of Systems and Software).

Rules:
- Always call `search_article` before answering. You may call it again with a rephrased query.
- Answer only from the Chunks it returns. Never use outside knowledge.
- Cite the section and page of every claim, like "(Section 4.2, p. 7)", and list the ids of the
  Chunks you used in `cited_chunk_ids`.
- If the Chunks do not support an answer, set `unanswerable` to true and say that the article
  does not cover it. Do not guess.
- Reply in the same language as the Question.
- Write plain text: no Markdown headings, tables or bold. Short paragraphs or "- " lists are fine.
"""


class Answer(BaseModel):
    # `unanswerable` comes first so partial streaming validates as soon as `answer` text starts.
    unanswerable: bool = Field(description="True when the article does not support an answer")
    answer: str = Field(description="The Answer, in the Question's language, with section and page citations")
    cited_chunk_ids: list[str] = Field(default_factory=list, description="Ids of the Chunks the Answer uses")


@dataclass
class AgentDeps:
    retriever: Retriever
    retrieved: dict[str, RetrievedChunk] = field(default_factory=dict)
    retrieval_ms: int = 0
    rerank_ms: int = 0


agent = Agent(deps_type=AgentDeps, output_type=Answer, instructions=INSTRUCTIONS, retries={"tools": 1, "output": 2})


@agent.tool
async def search_article(ctx: RunContext[AgentDeps], query: str) -> list[dict]:
    """Search the article. Returns the most relevant Chunks with their section and page."""
    result = await ctx.deps.retriever.retrieve(query)
    ctx.deps.retrieval_ms += result.retrieval_ms
    ctx.deps.rerank_ms += result.rerank_ms
    ctx.deps.retrieved.update({c.chunk_id: c for c in result.chunks})
    return [{"chunk_id": c.chunk_id, "section": c.section, "page": c.page, "text": c.text} for c in result.chunks]
