import fs from 'node:fs';
import path from 'node:path';
import { env } from '../config/env.js';

const IGNORED_RUN_DIRS = new Set(['daily_logs']);
const IMAGE_EXTS = new Set(['.jpg', '.jpeg', '.png', '.webp']);
const VIDEO_EXTS = new Set(['.mp4', '.webm', '.ogv', '.mov', '.mkv']);

export const PIPELINE_STAGES = [
  { id: 'topic_crawl', label: 'Topic & Crawl' },
  { id: 'hybrid_rag', label: 'Hybrid RAG & Knowledge Graph' },
  { id: 'script_voiceover', label: 'Script & Voiceover' },
  { id: 'verify_hygiene', label: 'Priority Verification & Media Hygiene' },
  { id: 'video_manifest', label: 'Video Router & Visual Manifest' },
  { id: 'render', label: 'Render' },
];

export function createInitialStages(renderEnabled = true) {
  const stages = {};
  for (const s of PIPELINE_STAGES) {
    stages[s.id] = {
      id: s.id,
      label: s.label,
      status: !renderEnabled && ['verify_hygiene', 'video_manifest', 'render'].includes(s.id)
        ? 'pending'
        : 'pending',
      detail: '',
      durationSec: null,
    };
  }
  return stages;
}

function safeReadJson(filePath) {
  try {
    if (!fs.existsSync(filePath)) return null;
    const raw = fs.readFileSync(filePath, 'utf8').trim();
    if (!raw) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function safeReadText(filePath) {
  try {
    if (!fs.existsSync(filePath)) return null;
    return fs.readFileSync(filePath, 'utf8');
  } catch {
    return null;
  }
}

function listFilesInDir(dirPath, allowedExts) {
  try {
    if (!fs.existsSync(dirPath)) return [];
    return fs
      .readdirSync(dirPath, { withFileTypes: true })
      .filter((entry) => entry.isFile() && allowedExts.has(path.extname(entry.name).toLowerCase()))
      .map((entry) => {
        const fullPath = path.join(dirPath, entry.name);
        const stat = fs.statSync(fullPath);
        return {
          filename: entry.name,
          ext: path.extname(entry.name).toLowerCase(),
          sizeBytes: stat.size,
          modifiedAt: stat.mtime.toISOString(),
        };
      })
      .sort((a, b) => a.filename.localeCompare(b.filename, undefined, { numeric: true }));
  } catch {
    return [];
  }
}

export function parseRunTimestamp(runId, fallbackDate) {
  const liveMatch = /^live_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})(?:_|$)/.exec(runId);
  if (liveMatch) {
    const [, y, m, d, hh, mm, ss] = liveMatch;
    return new Date(Date.UTC(Number(y), Number(m) - 1, Number(d), Number(hh), Number(mm), Number(ss)));
  }
  const dateMatch = /(\d{4})_(\d{2})_(\d{2})/.exec(runId);
  if (dateMatch && !fallbackDate) {
    const [, y, m, d] = dateMatch;
    return new Date(Date.UTC(Number(y), Number(m) - 1, Number(d)));
  }
  return fallbackDate || new Date();
}

export function resolveRunOutputDir(runId) {
  const runRoot = path.join(env.runsDir, runId);
  if (!fs.existsSync(runRoot)) return null;
  const outputSub = path.join(runRoot, 'output');
  const outDir = fs.existsSync(outputSub) ? outputSub : runRoot;
  return { runRoot, outDir };
}

