# Article Q&A

An agent that answers questions about one scientific article (a Q1 survey) and records every exchange so an admin can inspect usage and quality.

## Language

### Source

**Article**:
The single scientific paper the agent answers about: "LLM-based multi-agent systems for code generation: A multi-vocal literature review" (JSS, 2027).
_Avoid_: document, paper, PDF, corpus

**Chunk**:
A passage of the Article, cut along its section hierarchy, that carries its section title and page number.
_Avoid_: fragment, snippet, passage, node

**Figure description**:
A text description of a figure or table in the Article, produced by a vision-language model so the figure can be searched like any Chunk.
_Avoid_: caption (the caption is the Article's own text under the figure)

**Citation**:
A reference in an Answer to the section and page of the Chunk that supports it.
_Avoid_: source, reference

### Asking

**Chat mode**:
The UI mode where each Question sees the earlier Turns of its Conversation.
_Avoid_: conversation mode, multi-turn

**Single-question mode**:
The UI mode where each Question stands alone, with no memory of earlier ones.
_Avoid_: one-shot, box mode

**Conversation**:
An ordered set of Turns in one mode. In Single-question mode a Conversation holds exactly one Turn.
_Avoid_: session, thread, chat

**Turn**:
One Question and the Answer the agent gave to it.
_Avoid_: message, exchange, interaction

**Question**:
What the user typed in one Turn.
_Avoid_: query, prompt

**Answer**:
The agent's reply to a Question, grounded only in the Article and carrying Citations.
_Avoid_: response, completion

**Unanswerable question**:
A Question the Article does not support; the correct Answer says so instead of inventing one.
_Avoid_: out-of-scope, off-topic

### Measuring

**Turn metrics**:
What is recorded for each Turn: tokens in and out, model, latency per stage, retrieved Chunks, and whether the cache answered it.
_Avoid_: stats, telemetry, logs

**Evaluation set**:
The fixed list of Questions, each with its expected Answer and page, used to measure retrieval and Answer quality.
_Avoid_: test set, benchmark, golden set
