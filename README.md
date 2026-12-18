# Drone Security Analyst Agent

The prototype processes authored frames and telemetry, indexes evidence, derives contextual events and alerts, and shows them in a React dashboard. It supports both complete batch runs and bounded incremental simulated streams through the same reasoning engine. Public video upload and a real drone connection are not implemented. See [PLAN.md](PLAN.md) and [ENGINEERING_LOG.md](ENGINEERING_LOG.md).

## Repository layout

- `backend/`: FastAPI API, deterministic processing, storage adapters, and tests.
- `frontend/`: React/Vite security analysis workspace.
- `Docs/`: local source material, excluded from version control.

## Local setup

Prerequisites: Python 3.11+ and Node.js 20+ with npm.

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. The Vite development proxy forwards `/api` to FastAPI on port 8000. The Overview page offers `guided_demo`, an authored six-frame scenario with a confirmed vehicle exit and return, two visits, and a gate-loiter alert with supporting frames. The Analysis timeline replays **completed batch results**, not a live drone stream. Alerts, searchable frames, measured evaluation, and a bounded custom-scenario form are also available.

For a static Vercel build, set `VITE_API_BASE_URL` to the public FastAPI origin in the Vercel project before building `frontend/` with `npm run build` (`dist/` is the output). Set `FRONTEND_ORIGINS=https://your-frontend-domain` in the backend environment or ignored `backend/.env` to permit browser requests from that site. `VITE_API_BASE_URL` is public; never put a database credential in a Vite variable. The browser session token is generated locally for a controlled demo, not user accounts. Backend deployment and deployed browser verification remain separate work.

Start the API from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

Copy `backend/.env.example` to `backend/.env`, then put the Supabase PostgreSQL URI after `DATABASE_URL=` in `backend/.env`. The backend loads this file at startup; an already-set process environment variable takes precedence. `backend/.env` is ignored by Git. `LLM_API_KEY` optionally enables hosted Q&A. Never put either secret in frontend code or tracked files.

With no `DATABASE_URL`, the API uses local SQLite at ignored `backend/local.db`. `/ready` reports `local_sqlite`; this is **not Supabase persistence**. With the PostgreSQL URI, the backend applies `backend/app/persistence/schema.sql` at startup and `/ready` reports `supabase_postgres`.

All run endpoints require a private `X-Session-Token` header (16–256 characters). The server hashes it for run ownership. Use an unpredictable token; this lightweight reviewer isolation is not a production account system. Example from PowerShell:

```powershell
$headers = @{ 'X-Session-Token' = 'replace-with-a-long-random-session-token' }
$run = Invoke-RestMethod -Method Post -Headers $headers http://127.0.0.1:8000/runs/scenario/security
Invoke-RestMethod -Headers $headers "http://127.0.0.1:8000/runs/$($run.run_id)/alerts/0/evidence"
```

API routes: `/health`, `/ready`, `/scenarios`, `/videos`, `POST /runs/scenario/{name}`, `POST /runs/custom`, `POST /runs/video`, and `GET /runs/{id}` with `/results`, `/frames`, `/frames/{frame_id}`, `/frames/{frame_id}/image`, `/events`, `/entities`, `/entities/{key}/visits`, `/alerts`, `/alerts/{ordinal}/evidence`, `/summary`; `/evaluation` recomputes the authored scenario comparison and serves the recorded small-sample video metrics. Frame query supports `start_s`, `end_s`, `object_type`, `zone`, `evidence_ref`, `limit`, and `offset`. Video input names only a source in `backend/video_sources.json`; it does not accept arbitrary filesystem paths or uploads. `detector=none|hog|yolox` and `sample_interval_s=1..10` are supported. YOLOX requires the ignored local checkpoint.

The first functional processing slice uses only the Python standard library. Run its tests without installing dependencies:

```powershell
cd backend
& 'C:\Users\prash\AppData\Local\Programs\Python\Python313\python.exe' -m unittest discover -s tests -v
```

The pipeline remains callable in memory. The API stores complete results and normalized frames, observations, entities, events, alerts, and evidence in one transaction. Failed validation runs have `failed` status and no partial evidence.

The optional **incremental simulated stream** uses the same deterministic processor on each received prefix. In Overview, choose an authored scenario and replay interval, create a stream, then use Start/resume, Pause, Step, or Stop in Analysis. The security scenario emits its alert at frame `s3` before final frame `s4`. `POST /streams` creates a run; `GET /stream-scenarios/{name}/frames` supplies the authored feed; `POST /streams/{run_id}/frames` accepts one `FrameInput`; `POST /streams/{run_id}/complete` and `/cancel` end it. Cancelled and restart-interrupted runs retain evidence with a distinct error reason. Pause controls only the browser's request schedule; the backend does not resume a stream after a restart. This is simulated incremental ingestion, not a real drone or live video connection.

With backend dependencies installed, sample either ignored local video and inspect the pipeline result:

```powershell
cd backend
.\.venv\Scripts\python.exe run_video.py driveway_entry --save-frames
.\.venv\Scripts\python.exe run_video.py driveway_overview --save-frames
```

