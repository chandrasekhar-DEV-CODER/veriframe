import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { env } from '../config/env.js';
import { isMongoConnected } from '../db/mongo.js';
import { BriefingRun } from '../models/BriefingRun.js';
import { createInitialStages, readRunFromDisk } from './diskReader.js';

export const activeRuns = new Map();

function formatUtcStamp(date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0');
  return (
    date.getUTCFullYear() +
    pad(date.getUTCMonth() + 1) +
    pad(date.getUTCDate()) +
    '_' +
    pad(date.getUTCHours()) +
    pad(date.getUTCMinutes()) +
    pad(date.getUTCSeconds())
  );
}

function generateRunId() {
  const base = `live_${formatUtcStamp()}`;
  let candidate = base;
  let idx = 1;
  while (activeRuns.has(candidate) || fs.existsSync(path.join(env.runsDir, candidate))) {
    candidate = `${base}_${String(idx).padStart(2, '0')}`;
    idx += 1;
  }
  return candidate;
}

function quoteShellArg(val) {
  const s = String(val ?? '');
  if (!/[\s"&|<>^]/.test(s)) return s;
  return `"${s.replace(/"/g, '\\"')}"`;
}

export function buildCliArgsAndPreview(config, runId) {
  const args = ['-u', '-m', 'veriframe.cli_live'];
  if (config.autoTopic || !config.topic?.trim()) {
    args.push('--auto-topic', '--category', config.category || 'india_tech');
  } else {
    args.push('--topic', config.topic.trim());
  }
  args.push(
    '--run-dir',
    `runs/${runId}`,
    '--lang',
    config.lang || 'en',
    '--max-pages',
    String(config.maxPages ?? 4),
    '--max-hops',
    String(config.maxHops ?? 0)
  );
  if (config.render) {
    args.push('--render');
  }

  const envPrefix = [
    `VERIFRAME_ALLOW_VIDEO_API=${config.allowVideoApi ? '1' : '0'}`,
    `VERIFRAME_ALLOW_VERIFY_API=${config.allowVerifyApi ? '1' : '0'}`,
    `PYTHONPATH=${env.veriframePythonPath}`,
  ].join(' ');

  const cliCommand = `${envPrefix} ${quoteShellArg(env.veriframePython)} ${args
    .slice(1)
    .map(quoteShellArg)
    .join(' ')}`;

  return { args, cliCommand };
}

function extractBalancedJsonObjects(text) {
  const objs = [];
  let depth = 0;
  let start = -1;
  let inString = false;
  let escaped = false;

  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (inString) {
      if (escaped) {
        escaped = false;
      } else if (ch === '\\') {
        escaped = true;
      } else if (ch === '"') {
        inString = false;
      }
      continue;
    }
    if (ch === '"') {
      inString = true;
    } else if (ch === '{') {
      if (depth === 0) start = i;
      depth += 1;
    } else if (ch === '}') {
      if (depth > 0) {
        depth -= 1;
        if (depth === 0 && start !== -1) {
          const slice = text.slice(start, i + 1);
          try {
            objs.push(JSON.parse(slice));
          } catch {
            // Ignore malformed JSON fragment
          }
          start = -1;
        }
      }
    }
  }
  return objs;
}

function safeJsonStat(filePath) {
  try {
    if (!fs.existsSync(filePath)) return null;
    const raw = fs.readFileSync(filePath, 'utf8').trim();
    if (!raw) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function countDirFiles(dirPath) {
  try {
    if (!fs.existsSync(dirPath)) return [];
    return fs.readdirSync(dirPath).sort();
  } catch {
    return [];
  }
}

function sendSse(res, eventName, payload) {
  try {
    res.write(`event: ${eventName}\n`);
    res.write(`data: ${JSON.stringify(payload)}\n\n`);
  } catch {
    // Client socket already closed
  }
}

export function attachSseClient(runId, res) {
  const state = activeRuns.get(runId);
  if (!state) return false;
  state.clients.add(res);

  // Replay current buffered state immediately so late subscribers catch up cleanly
  sendSse(res, 'snapshot', {
    run: state.snapshot(),
    logs: state.logs,
  });

  const keepAlive = setInterval(() => {
    try {
      res.write(': keepalive\n\n');
    } catch {
      clearInterval(keepAlive);
    }
  }, 15000);

  res.on('close', () => {
    clearInterval(keepAlive);
    state.clients.delete(res);
  });
  return true;
}

export async function startBriefingRun(rawInput) {
  const config = {
    topic: String(rawInput.topic || '').trim(),
    autoTopic: Boolean(rawInput.autoTopic),
    category: ['india_tech', 'india_policy', 'global', 'all'].includes(rawInput.category)
      ? rawInput.category
      : 'india_tech',
    lang: ['en', 'te', 'hi', 'ta', 'kn', 'ml'].includes(rawInput.lang)
      ? rawInput.lang
      : 'en',
    maxPages: Math.max(1, Math.min(40, Number(rawInput.maxPages ?? 4))),
    maxHops: Math.max(0, Math.min(5, Number(rawInput.maxHops ?? 0))),
    allowVideoApi: Boolean(rawInput.allowVideoApi),
    allowVerifyApi: Boolean(rawInput.allowVerifyApi),
    render: Boolean(rawInput.render),
  };

  if (!config.autoTopic && !config.topic) {
    const err = new Error('A briefing topic is required unless Auto-Topic is enabled.');
    err.statusCode = 400;
    throw err;
  }

  const runId = generateRunId();
  const displayTopic = config.autoTopic ? `[Auto-Topic: ${config.category}]` : config.topic;
  const { args, cliCommand } = buildCliArgsAndPreview(config, runId);
  const stages = createInitialStages(config.render);
  stages.topic_crawl.status = 'running';
  stages.topic_crawl.detail = 'Initializing Python pipeline...';

  const now = new Date();
  const state = {
    runId,
    topic: displayTopic,
    autoTopic: config.autoTopic,
    category: config.category,
    lang: config.lang,
    maxPages: config.maxPages,
    maxHops: config.maxHops,
    allowVideoApi: config.allowVideoApi,
    allowVerifyApi: config.allowVerifyApi,
    render: config.render,
    status: 'running',
    runDir: `runs/${runId}`,
    cliCommand,
    currentStage: 'topic_crawl',
    stages,
    summaryMetrics: {
      uniqueImagesUsed: 0,
      uniqueClipsUsed: 0,
      totalTrackedAssets: 0,
      webmCount: 0,
      zeroWebmClean: true,
      hasMp4: false,
      hasSrt: false,
    },
    logs: [],
    errorLog: null,
    exitCode: null,
    startedAt: now.toISOString(),
    completedAt: null,
    createdAt: now.toISOString(),
    updatedAt: now.toISOString(),
    origin: 'workbench',
    process: null,
    cancelled: false,
    clients: new Set(),
    snapshot() {
      return {
        runId: this.runId,
        topic: this.topic,
        autoTopic: this.autoTopic,
        category: this.category,
        lang: this.lang,
        maxPages: this.maxPages,
        maxHops: this.maxHops,
        allowVideoApi: this.allowVideoApi,
        allowVerifyApi: this.allowVerifyApi,
        render: this.render,
        status: this.status,
        runDir: this.runDir,
        cliCommand: this.cliCommand,
        currentStage: this.currentStage,
        stages: this.stages,
        summaryMetrics: this.summaryMetrics,
        startedAt: this.startedAt,
        completedAt: this.completedAt,
        createdAt: this.createdAt,
        updatedAt: this.updatedAt,
        origin: this.origin,
      };
    },
  };

  activeRuns.set(runId, state);

  const broadcast = (eventName, payload) => {
    for (const client of state.clients) {
      sendSse(client, eventName, payload);
    }
  };

  const pushLog = (level, stage, message) => {
    const entry = {
      ts: new Date().toISOString(),
      level,
      stage,
      message,
    };
    state.logs.push(entry);
    if (state.logs.length > 600) state.logs.shift();
    state.updatedAt = entry.ts;
    broadcast('log', entry);
  };

  const stageTimers = {
    topic_crawl: Date.now(),
  };

  const updateStage = (stageId, patch) => {
    const prev = state.stages[stageId] || {};
    const next = { ...prev, ...patch };
    if (patch.status === 'running' && prev.status !== 'running') {
      stageTimers[stageId] = Date.now();
      state.currentStage = stageId;
    }
    if (
      ['completed', 'failed'].includes(patch.status) &&
      next.durationSec == null &&
      stageTimers[stageId]
    ) {
      next.durationSec = Number(((Date.now() - stageTimers[stageId]) / 1000).toFixed(1));
    }
    state.stages[stageId] = next;
    state.updatedAt = new Date().toISOString();
    broadcast('stage', {
      currentStage: state.currentStage,
      stages: state.stages,
      topic: state.topic,
      summaryMetrics: state.summaryMetrics,
    });
  };

  if (isMongoConnected()) {
    await BriefingRun.create({
      ...state.snapshot(),
      logs: state.logs,
    });
  }

  pushLog('INFO', 'topic_crawl', `Launching veriframe.cli_live (${runId})`);
  pushLog('INFO', 'topic_crawl', `CLI: ${cliCommand}`);
  pushLog(
    'INFO',
    'topic_crawl',
    `Router gates: VERIFRAME_ALLOW_VIDEO_API=${config.allowVideoApi ? '1' : '0'}, VERIFRAME_ALLOW_VERIFY_API=${config.allowVerifyApi ? '1' : '0'}, --render=${config.render}`
  );

  const child = spawn(env.veriframePython, args, {
    cwd: env.veriframeRoot,
    env: {
      ...process.env,
      PYTHONPATH: env.veriframePythonPath,
      PYTHONUNBUFFERED: '1',
      PYTHONIOENCODING: 'utf-8',
      VERIFRAME_ALLOW_VIDEO_API: config.allowVideoApi ? '1' : '0',
      VERIFRAME_ALLOW_VERIFY_API: config.allowVerifyApi ? '1' : '0',
    },
    windowsHide: true,
  });

  state.process = child;
  let stdoutBuffer = '';
  let stderrBuffer = '';
  let parsedStdoutCount = 0;

  const outDir = path.join(env.runsDir, runId, 'output');
  const seenMilestones = {
    kg: false,
    dossier: false,
    videoDealing: false,
    brollCount: 0,
    videoCount: 0,
    beatsCount: 0,
    manifest: false,
    mp4: false,
    lastHeartbeatAt: Date.now(),
  };

  const watchInterval = setInterval(() => {
    if (Date.now() - seenMilestones.lastHeartbeatAt >= 15000) {
      seenMilestones.lastHeartbeatAt = Date.now();
      const elapsedSec = Math.round((Date.now() - now.getTime()) / 1000);
      const stageLabel = state.stages[state.currentStage]?.label || state.currentStage;
      pushLog('INFO', state.currentStage, `Working on ${stageLabel}... (${elapsedSec}s elapsed)`);
    }
    if (!fs.existsSync(outDir)) return;

    if (!seenMilestones.kg) {
      const kg = safeJsonStat(path.join(outDir, 'knowledge_graph.json'));
      if (kg) {
        seenMilestones.kg = true;
        const srcCount = Array.isArray(kg.sources) ? kg.sources.length : 0;
        const clmCount = Array.isArray(kg.claims) ? kg.claims.length : 0;
        state.summaryMetrics.sourcesIndexed = srcCount;
        state.summaryMetrics.claimsIndexed = clmCount;
        updateStage('topic_crawl', {
          status: 'completed',
          detail: `${srcCount} sources crawled`,
        });
        updateStage('hybrid_rag', {
          status: 'completed',
          detail: `${srcCount} sources · ${clmCount} claims`,
        });
        updateStage('script_voiceover', {
          status: 'running',
          detail: 'Synthesizing documentary beats...',
        });
        pushLog('STAGE', 'hybrid_rag', `Knowledge graph built: ${srcCount} sources, ${clmCount} claims, ${kg.edge_count ?? 0} edges.`);
        broadcast('artifact', { type: 'knowledge_graph', runId });
      }
    }

    if (!seenMilestones.dossier) {
      const dossier = safeJsonStat(path.join(outDir, 'research_dossier.json'));
      if (dossier) {
        seenMilestones.dossier = true;
        if (dossier.topic) state.topic = dossier.topic;
        state.summaryMetrics.articlesCrawled = dossier.sources_analyzed ?? state.summaryMetrics.sourcesIndexed ?? 0;
        state.summaryMetrics.deviceTier = dossier.device_tier || null;
        state.summaryMetrics.selectedLlm = dossier.selected_llm || null;
        pushLog('INFO', 'hybrid_rag', `Research dossier saved (${dossier.sources_analyzed ?? 0} articles analyzed).`);
        broadcast('artifact', { type: 'research_dossier', runId });
      }
    }

    if (!seenMilestones.videoDealing) {
      const vd = safeJsonStat(path.join(outDir, 'video_dealing.json'));
      if (vd) {
        seenMilestones.videoDealing = true;
        const beats = vd.beats || vd.script_beats || [];
        state.summaryMetrics.beatsGenerated = beats.length;
        state.summaryMetrics.engineUsed = vd.engine_used || null;
        updateStage('script_voiceover', {
          status: 'completed',
          detail: `${beats.length} beats · ${vd.engine_used?.llm_model || 'local'}`,
        });
        pushLog(
          'STAGE',
          'script_voiceover',
          `Script generated: ${beats.length} beats using ${vd.engine_used?.llm_backend || 'local'} (${vd.engine_used?.llm_model || 'default'}).`
        );
        if (config.render) {
          updateStage('verify_hygiene', {
            status: 'running',
            detail: config.allowVerifyApi ? 'Running priority verification chain...' : 'Local heuristic & .webm filter...',
          });
        } else {
          updateStage('verify_hygiene', { status: 'skipped', detail: 'Render disabled' });
          updateStage('video_manifest', { status: 'skipped', detail: 'Render disabled' });
          updateStage('render', { status: 'skipped', detail: '--render off' });
        }
        broadcast('artifact', { type: 'video_dealing', runId });
      }
    }

    if (config.render) {
      const brollFiles = countDirFiles(path.join(outDir, 'broll'));
      if (brollFiles.length > seenMilestones.brollCount) {
        seenMilestones.brollCount = brollFiles.length;
        state.summaryMetrics.brollDirectoryCount = brollFiles.length;
        updateStage('verify_hygiene', {
          status: 'running',
          detail: `Verified ${brollFiles.length} b-roll images`,
        });
        pushLog('INFO', 'verify_hygiene', `Verified b-roll pool updated: ${brollFiles.length} image asset(s) on disk.`);
      }

      const vidFiles = countDirFiles(path.join(outDir, 'broll_video'));
      if (vidFiles.length !== seenMilestones.videoCount) {
        seenMilestones.videoCount = vidFiles.length;
        const webmCount = vidFiles.filter((f) => f.toLowerCase().endsWith('.webm')).length;
        state.summaryMetrics.brollVideoDirectoryCount = vidFiles.length;
        state.summaryMetrics.webmCount = webmCount;
        state.summaryMetrics.zeroWebmClean = webmCount === 0;
        updateStage('video_manifest', {
          status: 'running',
          detail: `${vidFiles.length} clips · ${webmCount} .webm`,
        });
        pushLog(
          webmCount > 0 ? 'WARN' : 'INFO',
          'video_manifest',
          `broll_video/ updated: ${vidFiles.length} clip(s), ${webmCount} .webm.`
        );
      }

      const beatFiles = countDirFiles(path.join(outDir, 'upgraded_beats'));
      if (beatFiles.length > seenMilestones.beatsCount) {
        if (state.stages.verify_hygiene.status === 'running') {
          updateStage('verify_hygiene', { status: 'completed' });
        }
        if (state.stages.video_manifest.status !== 'completed') {
          updateStage('video_manifest', { status: 'running', detail: 'Assembling cuts & visual manifest...' });
        }
        updateStage('render', {
          status: 'running',
          detail: `${beatFiles.filter((f) => f.endsWith('.mp4')).length} rendered beat/cut segments`,
        });
        seenMilestones.beatsCount = beatFiles.length;
      }

      if (!seenMilestones.manifest) {
        const man = safeJsonStat(path.join(outDir, 'used_visual_manifest.json'));
        if (man) {
          seenMilestones.manifest = true;
          const imgs = man.unique_images_used ?? (man.used_images?.length || 0);
          const clips = man.unique_clips_used ?? (man.used_clips?.length || 0);
          const webmClips = (man.used_clips || []).filter((c) => String(c).toLowerCase().endsWith('.webm')).length;
          state.summaryMetrics.uniqueImagesUsed = imgs;
          state.summaryMetrics.uniqueClipsUsed = clips;
          state.summaryMetrics.totalTrackedAssets = imgs + clips;
          state.summaryMetrics.webmCount = Math.max(state.summaryMetrics.webmCount || 0, webmClips);
          state.summaryMetrics.zeroWebmClean = state.summaryMetrics.webmCount === 0;
          updateStage('video_manifest', {
            status: 'completed',
            detail: `${imgs} images · ${clips} clips · ${state.summaryMetrics.webmCount} .webm`,
          });
          pushLog('STAGE', 'video_manifest', `Visual manifest written: ${imgs} unique images, ${clips} unique clips, ${state.summaryMetrics.webmCount} .webm.`);
          broadcast('artifact', { type: 'used_visual_manifest', runId });
        }
      }

      if (!seenMilestones.mp4 && fs.existsSync(path.join(outDir, 'veriframe_upgraded.mp4'))) {
        seenMilestones.mp4 = true;
        pushLog('STAGE', 'render', 'Final MP4 file materialized on disk (veriframe_upgraded.mp4).');
      }
    }
  }, 700);

  let stdoutLineCarry = '';
  child.stdout.on('data', (chunk) => {
    const text = chunk.toString('utf8');
    stdoutBuffer += text;
    const combined = stdoutLineCarry + text;
    const lines = combined.split(/\r?\n/);
    stdoutLineCarry = lines.pop() ?? '';
    for (const line of lines) {
      if (line.trim()) {
        pushLog('INFO', state.currentStage, line);
      }
    }

    const parsedObjs = extractBalancedJsonObjects(stdoutBuffer);
    while (parsedStdoutCount < parsedObjs.length) {
      const obj = parsedObjs[parsedStdoutCount];
      parsedStdoutCount += 1;
      if (obj.auto_topic_selected) {
        state.topic = obj.auto_topic_selected;
        pushLog('STAGE', 'topic_crawl', `Auto-topic discovered: "${obj.auto_topic_selected}" (${obj.discovery_sec}s)`);
        updateStage('topic_crawl', { detail: `Topic: ${obj.auto_topic_selected}` });
      }
      if (obj.device_tier && !obj.run_dir) {
        state.summaryMetrics.deviceTier = obj.device_tier;
        state.summaryMetrics.selectedLlm = obj.llm || obj.selected_llm || null;
        pushLog(
          'INFO',
          state.currentStage,
          `Device profile: tier=${obj.device_tier}, llm=${obj.llm || obj.selected_llm}`
        );
      }
    }
  });

  let stderrLineCarry = '';
  child.stderr.on('data', (chunk) => {
    const text = chunk.toString('utf8');
    stderrBuffer += text;
    const combined = stderrLineCarry + text;
    const lines = combined.split(/\r?\n/);
    stderrLineCarry = lines.pop() ?? '';
    for (const line of lines) {
      if (line.trim()) {
        pushLog('WARN', state.currentStage, line);
      }
    }
  });

  const finalizeRun = async (exitCode, spawnError = null) => {
    clearInterval(watchInterval);
    if (stdoutLineCarry.trim()) pushLog('INFO', state.currentStage, stdoutLineCarry.trim());
    if (stderrLineCarry.trim()) pushLog('WARN', state.currentStage, stderrLineCarry.trim());

    state.exitCode = exitCode;
    state.completedAt = new Date().toISOString();
    state.process = null;

    const parsedObjs = extractBalancedJsonObjects(stdoutBuffer);
    const finalJson = [...parsedObjs].reverse().find((o) => o && typeof o === 'object' && 'run_dir' in o) || null;
    const disk = readRunFromDisk(runId, { includeFullArtifacts: true });

    if (spawnError) {
      state.status = 'failed';
      state.errorLog = spawnError.message || String(spawnError);
      pushLog('ERROR', state.currentStage, `Process error: ${state.errorLog}`);
    } else if (state.cancelled) {
      state.status = 'failed';
      state.errorLog = 'Run cancelled by user.';
      pushLog('ERROR', state.currentStage, 'Run cancelled by user.');
    } else if (exitCode === 0) {
      state.status = 'completed';
      state.currentStage = 'completed';
      if (disk?.stages) state.stages = disk.stages;
      if (disk?.summaryMetrics) {
        state.summaryMetrics = {
          ...state.summaryMetrics,
          ...disk.summaryMetrics,
        };
      } else if (finalJson) {
        state.summaryMetrics.articlesCrawled = finalJson.articles_crawled ?? 0;
        state.summaryMetrics.beatsGenerated = finalJson.beats_generated ?? 0;
        state.summaryMetrics.engineUsed = finalJson.engine_used ?? null;
        state.summaryMetrics.stageTimingsSec = finalJson.stage_timings_sec ?? null;
        state.summaryMetrics.totalDurationSec = finalJson.stage_timings_sec?.total_sec ?? null;
      }
      pushLog(
        'STAGE',
        'completed',
        `Run completed cleanly in ${state.summaryMetrics.totalDurationSec ?? '—'}s (images=${state.summaryMetrics.uniqueImagesUsed}, clips=${state.summaryMetrics.uniqueClipsUsed}, .webm=${state.summaryMetrics.webmCount}).`
      );
    } else {
      state.status = 'failed';
      const errTail = stderrBuffer.trim().split(/\r?\n/).slice(-12).join('\n');
      state.errorLog = errTail || `Python process exited with code ${exitCode}`;
      if (state.stages[state.currentStage]) {
        state.stages[state.currentStage].status = 'failed';
      }
      if (disk?.summaryMetrics) {
        state.summaryMetrics = { ...state.summaryMetrics, ...disk.summaryMetrics };
      }
      pushLog('ERROR', state.currentStage, `Run failed (exitCode=${exitCode}): ${state.errorLog}`);
    }

    if (isMongoConnected()) {
      try {
        await BriefingRun.updateOne(
          { runId },
          {
            $set: {
              topic: state.topic,
              status: state.status,
              currentStage: state.currentStage,
              stages: state.stages,
              summaryMetrics: state.summaryMetrics,
              logs: state.logs,
              errorLog: state.errorLog,
              exitCode: state.exitCode,
              completedAt: state.completedAt,
            },
          }
        );
      } catch (dbErr) {
        console.warn('[mongo] Failed to persist completed run:', dbErr?.message || dbErr);
      }
    }

    broadcast('done', {
      run: state.snapshot(),
      errorLog: state.errorLog,
      exitCode: state.exitCode,
      artifacts: disk?.artifacts || null,
    });

    for (const client of state.clients) {
      try {
        client.end();
      } catch {
        // Ignore close errors
      }
    }
    state.clients.clear();
    activeRuns.delete(runId);
  };

  child.on('error', (err) => {
    finalizeRun(-1, err);
  });

  child.on('close', (code) => {
    finalizeRun(code ?? -1);
  });

  return state.snapshot();
}

export function cancelBriefingRun(runId) {
  const state = activeRuns.get(runId);
  if (!state || !state.process) return false;
  state.cancelled = true;
  const pid = state.process.pid;
  if (process.platform === 'win32' && pid) {
    spawn('taskkill', ['/pid', String(pid), '/T', '/F'], { windowsHide: true });
  } else {
    state.process.kill('SIGTERM');
  }
  return true;
}
