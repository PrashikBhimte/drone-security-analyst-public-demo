# Project plan

## Goal and scope

Deliver a publicly accessible security analyst demo that processes timestamped simulated frames and telemetry, indexes frames, tracks context across time, and produces evidence-backed security and safety alerts. Add short video upload and timed stream replay through the same observation pipeline. The dashboard, summary, and evidence queries support reviewer inspection.

## Compact feature specification

**Property-owner value:** Turn repeated property observations into a searchable record of what happened, with timely security and drone-safety recommendations that a person can verify against cited evidence.

1. **Index and retrieve:** Every accepted frame records a run-scoped ID, timestamp, provenance, telemetry status, and structured observations; a reviewer can filter a completed run by time, object class, and zone and open the matching frame.
2. **Reason across time:** On the authored guided scenario, repeated sightings before a positive exit count as one vehicle visit; the confirmed exit and later return count as a second visit. Missing detections alone never confirm an exit.
3. **Explain alerts:** A sustained gate presence triggers one deterministic loitering alert at the configured duration, with severity, rule version, timestamp, recommended human action, evidence status, and clickable supporting frame IDs; repeated frames do not duplicate the ongoing alert.

## Architecture

React dashboard (Vercel) -> FastAPI (free Python host) -> Supabase Postgres. FastAPI receives run requests, validates and orders inputs, converts scenario descriptions or sampled video frames into observations, updates tracks and events, evaluates deterministic rules, and stores frames, observations, events, and alerts. React reads results and shows supporting evidence. Optional AI prose consumes indexed facts and has a deterministic fallback. Model inference is an adapter; the checkpoint and host remain undecided until benchmarking.

The video path is upload -> validate -> decode and sample -> detector -> normalized observations. The scenario path supplies normalized observations directly. The stream mode replays timestamped video and telemetry through the same interface. No 24/7 stream receiver is promised for free hosting.

## Stages and acceptance criteria

1. **Scenarios and contracts (2 h):** define zones, timestamps, telemetry, observation schema, expected outputs, and permitted clips. At least three scenarios cover ordinary, security, and safety activity.
2. **Replay and index (3 h):** ingest scenarios idempotently; every frame is queryable by time and object; malformed input is reported.
3. **Context and rules (4 h):** tracks and events support duration and return visits; alerts cite frame IDs, rule IDs, and telemetry where relevant; duplicate frames do not duplicate alerts.
4. **Baseline experiment (2 h):** run stateless and stateful processors on identical labeled observations; report precision, recall, false alerts, alert delay, and errors.
5. **Video model decision and upload (3-4 h):** compare candidate checkpoint license, load time, CPU latency, memory, and detection errors; upload a bounded clip and persist detections with timestamps.
6. **Dashboard (2-3 h):** reviewer can run a scenario, inspect progress, search frames, and open alert evidence. AI outage leaves core features usable.
7. **Deploy and rehearse (2 h):** public frontend, API, and database work after cold start; timed stream replay follows the same processing contract.
8. **Report and walkthrough (3-4 h):** publish a short report and a 5-8 minute narrated demo with working public links.

Protect final time for deployment, report, and narrated walkthrough. Cut real-video sophistication, open-ended questions, AI prose, and visual polish before cutting indexing, contextual alerts, experiments, or deliverables.

## Test matrix

Frame search by time and object; brief gate pass without alert; sustained presence with one alert; separate vehicle visits with cautious identity claims; telemetry threshold; missing or out-of-order data; deterministic replay; labeled video-frame detections and throughput; invalid upload; AI failure fallback; deployed cold start.

## Initial demo and evidence contract

- **Ordinary:** a visitor passes from gate to driveway. Expected: indexed person frames `o2`, `o3`; no alert.
- **Security:** the same authored person remains at the gate from second 0 through second 120. Expected: one `gate_loiter` alert at `s3`, citing `s1` and `s3`.
- **Safety:** altitude crosses 60 m at `t2` and remains high at `t3`. Expected: one `altitude_limit` alert citing `t2`.
- Each frame has an ID, monotonic scenario timestamp, description, telemetry, and zero or more authored observations. Scenario `entity_hint` is an explicit continuity label for testing reasoning, not a model-generated identity claim.
- Pexels is the first candidate source for later video tests. Candidate footage must be inspected and labeled before claiming detector performance; source clips are kept out of Git.
