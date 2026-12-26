import fs from 'node:fs';
import path from 'node:path';
import express from 'express';
import { getMongoStatus } from '../db/mongo.js';
import { resolveRunOutputDir } from '../services/diskReader.js';
import { getRunDetail, listRuns, syncRunsWithMongo } from '../services/runStore.js';
import {
  activeRuns,
  attachSseClient,
  cancelBriefingRun,
  startBriefingRun,
} from '../services/pipelineRunner.js';

const router = express.Router();

const SAFE_RUN_ID = /^[A-Za-z0-9._-]+$/;
const ALLOWED_ASSET_FOLDERS = new Set(['broll', 'broll_video']);

router.get('/', async (req, res, next) => {
  try {
    const q = String(req.query.q || '');
    const status = String(req.query.status || 'all');
    const sync = req.query.sync === '1' || req.query.sync === 'true';
    const result = await listRuns({ q, status, sync }, activeRuns);
    res.json({
      ...result,
      mongo: getMongoStatus(),
    });
  } catch (err) {
    next(err);
  }
});

router.post('/sync', async (_req, res, next) => {
  try {
    const syncInfo = await syncRunsWithMongo(activeRuns);
    const result = await listRuns({}, activeRuns);
    res.json({
      syncInfo,
      ...result,
      mongo: getMongoStatus(),
    });
  } catch (err) {
    next(err);
  }
});

router.post('/', async (req, res, next) => {
  try {
    const run = await startBriefingRun(req.body || {});
    res.status(201).json({ run });
  } catch (err) {
    if (err.statusCode === 400) {
      return res.status(400).json({ error: err.message });
    }
    next(err);
  }
});

router.get('/:runId', async (req, res, next) => {
  try {
    const { runId } = req.params;
    if (!SAFE_RUN_ID.test(runId)) {
      return res.status(400).json({ error: 'Invalid runId' });
    }
    const run = await getRunDetail(runId, activeRuns);
    if (!run) {
      return res.status(404).json({ error: `Run '${runId}' not found` });
    }
    res.json({ run });
  } catch (err) {
    next(err);
  }
});

router.get('/:runId/stream', async (req, res, next) => {
  try {
    const { runId } = req.params;
    if (!SAFE_RUN_ID.test(runId)) {
      return res.status(400).json({ error: 'Invalid runId' });
    }

    res.setHeader('Content-Type', 'text/event-stream; charset=utf-8');
    res.setHeader('Cache-Control', 'no-cache, no-transform');
    res.setHeader('Connection', 'keep-alive');
    res.setHeader('X-Accel-Buffering', 'no');
    res.flushHeaders?.();

    const attached = attachSseClient(runId, res);
    if (attached) return;

    const existing = await getRunDetail(runId, activeRuns);
    if (!existing) {
      res.write(`event: error\ndata: ${JSON.stringify({ error: `Run '${runId}' not found` })}\n\n`);
      return res.end();
    }

    res.write(
      `event: snapshot\ndata: ${JSON.stringify({ run: existing, logs: existing.logs || [] })}\n\n`
    );
    res.write(
      `event: done\ndata: ${JSON.stringify({
        run: existing,
        errorLog: existing.errorLog || null,
        exitCode: existing.exitCode ?? 0,
        artifacts: existing.artifacts || null,
      })}\n\n`
    );
    res.end();
  } catch (err) {
    next(err);
  }
});

router.post('/:runId/cancel', (req, res) => {
  const { runId } = req.params;
  if (!SAFE_RUN_ID.test(runId)) {
    return res.status(400).json({ error: 'Invalid runId' });
  }
  const cancelled = cancelBriefingRun(runId);
  if (!cancelled) {
    return res.status(404).json({ error: `Run '${runId}' is not currently running` });
  }
  res.json({ ok: true, runId, status: 'cancelling' });
});

router.get('/:runId/assets/:folder/:filename', (req, res) => {
  const { runId, folder, filename } = req.params;
  if (!SAFE_RUN_ID.test(runId) || !ALLOWED_ASSET_FOLDERS.has(folder)) {
    return res.status(400).json({ error: 'Invalid asset path' });
  }
  const safeName = path.basename(filename);
  if (safeName !== filename) {
    return res.status(400).json({ error: 'Invalid filename' });
  }
  const dirs = resolveRunOutputDir(runId);
  if (!dirs) return res.status(404).json({ error: 'Run not found' });

  const filePath = path.join(dirs.outDir, folder, safeName);
  if (!fs.existsSync(filePath)) {
    return res.status(404).json({ error: 'Asset not found' });
  }
  res.sendFile(filePath);
});

router.get('/:runId/video', (req, res) => {
  const { runId } = req.params;
  if (!SAFE_RUN_ID.test(runId)) {
    return res.status(400).json({ error: 'Invalid runId' });
  }
  const dirs = resolveRunOutputDir(runId);
  if (!dirs) return res.status(404).json({ error: 'Run not found' });

  const mp4Path = path.join(dirs.outDir, 'veriframe_upgraded.mp4');
  if (!fs.existsSync(mp4Path)) {
    return res.status(404).json({ error: 'MP4 not rendered for this run' });
  }

  const stat = fs.statSync(mp4Path);
  const fileSize = stat.size;
  const range = req.headers.range;

  if (range) {
    const parts = range.replace(/bytes=/, '').split('-');
    const start = parseInt(parts[0], 10);
    const end = parts[1] ? parseInt(parts[1], 10) : fileSize - 1;
    if (Number.isNaN(start) || start >= fileSize || end >= fileSize) {
      return res.status(416).set('Content-Range', `bytes */${fileSize}`).end();
    }
    const chunkSize = end - start + 1;
    res.writeHead(206, {
      'Content-Range': `bytes ${start}-${end}/${fileSize}`,
      'Accept-Ranges': 'bytes',
      'Content-Length': chunkSize,
      'Content-Type': 'video/mp4',
    });
    fs.createReadStream(mp4Path, { start, end }).pipe(res);
  } else {
    res.writeHead(200, {
      'Content-Length': fileSize,
      'Content-Type': 'video/mp4',
      'Accept-Ranges': 'bytes',
    });
    fs.createReadStream(mp4Path).pipe(res);
  }
});

router.get('/:runId/subtitles', (req, res) => {
  const { runId } = req.params;
  if (!SAFE_RUN_ID.test(runId)) {
    return res.status(400).json({ error: 'Invalid runId' });
  }
  const dirs = resolveRunOutputDir(runId);
  if (!dirs) return res.status(404).json({ error: 'Run not found' });

  const srtPath = path.join(dirs.outDir, 'veriframe_upgraded.srt');
  if (!fs.existsSync(srtPath)) {
    return res.status(404).json({ error: 'Subtitles not found' });
  }
  res.type('text/plain; charset=utf-8').sendFile(srtPath);
});

export default router;
