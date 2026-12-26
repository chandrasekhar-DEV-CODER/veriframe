import fs from 'node:fs';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { env, readVeriframeProviderFlags } from '../config/env.js';

const execFileAsync = promisify(execFile);

let cachedProbe = null;
let probePromise = null;

async function pingLocalHttp(url, timeoutMs = 1500) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, { signal: controller.signal });
    return { reachable: res.ok, status: res.status };
  } catch {
    return { reachable: false, status: null };
  } finally {
    clearTimeout(timer);
  }
}

async function runPythonProbe() {
  const pythonExists = fs.existsSync(env.veriframePython);
  if (!pythonExists) {
    return {
      ok: false,
      error: `Python executable not found at ${env.veriframePython}`,
    };
  }

  const pyScript = [
    'import json',
    'from dataclasses import asdict',
    'from veriframe.config.device_llm import detect_device_profile',
    'from veriframe.config.providers import describe_active_capabilities',
    'from veriframe.media.open_video_router import plan_video_execution',
    'from veriframe.media.verification_router import get_verify_api_chain',
    'out = {',
    '  "deviceProfile": asdict(detect_device_profile()),',
    '  "capabilities": describe_active_capabilities(),',
    '  "videoPlanApiOff": plan_video_execution(require_i2v=True, allow_api=False),',
    '  "videoPlanApiOn": plan_video_execution(require_i2v=True, allow_api=True),',
    '  "verifyApiChain": [asdict(x) for x in get_verify_api_chain(require_vision=True)],',
    '}',
    'print(json.dumps(out))',
  ].join('\n');

  try {
    const { stdout } = await execFileAsync(env.veriframePython, ['-c', pyScript], {
      cwd: env.veriframeRoot,
      env: {
        ...process.env,
        PYTHONPATH: env.veriframePythonPath,
        PYTHONIOENCODING: 'utf-8',
      },
      timeout: 30000,
    });
    const lines = stdout.trim().split(/\r?\n/);
    const lastLine = lines[lines.length - 1] || '{}';
    return { ok: true, ...JSON.parse(lastLine) };
  } catch (err) {
    return {
      ok: false,
      error: err?.message || String(err),
    };
  }
}

export async function refreshSystemProbe() {
  if (probePromise) return probePromise;
  probePromise = (async () => {
    const providerFlags = readVeriframeProviderFlags();
    const [pyData, ollamaPing, omniroutePing] = await Promise.all([
      runPythonProbe(),
      pingLocalHttp('http://127.0.0.1:11434/api/tags'),
      pingLocalHttp(`${providerFlags.omnirouteBaseUrl.replace(/\/$/, '')}/models`),
    ]);

    cachedProbe = {
      probing: false,
      probedAt: new Date().toISOString(),
      pythonPath: env.veriframePython,
      pythonExists: fs.existsSync(env.veriframePython),
      veriframeRoot: env.veriframeRoot,
      runsDir: env.runsDir,
      providerFlags,
      services: {
        ollama: ollamaPing,
        omniroute: omniroutePing,
      },
      ...pyData,
    };
    probePromise = null;
    return cachedProbe;
  })();
  return probePromise;
}

export function warmSystemProbe() {
  refreshSystemProbe().catch((err) => {
    console.warn('[probe] Background hardware probe failed:', err?.message || err);
  });
}

export async function getSystemCapabilities({ refresh = false } = {}) {
  if (refresh || !cachedProbe) {
    if (!cachedProbe && !refresh) {
      // Trigger probe in background if not started, wait up to 250ms so instant startup still works
      const p = refreshSystemProbe();
      const quick = await Promise.race([
        p,
        new Promise((resolve) => setTimeout(() => resolve(null), 250)),
      ]);
      if (quick) return quick;
      const providerFlags = readVeriframeProviderFlags();
      return {
        probing: true,
        probedAt: null,
        pythonPath: env.veriframePython,
        pythonExists: fs.existsSync(env.veriframePython),
        veriframeRoot: env.veriframeRoot,
        runsDir: env.runsDir,
        providerFlags,
      };
    }
    return refreshSystemProbe();
  }
  return cachedProbe;
}
