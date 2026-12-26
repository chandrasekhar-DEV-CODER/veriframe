import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { readRunFromDisk, scanAllRunsFromDisk } from '../src/services/diskReader.js';
import { buildCliArgsAndPreview } from '../src/services/pipelineRunner.js';
import { createApp } from '../src/index.js';

test('diskReader loads live_20261225_183107 with 26 unique images and zero .webm', () => {
  const run = readRunFromDisk('live_20261225_183107', { includeFullArtifacts: true });
  assert.ok(run, 'live_20261225_183107 should exist on disk');
  assert.equal(run.status, 'completed');
  assert.equal(run.summaryMetrics.uniqueImagesUsed, 26);
  assert.equal(run.summaryMetrics.uniqueClipsUsed, 0);
  assert.equal(run.summaryMetrics.totalTrackedAssets, 26);
  assert.equal(run.summaryMetrics.webmCount, 0);
  assert.equal(run.summaryMetrics.zeroWebmClean, true);
  assert.equal(run.summaryMetrics.deviceTier, 'tier1_compact');
  assert.equal(run.summaryMetrics.totalDurationSec, 342.0);
  assert.ok(run.artifacts.knowledgeGraph.sources.length >= 4);
  assert.ok(run.artifacts.usedVisualManifest.used_images.length === 26);
});

test('scanAllRunsFromDisk sorts newest-first', () => {
  const runs = scanAllRunsFromDisk();
  assert.ok(runs.length >= 20);
  const idxLatest = runs.findIndex((r) => r.runId === 'live_20261225_183107');
  const idxOlder = runs.findIndex((r) => r.runId === 'live_20261225_181356');
  assert.ok(idxLatest !== -1 && idxOlder !== -1);
  assert.ok(idxLatest < idxOlder);
});

test('buildCliArgsAndPreview formats default zero-API flags cleanly', () => {
  const { args, cliCommand } = buildCliArgsAndPreview(
    {
      topic: 'India quantum mission 2026',
      maxPages: 4,
      maxHops: 0,
      allowVideoApi: false,
      allowVerifyApi: false,
      render: true,
    },
    'live_20261226_120000'
  );
  assert.ok(args.includes('--topic'));
  assert.ok(args.includes('--render'));
  assert.match(cliCommand, /VERIFRAME_ALLOW_VIDEO_API=0/);
  assert.match(cliCommand, /VERIFRAME_ALLOW_VERIFY_API=0/);
  assert.match(cliCommand, /--max-pages 4/);
  assert.match(cliCommand, /--max-hops 0/);
});

test('Express HTTP API responds for /api/health and /api/runs/live_20261225_183107', async () => {
  process.env.VERIFRAME_TEST = '1';
  const app = createApp();
  const server = http.createServer(app);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  try {
    const healthRes = await fetch(`http://127.0.0.1:${port}/api/health`);
    assert.equal(healthRes.status, 200);
    const health = await healthRes.json();
    assert.equal(health.ok, true);

    const runRes = await fetch(`http://127.0.0.1:${port}/api/runs/live_20261225_183107`);
    assert.equal(runRes.status, 200);
    const body = await runRes.json();
    assert.equal(body.run.runId, 'live_20261225_183107');
    assert.equal(body.run.summaryMetrics.uniqueImagesUsed, 26);

    const imgRes = await fetch(
      `http://127.0.0.1:${port}/api/runs/live_20261225_183107/assets/broll/broll_01.jpg`
    );
    assert.equal(imgRes.status, 200);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});
