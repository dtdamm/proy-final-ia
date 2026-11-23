# Product

<!-- impeccable:product-schema 1 -->

All facts below are inferred from `docs/build-brief.md`, `GLOSSARY.md` and the rubric images; no interview was run (built by a subagent with no answer channel).

## Platform

web

## Stack

delegated: React + Vite + TypeScript, served by nginx in Docker (set by the build brief).

## Users

- Students and graders of a university AI course evaluating a RAG agent during a live demo, on a laptop or projector, or reached publicly through ngrok on a phone.
- An admin (the project team) inspecting Turn metrics on `/admin`.

## Product Purpose

Answer Questions about one scientific Article ("LLM-based multi-agent systems for code generation: A multi-vocal literature review", JSS 2027) using only that Article, with Citations by section and page, and refuse Unanswerable questions honestly. Success is graded by the rubric: clear, usable UI with loading and error states, visible Citations, history kept in Chat mode; an `/admin` panel with tokens, Questions, Answers, latency, extra metrics, filters and charts, protected.

## Positioning

A single-Article research assistant whose every Answer points to the page it came from, and that says "the Article does not cover this" instead of guessing.

## Operating Context

Live classroom demo; graders ask arbitrary Questions in Spanish or English. The admin panel is shown to prove metrics come from PostgreSQL.

## Capabilities and Constraints

- Two modes: Chat mode (Turns share a Conversation) and Single-question mode (no history).
- Answers stream token by token (SSE).
- UI text in Spanish; Answers follow the Question's language.
- Vocabulary from `GLOSSARY.md`: Article, Chunk, Citation, Turn, Conversation, Question, Answer.

## Evidence on Hand

The Article PDF at the repo root. No logos, testimonials or brand assets exist; none may be invented.

## Product Principles

1. Every Answer shows where it came from.
2. Honest refusal beats a confident invention.
3. The numbers on `/admin` are real rows, never estimates.