Video source metadata and explicitly simulated telemetry are in `backend/video_sources.json`. Sampled JPEGs and source MP4s remain under ignored `videos/`.

The provisional OpenCV HOG adapter can inspect sampled images for people:

```powershell
cd backend
.\.venv\Scripts\python.exe run_video.py driveway_entry --detect-people
```

Its output is preliminary and does not detect vehicles. The contextual engine runs deterministic visit, loitering, restricted-zone, altitude, and battery rules over observations. It uses seconds since run start so midnight does not reset durations. The API and dashboard are described above.

For local person and vehicle inference, download the Apache-2.0 OpenCV Zoo YOLOX-S checkpoint into the ignored `models/` directory:

```powershell
New-Item -ItemType Directory -Path models -Force | Out-Null
Invoke-WebRequest 'https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx' -OutFile 'models/yolox_s_opencv.onnx'
cd backend
.\.venv\Scripts\python.exe run_video.py clear_car --detector yolox --sample-every 2
```

`backend/video_sources.json` contains demonstration image-space polygons. The detector assigns a box using its bottom-center point. These zones do not track a fixed property as the camera moves; drone telemetry location is a separate field.

To inspect and revise the independent 30-frame labels, generate `videos/evaluation/contact_sheet.jpg`, then edit `backend/evaluation/video_ground_truth.json` before running the comparison. `null` excludes an ambiguous frame/class. Matching means a class is visibly present somewhere in a sampled frame and the detector produces at least one prediction in that class group in that same frame. It does not grade box overlap or object counts.

```powershell
cd backend
.\.venv\Scripts\python.exe -m evaluation.video_sample
.\.venv\Scripts\python.exe -m evaluation.video_evaluate
.\.venv\Scripts\python.exe -m evaluation.replay clear_car
```

Predictions and annotated example frames remain in ignored `videos/evaluation/`. Replay is explicitly labeled as preprocessed; it does not run inference.

Run the reproducible stateless-versus-stateful evaluation and local in-memory benchmark:

```powershell
cd backend
.\.venv\Scripts\python.exe -m evaluation.compare
```

Expected outcomes are in `backend/evaluation/cases.json`; measured results and limitations are recorded in `ENGINEERING_LOG.md`.

## Deployment and release verification

React static site on Vercel; FastAPI on a free Python service; Supabase Postgres for persistent results. Keep credentials in host environment settings and local `.env`, never in Git. Deployment instructions will be added after the first working vertical slice.

The deployable baseline uses the guided scenario and custom input. Ignored local videos and model weights are not available to cloud hosts; live inference remains unavailable there. One small preprocessed video replay is packaged without a model checkpoint or source MP4. `render.yaml` defines a free FastAPI web service; configure `DATABASE_URL` and `FRONTEND_ORIGINS` as private Render environment variables. Deploy `frontend/` as a Vercel Vite project with `VITE_API_BASE_URL` set to the public API origin. Set its root directory to `frontend` and output directory to `dist`.

After deployment, verify the public API `/ready` returns `supabase_postgres`, then open the Vercel site in a fresh session and run the guided scenario, open its alert evidence, search frames, and submit a custom scenario. Free Render services can sleep after inactivity; rehearse a cold start before sharing the link. Check the summary's `mode` field separately from the follow-up answer's `mode`: a deterministic fallback is useful but is not a successful provider response. Production release snapshots are published through the sanitized public mirror; keep source material, local credentials, clips, model weights, and local databases out of it.

## Evidence analyst

The AI Analyst view queries only the active session's completed run. `POST /runs/{id}/analyst/ask` accepts a question and up to four short prior turns; `GET /runs/{id}/analyst/summary` returns a one-sentence summary cached for the unchanged run in the backend process. Both require `X-Session-Token`. Tool calls are read only, bounded, and restricted to that run. Answers label provider versus deterministic fallback and link cited frames or alerts. Deterministic processing remains the only source of events and alerts.

Set `LLM_API_KEY` in ignored `backend/.env` or the backend host's private environment to enable Gemini native function calling. `LLM_MODEL` optionally overrides the default `gemini-3.5-flash-lite`. The key is never sent to the browser. When absent or the provider fails, Q&A uses a limited deterministic fallback.

## Packaged real-video replay

The Overview page offers a preprocessed walking-footage replay. The source is [MART PRODUCTION's aerial walking clip on Pexels](https://www.pexels.com/video/a-drone-footage-of-a-man-and-woman-walking-on-the-road-8865361/), used under the [Pexels license](https://www.pexels.com/license/). Fourteen sampled JPEGs are packaged in `frontend/public/replay/people_walk/`; the corresponding unmodified YOLOX-S predictions and source metadata are in `backend/preprocessed/people_walk.json`. The source MP4 and model checkpoint remain ignored and are not needed at runtime. Predicted boxes are shown over the matching one-second sample; these are model outputs, not manual ground truth. Telemetry is simulated and the full-frame yard zone is an image-space demonstration assumption. No alert is generated by this 14-second sample, and detections do not establish identity, intent, or actual property access. `/replays` lists the package and `POST /runs/replay/people_walk` processes it through the same persistence and evidence path as scenarios.
