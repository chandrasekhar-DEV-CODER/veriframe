import { isMongoConnected } from '../db/mongo.js';
import { BriefingRun } from '../models/BriefingRun.js';
import { readRunFromDisk, scanAllRunsFromDisk } from './diskReader.js';

function stripToSummary(run) {
  return {
    runId: run.runId,
    topic: run.topic,
    autoTopic: Boolean(run.autoTopic),
    category: run.category || 'india_tech',
    lang: run.lang || 'en',
    maxPages: run.maxPages ?? 4,
    maxHops: run.maxHops ?? 0,
    allowVideoApi: Boolean(run.allowVideoApi),
    allowVerifyApi: Boolean(run.allowVerifyApi),
    render: Boolean(run.render),
    status: run.status,
    runDir: run.runDir,
    cliCommand: run.cliCommand,
    currentStage: run.currentStage,
    stages: run.stages || {},
    summaryMetrics: run.summaryMetrics || {},
    startedAt: run.startedAt,
    completedAt: run.completedAt,
    createdAt: run.createdAt,
    updatedAt: run.updatedAt,
    origin: run.origin || 'disk_sync',
  };
}

export async function syncRunsWithMongo(activeRunsMap = new Map()) {
  const diskRuns = scanAllRunsFromDisk();
  if (!isMongoConnected()) {
    return { synced: 0, inserted: 0, updated: 0, diskCount: diskRuns.length, mode: 'disk_fallback' };
  }

  const existingDocs = await BriefingRun.find({}, { logs: 0 }).lean();
  const byId = new Map(existingDocs.map((d) => [d.runId, d]));
  let inserted = 0;
  let updated = 0;

  for (const disk of diskRuns) {
    if (activeRunsMap.has(disk.runId)) continue;
    const existing = byId.get(disk.runId);
    if (!existing) {
      await BriefingRun.create({
        runId: disk.runId,
        topic: disk.topic,
        autoTopic: disk.autoTopic,
        category: disk.category,
        lang: disk.lang,
        maxPages: disk.maxPages,
        maxHops: disk.maxHops,
        allowVideoApi: disk.allowVideoApi,
        allowVerifyApi: disk.allowVerifyApi,
        render: disk.render,
        status: disk.status,
        runDir: disk.runDir,
        cliCommand: disk.cliCommand,
        currentStage: disk.currentStage,
        stages: disk.stages,
        summaryMetrics: disk.summaryMetrics,
        startedAt: disk.startedAt,
        completedAt: disk.completedAt,
        createdAt: disk.createdAt,
        updatedAt: disk.updatedAt,
        origin: 'disk_sync',
      });
      inserted += 1;
    } else if (existing.status !== 'running' && existing.status !== 'queued') {
      await BriefingRun.updateOne(
        { runId: disk.runId },
        {
          $set: {
            summaryMetrics: disk.summaryMetrics,
            stages: existing.origin === 'workbench' && existing.stages ? existing.stages : disk.stages,
            status: existing.origin === 'workbench' ? existing.status : disk.status,
            runDir: disk.runDir,
            completedAt: existing.completedAt || disk.completedAt,
          },
        }
      );
      updated += 1;
    } else if (!activeRunsMap.has(disk.runId)) {
      // Stale running/queued doc from a previous server process
      await BriefingRun.updateOne(
        { runId: disk.runId },
        {
          $set: {
            status: disk.status,
            currentStage: disk.status === 'completed' ? 'completed' : 'failed',
            stages: disk.stages,
            summaryMetrics: disk.summaryMetrics,
            completedAt: disk.completedAt || new Date(),
            errorLog:
              disk.status === 'failed'
                ? existing.errorLog || 'Run did not complete before server restart.'
                : null,
          },
        }
      );
      updated += 1;
    }
  }

  return {
    synced: inserted + updated,
    inserted,
    updated,
    diskCount: diskRuns.length,
    mode: 'mongodb',
  };
}

export async function listRuns({ q = '', status = 'all', sync = false } = {}, activeRunsMap = new Map()) {
  if (sync && isMongoConnected()) {
    await syncRunsWithMongo(activeRunsMap);
  }

  const merged = new Map();

  if (isMongoConnected()) {
    const docs = await BriefingRun.find({}, { logs: 0 }).sort({ createdAt: -1 }).lean();
    for (const doc of docs) {
      merged.set(doc.runId, stripToSummary(doc));
    }
    // Also merge any disk runs not yet synced
    const diskRuns = scanAllRunsFromDisk();
    for (const disk of diskRuns) {
      if (!merged.has(disk.runId)) {
        merged.set(disk.runId, stripToSummary(disk));
      }
    }
  } else {
    const diskRuns = scanAllRunsFromDisk();
    for (const disk of diskRuns) {
      merged.set(disk.runId, stripToSummary(disk));
    }
  }

  // Overlay active in-memory runs so running/queued updates reflect immediately
  for (const [runId, active] of activeRunsMap.entries()) {
    merged.set(runId, stripToSummary(active.snapshot()));
  }

  let items = Array.from(merged.values());
  items.sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime());

  const counts = {
    total: items.length,
    completed: items.filter((r) => r.status === 'completed').length,
    running: items.filter((r) => r.status === 'running').length,
    queued: items.filter((r) => r.status === 'queued').length,
    failed: items.filter((r) => r.status === 'failed').length,
  };

  const query = q.trim().toLowerCase();
  if (query) {
    items = items.filter(
      (r) =>
        r.runId.toLowerCase().includes(query) ||
        (r.topic || '').toLowerCase().includes(query) ||
        (r.summaryMetrics?.deviceTier || '').toLowerCase().includes(query)
    );
  }

  if (status && status !== 'all') {
    items = items.filter((r) => r.status === status);
  }

  return { runs: items, counts };
}

export async function getRunDetail(runId, activeRunsMap = new Map()) {
  const active = activeRunsMap.get(runId);
  const disk = readRunFromDisk(runId, { includeFullArtifacts: true });

  let dbDoc = null;
  if (isMongoConnected()) {
    dbDoc = await BriefingRun.findOne({ runId }).lean();
  }

  if (!active && !disk && !dbDoc) return null;

  const base = active ? active.snapshot() : dbDoc || disk;
  const artifacts = disk?.artifacts || {
    usedVisualManifest: null,
    knowledgeGraph: null,
    researchDossier: null,
    videoDealing: null,
    runTelemetry: null,
    liveScriptInspection: null,
    brollFiles: [],
    brollVideoFiles: [],
    srtText: null,
    mp4Url: null,
    srtUrl: null,
  };

  const summaryMetrics =
    active && disk
      ? { ...disk.summaryMetrics, ...active.summaryMetrics }
      : disk?.summaryMetrics || base.summaryMetrics || {};

  return {
    ...stripToSummary(base),
    summaryMetrics,
    logs: active ? active.logs : dbDoc?.logs || [],
    errorLog: active ? active.errorLog : dbDoc?.errorLog || null,
    exitCode: active ? active.exitCode : dbDoc?.exitCode ?? null,
    artifacts,
  };
}
