# Engineering instructions

- Keep the confidential source document and organization identity out of tracked files, generated outputs, logs, prompts sent to external services, and commits. Preserve its existing ignore rule. Do not push without explicit instruction.
- Build one user-facing application: React on Vercel, FastAPI for ingestion and reasoning, and Supabase Postgres for durable indexed results. Keep local development possible without cloud credentials.
- Support three modes in order: deterministic scenario replay, bounded video upload, and timed stream replay through the same ingestion contract. Do not claim continuous live-stream support until it works end to end.
- Keep model inference behind an adapter. Select a detector only after checking checkpoint license, CPU speed, memory, and errors on representative clips. Do not infer personal identity or exact vehicle identity without evidence.
- Deterministic processing owns events and alerts. AI-generated text may summarize evidence but must not be required for ingestion, indexing, or alerting. Link every alert to supporting frames and rule version.
- Make replay idempotent. Record source type, timestamps, model version, uncertainty, and failures. Preserve a stateless baseline for the context experiment.
- Prefer small modules and standard libraries where practical. Add dependencies only when used. Write tests for behavior and failure cases, not implementation details.
- Never commit secrets, source videos without redistribution rights, model weights, local databases, uploads, or generated artifacts.
- Update ENGINEERING_LOG.md with consequential decisions, measured results, failures, and AI contributions as work proceeds.
