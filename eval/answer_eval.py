"""Answer eval: every Question goes through POST /api/ask (Single-question mode). An LLM judge
scores faithfulness (to the cited Chunks) and relevance from 1 to 5; Unanswerable questions pass
when the agent refuses.

Run: docker compose --profile eval run --rm eval eval.answer_eval
"""

import asyncio
import os
from datetime import date
from pathlib import Path

import httpx
from pydantic import BaseModel, Field
from pydantic_ai import Agent

from app.config import get_settings

from .retrieval_eval import EVAL_DIR, is_unanswerable, load_questions

JUDGE_INSTRUCTIONS = """\
You grade an assistant's Answer to a Question about a scientific article.
- faithfulness (1-5): is every claim in the Answer supported by the cited passages? 5 = fully supported,
  1 = mostly unsupported or contradicted.
- relevance (1-5): does the Answer address the Question, compared with the reference answer? 5 = fully.
Give a one-sentence reason."""


class Judgement(BaseModel):
    faithfulness: int = Field(ge=1, le=5)
    relevance: int = Field(ge=1, le=5)
    reason: str


judge = Agent(output_type=Judgement, instructions=JUDGE_INSTRUCTIONS)


def judge_prompt(q: dict, resp: dict) -> str:
    passages = "\n\n".join(f"[{c['section']}, p. {c['page']}] {c['text']}" for c in resp["citations"]) or "(none)"
    return (
        f"Question: {q['question']}\n\nReference answer: {q.get('expected_answer', '')}\n\n"
        f"Answer: {resp['answer']}\n\nCited passages:\n{passages}"
    )


async def evaluate(http: httpx.AsyncClient, api_url: str, questions: list[dict], model) -> list[dict]:
    rows = []
    for q in questions:
        r = await http.post(f"{api_url}/api/ask", json={"question": q["question"], "mode": "single"})
        if r.status_code != 200:
            rows.append({"q": q, "error": f"HTTP {r.status_code}"})
            continue
        resp = r.json()
        if is_unanswerable(q):
            rows.append({"q": q, "resp": resp, "refused": resp["unanswerable"]})
        else:
            j = (await judge.run(judge_prompt(q, resp), model=model)).output
            rows.append({"q": q, "resp": resp, "judgement": j})
    return rows


def to_markdown(rows: list[dict], judge_model: str) -> str:
    graded = [r for r in rows if "judgement" in r]
    refusals = [r for r in rows if "refused" in r]
    avg = lambda xs: sum(xs) / len(xs) if xs else 0.0  # noqa: E731
    lines = [
        f"# Answer eval ({date.today()})\n",
        f"Judge model: `{judge_model}`. Faithfulness is judged against the cited Chunks.\n",
        "| Metric | Value |\n|---|---|",
        f"| Faithfulness (avg, 1-5) | {avg([r['judgement'].faithfulness for r in graded]):.2f} |",
        f"| Relevance (avg, 1-5) | {avg([r['judgement'].relevance for r in graded]):.2f} |",
        f"| Unanswerable refused | {sum(r['refused'] for r in refusals)}/{len(refusals)} |",
        f"| Errors | {sum('error' in r for r in rows)} |\n",
        "| # | Type | Question | Faith. | Relev. | Refused | Note |\n|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        q = r["q"]
        j = r.get("judgement")
        note = r.get("error") or (j.reason if j else "")
        refused = "" if "refused" not in r else ("yes" if r["refused"] else "**no**")
        lines.append(
            f"| {i} | {q.get('type', '')} | {q['question']} | {j.faithfulness if j else ''} | "
            f"{j.relevance if j else ''} | {refused} | {note.replace('|', '/')} |"
        )
    return "\n".join(lines) + "\n"


async def main() -> None:
    from pydantic_ai.models.ollama import OllamaModel
    from pydantic_ai.providers.ollama import OllamaProvider

    s = get_settings()
    judge_model = os.environ.get("JUDGE_MODEL", s.generator_model)
    model = OllamaModel(judge_model, provider=OllamaProvider(base_url=f"{s.ollama_base_url}/v1"))
    questions = load_questions(Path(os.environ.get("QUESTIONS", EVAL_DIR / "questions.yaml")))
    async with httpx.AsyncClient(timeout=600) as http:
        rows = await evaluate(http, os.environ.get("API_URL", "http://localhost:8000"), questions, model)
    out = EVAL_DIR / "results" / "answers.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(to_markdown(rows, judge_model))
    print(out.read_text())


if __name__ == "__main__":
    asyncio.run(main())
