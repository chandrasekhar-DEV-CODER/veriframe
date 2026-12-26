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