export function readRunFromDisk(runId, { includeFullArtifacts = true } = {}) {
  const dirs = resolveRunOutputDir(runId);
  if (!dirs) return null;
  const { runRoot, outDir } = dirs;

  const rootStat = fs.statSync(runRoot);
  const telemetry = safeReadJson(path.join(outDir, 'run_telemetry.json'));
  const manifest = safeReadJson(path.join(outDir, 'used_visual_manifest.json'));
  const dossier = safeReadJson(path.join(outDir, 'research_dossier.json'));
  const videoDealing = safeReadJson(path.join(outDir, 'video_dealing.json'));
  const knowledgeGraph = safeReadJson(path.join(outDir, 'knowledge_graph.json'));
  const liveInspection = safeReadJson(path.join(outDir, 'live_script_inspection.json'));

  const brollFiles = listFilesInDir(path.join(outDir, 'broll'), IMAGE_EXTS).map((f) => ({
    ...f,
    url: `/api/runs/${encodeURIComponent(runId)}/assets/broll/${encodeURIComponent(f.filename)}`,
  }));
  const brollVideoFiles = listFilesInDir(path.join(outDir, 'broll_video'), VIDEO_EXTS).map((f) => ({
    ...f,
    url: `/api/runs/${encodeURIComponent(runId)}/assets/broll_video/${encodeURIComponent(f.filename)}`,
  }));

  const mp4File = path.join(outDir, 'veriframe_upgraded.mp4');
  const srtFile = path.join(outDir, 'veriframe_upgraded.srt');
  const hasMp4 = fs.existsSync(mp4File);
  const hasSrt = fs.existsSync(srtFile);
  const mp4SizeBytes = hasMp4 ? fs.statSync(mp4File).size : 0;
  const hasUpgradedBeats = fs.existsSync(path.join(outDir, 'upgraded_beats'));

  const usedImages = Array.isArray(manifest?.used_images) ? manifest.used_images : [];
  const usedClips = Array.isArray(manifest?.used_clips) ? manifest.used_clips : [];
  const uniqueImagesUsed =
    typeof manifest?.unique_images_used === 'number' ? manifest.unique_images_used : usedImages.length;
  const uniqueClipsUsed =
    typeof manifest?.unique_clips_used === 'number' ? manifest.unique_clips_used : usedClips.length;

  const webmInClips = usedClips.filter((c) => String(c).toLowerCase().endsWith('.webm'));
  const webmInDir = brollVideoFiles.filter((f) => f.ext === '.webm').map((f) => f.filename);
  const webmFiles = Array.from(new Set([...webmInClips, ...webmInDir]));
  const webmCount = webmFiles.length;

  const topic =
    dossier?.topic ||
    videoDealing?.topic ||
    liveInspection?.topic ||
    telemetry?.topic ||
    runId.replace(/_/g, ' ');

  const engineUsed = telemetry?.engine_used || videoDealing?.engine_used || null;
  const stageTimings = telemetry?.stage_timings_sec || null;
  const hybridStats = telemetry?.hybrid_stats || (knowledgeGraph
    ? {
        sources_indexed: Array.isArray(knowledgeGraph.sources) ? knowledgeGraph.sources.length : 0,
        claims_indexed: Array.isArray(knowledgeGraph.claims) ? knowledgeGraph.claims.length : 0,
        top_rag_matches: Array.isArray(knowledgeGraph.claims) ? Math.min(8, knowledgeGraph.claims.length) : 0,
      }
    : null);

  const beatsList = videoDealing?.beats || videoDealing?.script_beats || [];
  const beatsGenerated =
    typeof telemetry?.beats_generated === 'number' ? telemetry.beats_generated : beatsList.length;

  let status = 'failed';
  if (telemetry || hasMp4) {
    status = 'completed';
  } else if (videoDealing && !hasUpgradedBeats) {
    status = 'completed';
  }

  const startedAt = parseRunTimestamp(runId, rootStat.birthtime || rootStat.mtime);
  const completedAt =
    status === 'completed'
      ? stageTimings?.total_sec
        ? new Date(startedAt.getTime() + Number(stageTimings.total_sec) * 1000)
        : rootStat.mtime
      : null;

  const videoStage =
    telemetry?.render?.veo_clips_generated > 0 || engineUsed?.video_backend === 'veo'
      ? 'api_chain'
      : 'device_local_fallback';
  const verifyStage =
    engineUsed?.vision_backend === 'gemini' || engineUsed?.vision_backend === 'gemini_api'
      ? 'api_chain'
      : 'local_heuristic_fallback';

  const stages = createInitialStages(hasMp4 || hasUpgradedBeats || Boolean(telemetry?.render));
  stages.topic_crawl = {
    id: 'topic_crawl',
    label: 'Topic & Crawl',
    status: dossier || knowledgeGraph ? 'completed' : status === 'failed' ? 'failed' : 'pending',
    detail: dossier ? `${dossier.sources_analyzed ?? telemetry?.articles_crawled ?? 0} articles` : '',
    durationSec: stageTimings?.crawl_sec ?? null,
  };
  stages.hybrid_rag = {
    id: 'hybrid_rag',
    label: 'Hybrid RAG & Knowledge Graph',
    status: knowledgeGraph ? 'completed' : dossier ? 'skipped' : status === 'failed' ? 'failed' : 'pending',
    detail: hybridStats
      ? `${hybridStats.sources_indexed} sources · ${hybridStats.claims_indexed} claims`
      : '',
    durationSec: stageTimings?.hybrid_index_sec ?? null,
  };
  stages.script_voiceover = {
    id: 'script_voiceover',
    label: 'Script & Voiceover',
    status: videoDealing ? 'completed' : status === 'failed' ? 'failed' : 'pending',
    detail: beatsGenerated ? `${beatsGenerated} beats · ${engineUsed?.llm_model || 'local'}` : '',
    durationSec: stageTimings?.script_sec ?? telemetry?.script_sec ?? null,
  };
  stages.verify_hygiene = {
    id: 'verify_hygiene',
    label: 'Priority Verification & Media Hygiene',
    status:
      manifest || brollFiles.length > 0 || hasMp4
        ? 'completed'
        : videoDealing && !hasUpgradedBeats && !telemetry?.render
          ? 'skipped'
          : status === 'failed'
            ? 'failed'
            : 'pending',
    detail: `${verifyStage === 'api_chain' ? 'API chain' : 'Local heuristic'} · ${webmCount} .webm`,
    durationSec: null,
  };
  stages.video_manifest = {
    id: 'video_manifest',
    label: 'Video Router & Visual Manifest',
    status: manifest
      ? 'completed'
      : hasMp4
        ? 'completed'
        : videoDealing && !hasUpgradedBeats && !telemetry?.render
          ? 'skipped'
          : status === 'failed'
            ? 'failed'
            : 'pending',
    detail: `${videoStage} · ${uniqueImagesUsed} imgs / ${uniqueClipsUsed} clips`,
    durationSec: stageTimings?.broll_sec ?? null,
  };
  stages.render = {
    id: 'render',
    label: 'Render',
    status: hasMp4
      ? 'completed'
      : videoDealing && !hasUpgradedBeats && !telemetry?.render
        ? 'skipped'
        : status === 'failed'
          ? 'failed'
          : 'pending',
    detail: hasMp4
      ? `${telemetry?.render?.total_duration_sec ? `${telemetry.render.total_duration_sec}s MP4` : 'MP4 ready'}`
      : 'No MP4',
    durationSec: stageTimings?.render_sec ?? null,
  };

  const summaryMetrics = {
    uniqueImagesUsed,
    uniqueClipsUsed,
    totalTrackedAssets: uniqueImagesUsed + uniqueClipsUsed,
    brollDirectoryCount: brollFiles.length,
    brollVideoDirectoryCount: brollVideoFiles.length,
    webmCount,
    zeroWebmClean: webmCount === 0,
    articlesCrawled:
      telemetry?.articles_crawled ?? dossier?.sources_analyzed ?? hybridStats?.sources_indexed ?? 0,
    sourcesIndexed: hybridStats?.sources_indexed ?? 0,
    claimsIndexed: hybridStats?.claims_indexed ?? 0,
    topRagMatches: hybridStats?.top_rag_matches ?? 0,
    beatsGenerated,
    totalDurationSec: stageTimings?.total_sec ?? null,
    stageTimingsSec: stageTimings,
    deviceTier: telemetry?.device_tier || dossier?.device_tier || null,
    selectedLlm: telemetry?.selected_llm || dossier?.selected_llm || null,
    engineUsed,
    videoRouterPlan: {
      stage: videoStage,
      backend: engineUsed?.video_backend || 'stock_ken_burns',
      veoClipsGenerated: telemetry?.render?.veo_clips_generated ?? 0,
      motionCutsUsed: telemetry?.render?.motion_cuts_used ?? 0,
      totalCuts: telemetry?.render?.total_cuts ?? 0,
    },
    verifyRouterStatus: {
      stage: verifyStage,
      visionBackend: engineUsed?.vision_backend || 'local_heuristic',
      webmFiles,
      zeroWebmClean: webmCount === 0,
    },
    hasMp4,
    hasSrt,
    mp4SizeBytes,
    mp4Path: hasMp4 ? path.relative(env.veriframeRoot, mp4File) : null,
    srtPath: hasSrt ? path.relative(env.veriframeRoot, srtFile) : null,
  };

  const record = {
    runId,
    topic,
    autoTopic: false,
    category: 'india_tech',
    lang: 'en',
    maxPages: summaryMetrics.articlesCrawled || 4,
    maxHops: 0,
    allowVideoApi: videoStage === 'api_chain',
    allowVerifyApi: verifyStage === 'api_chain',
    render: hasMp4 || hasUpgradedBeats,
    status,
    runDir: path.relative(env.veriframeRoot, runRoot),
    cliCommand: `python -m veriframe.cli_live --topic "${topic}" --run-dir runs/${runId}${hasMp4 ? ' --render' : ''}`,
    currentStage: status === 'completed' ? 'completed' : 'failed',
    stages,
    summaryMetrics,
    startedAt: startedAt.toISOString(),
    completedAt: completedAt ? completedAt.toISOString() : null,
    createdAt: startedAt.toISOString(),
    updatedAt: rootStat.mtime.toISOString(),
    origin: 'disk_sync',
  };

  if (includeFullArtifacts) {
    record.artifacts = {
      usedVisualManifest: manifest,
      knowledgeGraph,
      researchDossier: dossier,
      videoDealing,
      runTelemetry: telemetry,
      liveScriptInspection: liveInspection,
      brollFiles,
      brollVideoFiles,
      srtText: hasSrt ? safeReadText(srtFile) : null,
      mp4Url: hasMp4 ? `/api/runs/${encodeURIComponent(runId)}/video` : null,
      srtUrl: hasSrt ? `/api/runs/${encodeURIComponent(runId)}/subtitles` : null,
    };
  }

  return record;
}

export function scanAllRunsFromDisk() {
  if (!fs.existsSync(env.runsDir)) return [];
  const entries = fs.readdirSync(env.runsDir, { withFileTypes: true });
  const runs = [];
  for (const entry of entries) {
    if (!entry.isDirectory() || IGNORED_RUN_DIRS.has(entry.name)) continue;
    const item = readRunFromDisk(entry.name, { includeFullArtifacts: false });
    if (item) runs.push(item);
  }
  runs.sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime());
  return runs;
}
