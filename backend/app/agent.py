"""The Pydantic AI agent: one tool (`search_article`) and a typed Answer."""

import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext, TextOutput, ToolOutput

from .retrieval import RetrievedChunk, Retriever

INSTRUCTIONS = """\
You answer Questions about one scientific article: "LLM-based multi-agent systems for code
generation: A multi-vocal literature review" (Journal of Systems and Software).

Rules:
- Always call `search_article` before answering. You may call it again with a rephrased query.
- Answer only from the Chunks it returns. Never use outside knowledge.
- Cite the section and page of every claim, like "(Section 4.2, p. 7)".
- If the Chunks do not support an answer, start with "UNANSWERABLE:" and say that the article
  does not cover it. Do not guess.
- Reply in the same language as the Question.
- Write plain text, not JSON: no Markdown headings, tables or bold. Short paragraphs or "- "
  lists are fine.
- End with one line "Chunks: " followed by the ids of the Chunks you used, comma-separated.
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


UNANSWERABLE = "UNANSWERABLE:"
CHUNK_ID = re.compile(r"\b[0-9a-f]{16}\b")


def answer_from_text(text: str) -> Answer:
    """Reads the plain-text reply format from INSTRUCTIONS. Also called on partial text while streaming."""
    body, sep, ids = text.rpartition("Chunks:")
    if not sep:
        body, ids = text, ""
    body = body.strip()
    unanswerable = body.startswith(UNANSWERABLE)
    return Answer(unanswerable=unanswerable, answer=body.removeprefix(UNANSWERABLE).strip(),
                  cited_chunk_ids=CHUNK_ID.findall(ids))


# Plain text is the main path: qwen3:4b-instruct with thinking off answered in text (or bare JSON)
# instead of calling an output tool. The tool stays for models that call it.
answer_tool = ToolOutput(Answer, name="answer_question", description="Give the final Answer to the user.")
agent = Agent(deps_type=AgentDeps, output_type=[TextOutput(answer_from_text), answer_tool],
              instructions=INSTRUCTIONS, retries={"tools": 1, "output": 2})


@agent.tool
async def search_article(ctx: RunContext[AgentDeps], query: str) -> list[dict]:
    """Search the article. Returns the most relevant Chunks with their section and page."""
    result = await ctx.deps.retriever.retrieve(query)
    ctx.deps.retrieval_ms += result.retrieval_ms
    ctx.deps.rerank_ms += result.rerank_ms
    ctx.deps.retrieved.update({c.chunk_id: c for c in result.chunks})
    return [{"chunk_id": c.chunk_id, "section": c.section, "page": c.page, "text": c.text} for c in result.chunks]
