<div align="center">

# VeriFrame

**Local-First, Multi-Agent Investigative News-to-Video Engine & MERN Control Workbench**

Turn any breaking topic into a crawled, claim-indexed, narrated, and rendered MP4 video briefing with live SSE execution logs, zero-API local fallbacks, `.webm` media hygiene, and a full MongoDB run ledger.

[![Release](https://img.shields.io/badge/release-v1.0.0-blue?style=flat-square)](https://github.com/chandrasekhar-DEV-CODER/veriframe/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![React](https://img.shields.io/badge/React-18%20%2B%20Vite%206-61DAFB?style=flat-square&logo=react&logoColor=black)](https://vitejs.dev/)
[![Node.js](https://img.shields.io/badge/Node.js-18%2B%20%2B%20Express-339933?style=flat-square&logo=node.js&logoColor=white)](https://nodejs.org/)
[![MongoDB](https://img.shields.io/badge/MongoDB-Mongoose-47A248?style=flat-square&logo=mongodb&logoColor=white)](https://www.mongodb.com/)
[![Ollama](https://img.shields.io/badge/Local%20LLM-Ollama%20qwen2.5%3A3b-000000?style=flat-square)](https://ollama.com/)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)
[![Stars](https://img.shields.io/github/stars/chandrasekhar-DEV-CODER/veriframe?style=social)](https://github.com/chandrasekhar-DEV-CODER/veriframe)

[**Quick Start**](#-quick-start-one-command-setup) · [**Architecture**](#-system-architecture) · [**Features**](#-core-features) · [**API Reference**](#-rest--sse-api-reference) · [**Benchmarks**](#-real-world-benchmarks) · [**Roadmap (v2)**](#-roadmap-v2)

</div>

---

<!--
## Live Preview (Uncomment after adding screenshots to docs/assets/)

![VeriFrame Control Workbench Overview](docs/assets/workbench-overview.png)

| Visual Manifest & `.webm` Hygiene | Knowledge Graph & Sources | Router & Raw Telemetry |
| :---: | :---: | :---: |
| ![Visual Manifest](docs/assets/visual-manifest.png) | ![Knowledge Graph](docs/assets/knowledge-graph.png) | ![Telemetry](docs/assets/telemetry.png) |
-->

## Table of Contents

- [Why VeriFrame?](#why-veriframe)
- [Core Features](#core-features)
- [System Architecture](#-system-architecture)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Quick Start (One-Command Setup)](#-quick-start-one-command-setup)
- [Configuration & Environment Flags](#configuration--environment-flags)
- [Running the Application](#running-the-application)
- [REST & SSE API Reference](#-rest--sse-api-reference)
- [Real-World Benchmarks](#-real-world-benchmarks)
- [Project Structure](#project-structure)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Roadmap (v2)](#-roadmap-v2)
- [Contributing](#contributing)
- [License](#license)

---

## Why VeriFrame?

Most automated video generators are fragile black-box scripts that require expensive cloud APIs, silently fail during long FFmpeg renders, and offer no visibility into *where* claims came from or *which* assets ended up in the final cut.

**VeriFrame** separates execution from observability:
- **Zero-Cost Local-First Engine:** Runs end-to-end on consumer laptops (even 0 GB VRAM / ~6 GB RAM) using `Ollama` (`qwen2.5:3b-instruct`), `edge-tts`, and `FFmpeg`—while supporting opt-in API routing when keys are available.
- **Full Control Plane UI:** A three-column **MERN studio workbench** combining a run navigator, live CLI composer, real-time **Server-Sent Events (SSE)** execution stream, and an artifact inspector for images, knowledge graphs, and telemetry.
- **Graceful Degradation:** If MongoDB is stopped locally, Express automatically falls back to reading `runs/live_*` folders directly from disk so your workflow never blocks.

---

## Core Features

### 1. Three-Column Studio Workbench (React + Vite + Tailwind)
- **Left Column — Run & Session Sidebar:** Browse, search, and filter runs (`all`, `completed`, `running`, `failed`), manually sync disk runs with MongoDB, and inspect at-a-glance badges for image count, clip count, `Script Only` vs. `MP4`, and total runtime.
- **Center Column — Briefing Composer & Live Console:** Configure topic, `--max-pages`, `--max-hops`, language, `Allow Verify API`, `Allow Video API`, and `Render MP4` toggles. Preview the exact CLI command before launching, track 6 execution stage cards live, and monitor unbuffered SSE logs with 15s progress heartbeats.
- **Right Column — Artifact & Inspector Canvas:**
  - **Visual Manifest Tab:** Summary cards (`Unique Images Used`, `Unique Clips Used`, `Total Tracked Assets`, `Zero .webm Status`), thumbnail gallery with lightbox preview, and inline MP4/SRT player backed by HTTP 206 byte-range streaming.
  - **Knowledge Graph Tab:** Indexed sources with credibility scores, claims, edges, RAG matches, and research dossier.
  - **Router & Telemetry Tab:** Active device tier (`tier1_compact`), video/verification routing decisions, proportional stage timing bars, and raw JSON inspector (`run_telemetry.json`, `used_visual_manifest.json`, `video_dealing.json`, `research_dossier.json`, `knowledge_graph.json`).

### 2. Python Execution & Media Pipeline (`src/veriframe/`)
- **Live Web & News Crawling:** Fetches topic-relevant sources with configurable page count (`--max-pages`) and multi-hop depth (`--max-hops`), accurately timed via `crawl_sec`.
- **Hybrid RAG & Knowledge Graph:** Indexes crawled sources, extracts claims, builds edges, and hydrates `nodes` in `knowledge_graph.json`.
- **Hardware-Aware Routing:** Probes CUDA VRAM, system RAM, and CPU cores (`device_llm.py`, `open_video_router.py`, `verification_router.py`) to choose local fallbacks (`stock_ken_burns` + `local_heuristic_fallback`) when API gates are off.
- **Media Hygiene & `.webm` Filtering:** Automatically detects and purges incompatible `.webm` clips prior to rendering and writes a deduplicated `used_visual_manifest.json`.
- **Optional Temp Media Cleanup:** Set `VERIFRAME_CLEANUP_TEMP_MEDIA=1` to automatically clear bulky intermediate `broll/`, `broll_video/`, and `beats/` directories after rendering while preserving final MP4, SRT, manifests, and telemetry JSON.

---

## System Architecture

```mermaid
flowchart TB
    subgraph Client ["Presentation Layer — React + Vite (:5173)"]
        Sidebar["Run Sidebar\n(Search / Filter / Sync)"]
        Composer["Briefing Composer\n(CLI Preview + Live SSE)"]
        Inspector["Artifact Canvas\n(Manifest / KG / Telemetry)"]
    end

    subgraph Server ["Control Plane — Node.js + Express (:5050)"]
        REST["REST API\n(/api/runs, /api/system)"]
        SSE["SSE Streamer\n(Live Logs + Heartbeats)"]
        Runner["Child Process Bridge\n(python -u -m veriframe.cli_live)"]
        Media["Asset & Video Server\n(HTTP 206 Range Stream)"]
    end

    subgraph Storage ["Persistence Layer"]
        Mongo[("MongoDB\nbriefingruns collection")]
        Disk[("runs/<runId>/output/\nMP4 · SRT · JSON · broll/")]
    end

    subgraph Engine ["Execution Engine — Python .venv"]
        Crawl["Crawler & Claim Extractor"]
        KG["Hybrid RAG & Knowledge Graph"]
        Script["Scriptwriter\n(Ollama qwen2.5:3b-instruct)"]
        TTS["Voiceover (edge-tts)"]
        FFmpeg["Media Filter + FFmpeg Render"]
    end

    Client <-->|HTTP / Vite Proxy| REST
    Composer <-->|EventSource SSE| SSE
    Inspector <-->|Thumbnails / MP4| Media
    REST <--> Mongo
    REST <--> Disk
    Media <--> Disk
    REST --> Runner
    Runner -->|stdout/stderr + poll| SSE
    Runner -->|spawns| Crawl --> KG --> Script --> TTS --> FFmpeg --> Disk



    ```markdown
## Tech Stack

- **Frontend:** React 18, Vite 6, Tailwind CSS, Fetch API, Server-Sent Events (`EventSource`)
- **Backend:** Node.js 18+, Express.js, Mongoose, Node `child_process`
- **Database:** MongoDB (local instance or MongoDB Atlas) with automatic disk fallback
- **Python Pipeline:** Python 3.10+, Ollama (`qwen2.5:3b-instruct`), Edge TTS (`en-IN-NeerjaNeural`), FFmpeg, `pytest`
- **Scripts & Git:** Git, GitHub, `scripts/start_workbench.bat`

---

## Prerequisites

Make sure these tools are installed on your machine before setup:

1. **Git**
2. **Python 3.10+** (with `venv` / `pip`)
3. **Node.js 18+** & `npm`
4. **FFmpeg** (available in `PATH` for MP4 rendering and media inspection)
5. **MongoDB** (local service on `mongodb://127.0.0.1:27017` or a MongoDB Atlas URI; Express falls back to disk scanning if offline)
6. **Ollama** (optional for API-free local script generation; pull `qwen2.5:3b-instruct`)

---

## Quick Start

### Windows (PowerShell / Command Prompt)

```powershell
git clone [https://github.com/chandrasekhar-DEV-CODER/veriframe.git](https://github.com/chandrasekhar-DEV-CODER/veriframe.git) && cd veriframe && python -m venv .venv && .\.venv\Scripts\pip install -r requirements.txt && npm --prefix server install && npm --prefix client install && copy server\.env.example server\.env
```

### Git Bash / Linux / macOS

```bash
git clone [https://github.com/chandrasekhar-DEV-CODER/veriframe.git](https://github.com/chandrasekhar-DEV-CODER/veriframe.git) && cd veriframe && \
python -m venv .venv && \
(source .venv/Scripts/activate 2>/dev/null || source .venv/bin/activate) && \
pip install -r requirements.txt && \
npm --prefix server install && \
npm --prefix client install && \
cp -n server/.env.example server/.env
```

### Pull Default Local Model (Optional — Zero-API Mode)

```bash
ollama pull qwen2.5:3b-instruct
```

---

## Configuration & Environment Flags

### Backend Environment (`server/.env`)

Created from `server/.env.example`:

```env
PORT=5050
MONGO_URI=mongodb://127.0.0.1:27017/veriframe
```

### Python Pipeline Environment Flags

| Flag | Default | Values | Behavior |
| :--- | :---: | :---: | :--- |
| `VERIFRAME_ALLOW_VIDEO_API` | `0` | `0` / `1` | `0` uses `device_local_fallback` (`stock_ken_burns`); `1` allows configured video API routing |
| `VERIFRAME_ALLOW_VERIFY_API` | `0` | `0` / `1` | `0` uses `local_heuristic_fallback`; `1` allows verification API calls |
| `VERIFRAME_CLEANUP_TEMP_MEDIA` | `0` | `0` / `1` | `1` deletes intermediate `broll/`, `broll_video/`, and `beats/` after rendering while keeping final MP4, SRT, manifests, and JSON |
| `PYTHONPATH` | `src` | path | Required when invoking `python -m veriframe.cli_live` from the repo root |

---

## Running the Application

### 1. One-Click Launcher (`scripts/start_workbench.bat`)

```cmd
scripts\start_workbench.bat
```

### 2. Start Services Manually in Two Terminals

```bash
# Terminal 1: Express Control Plane (:5050)
cd server && npm start
```

```bash
# Terminal 2: React + Vite Workbench UI (:5173)
cd client && npm run dev
```

- **Workbench UI:** `http://127.0.0.1:5173`
- **Health Endpoint:** `http://127.0.0.1:5050/api/health`

### 3. Headless Python CLI Execution

```bash
VERIFRAME_ALLOW_VIDEO_API=0 \
VERIFRAME_ALLOW_VERIFY_API=0 \
VERIFRAME_CLEANUP_TEMP_MEDIA=1 \
PYTHONPATH=src \
.venv/Scripts/python.exe -m veriframe.cli_live \
  --topic "India semiconductor manufacturing plants 2026" \
  --lang en \
  --max-pages 4 \
  --max-hops 0 \
  --render
```

---

## REST & SSE API Reference

| Method | Route | Purpose |
| :---: | :--- | :--- |
| `GET` | `/api/health` | Checks server health and MongoDB connection status |
| `GET` | `/api/system/capabilities` | Probes hardware tier, VRAM, RAM, CPU cores, and Ollama availability |
| `GET` | `/api/runs` | Lists runs sorted newest-first (MongoDB with disk fallback) |
| `POST` | `/api/runs/sync` | Syncs `runs/` directories from disk into MongoDB |
| `POST` | `/api/runs` | Creates a run record and spawns `veriframe.cli_live` |
| `GET` | `/api/runs/:runId` | Returns detailed run metadata, manifest, knowledge graph, and telemetry |
| `GET` | `/api/runs/:runId/stream` | Streams live SSE events (`snapshot`, `log`, `stage`, `artifact`, `done`, plus 15s heartbeats) |
| `POST` | `/api/runs/:runId/cancel` | Stops an active run process |
| `GET` | `/api/runs/:runId/assets/:folder/:filename` | Serves generated images and assets from `output/` |
| `GET` | `/api/runs/:runId/video` | Streams `veriframe_upgraded.mp4` using HTTP 206 byte-range requests |
| `GET` | `/api/runs/:runId/subtitles` | Serves `veriframe_upgraded.srt` |

---

## Project Structure

```text
veriframe/
├── client/
│   ├── src/
│   │   ├── api/veriframeApi.js
│   │   └── components/
│   │       ├── BriefingComposer.jsx
│   │       ├── InspectorCanvas.jsx
│   │       ├── KnowledgeGraphTab.jsx
│   │       ├── LiveConsole.jsx
│   │       ├── PipelineStages.jsx
│   │       ├── RunSidebar.jsx
│   │       ├── TelemetryTab.jsx
│   │       └── VisualManifestTab.jsx
│   └── vite.config.js
├── server/
│   ├── src/
│   │   ├── config/env.js
│   │   ├── db/mongo.js
│   │   ├── models/BriefingRun.js
│   │   ├── routes/
│   │   │   ├── runs.js
│   │   │   └── system.js
│   │   └── services/
│   │       ├── diskReader.js
│   │       ├── pipelineRunner.js
│   │       ├── runStore.js
│   │       └── systemProbe.js
│   └── tests/server.test.js
├── scripts/
│   └── start_workbench.bat
├── src/veriframe/
│   └── pipeline/daily_live_runner.py
├── tests/
└── runs/
```

---

## Testing

```bash
# Python tests
PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q \
  tests/test_verification_router.py \
  tests/test_open_video_router.py \
  tests/test_device_and_live_runner.py \
  tests/test_engine_overrides.py

# Express control plane tests
npm --prefix server test

# React production bundle check
npm --prefix client run build
```

---

## Troubleshooting

- **Port `5050` already in use (`EADDRINUSE`) or Vite moves to `5174`:** Stop any leftover Node/Vite process on ports `5050` or `5173`, then re-run `scripts/start_workbench.bat`.
- **Run shows `0 images` and `No MP4`:** Confirm `Render MP4` (`--render`) is toggled **ON** in the Briefing Composer; script-only runs stop after script generation.
- **Video does not play in the UI:** Test `http://127.0.0.1:5050/api/runs/<runId>/video` directly to verify HTTP `206 Partial Content` and check that `veriframe_upgraded.mp4` is encoded with `h264` and `yuv420p`.
- **`runs/` takes too much disk space:** Enable `VERIFRAME_CLEANUP_TEMP_MEDIA=1` for future runs to clean up intermediate `broll/`, `broll_video/`, and `beats/` folders while keeping final outputs.

---

## Roadmap

Planned improvements for **v2** after the `v1.0.0` release:

- **Scriptwriter Anti-Leak & Distinct Beat Roles:** Clean raw headlines and publisher suffixes before prompting, enforce non-overlapping narrative roles across beats, and filter duplicate phrasing.
- **Two-Layer Hybrid Crawler:** Combine a curated registry of 300+ trusted sources (by category and credibility tier) with dynamic multi-hop link discovery and richer multi-claim extraction per article.
- **Beat-Specific Visual Queries & Relevance Filtering:** Generate concrete visual noun-phrase queries per beat, add resolution/aspect-ratio thresholds, and support optional local visual relevance scoring.
- **UI Temp Media Cleanup Action:** Add a button in the workbench to prune intermediate run media on demand.
- **Rate-Limit Fast Fallback:** Avoid repeated retries when an external LLM returns HTTP `429`, falling back cleanly to local Ollama.

---

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feat/your-improvement`)
3. Commit your changes (`git commit -m "feat: add your improvement"`)
4. Push to your branch (`git push origin feat/your-improvement`)
5. Open a Pull Request

If you find VeriFrame useful, please consider starring the repository!

## License

Released under the [PolyForm Noncommercial License 1.0.0](LICENSE).

---

## Git Push Commands

```bash
cd /d/veriframe && \
git add README.md && \
git commit -m "docs: complete v1 README" && \
git push origin main
```
