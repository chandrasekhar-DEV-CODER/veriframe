import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import dotenv from 'dotenv';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const serverRoot = path.resolve(__dirname, '..', '..');

dotenv.config({ path: path.join(serverRoot, '.env') });

const DUMMY_MARKERS = [
  'dummy',
  'placeholder',
  'your_',
  'your-',
  'replace_me',
  'changeme',
  'example',
  'none',
  'null',
  'todo',
  'xxx',
];

export function isRealApiKey(value) {
  if (!value || typeof value !== 'string') return false;
  const cleaned = value.trim();
  if (cleaned.length < 12) return false;
  const low = cleaned.toLowerCase();
  return !DUMMY_MARKERS.some((marker) => low.includes(marker));
}

export function parseEnvFile(filePath) {
  const result = {};
  if (!fs.existsSync(filePath)) return result;
  const raw = fs.readFileSync(filePath, 'utf8');
  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#') || !trimmed.includes('=')) continue;
    const eqIdx = trimmed.indexOf('=');
    const key = trimmed.slice(0, eqIdx).trim();
    let val = trimmed.slice(eqIdx + 1).trim();
    if (
      (val.startsWith('"') && val.endsWith('"')) ||
      (val.startsWith("'") && val.endsWith("'"))
    ) {
      val = val.slice(1, -1);
    }
    if (key) result[key] = val;
  }
  return result;
}

const veriframeRoot = path.resolve(process.env.VERIFRAME_ROOT || path.resolve(serverRoot, '..'));

export const env = {
  port: Number(process.env.PORT || 5050),
  mongodbUri: process.env.MONGODB_URI || 'mongodb://127.0.0.1:27017/veriframe',
  veriframeRoot,
  veriframePython: path.resolve(
    process.env.VERIFRAME_PYTHON || path.join(veriframeRoot, '.venv', 'Scripts', 'python.exe')
  ),
  veriframePythonPath: path.resolve(
    process.env.VERIFRAME_PYTHONPATH || path.join(veriframeRoot, 'src')
  ),
  runsDir: path.resolve(process.env.RUNS_DIR || path.join(veriframeRoot, 'runs')),
  clientOrigin: process.env.CLIENT_ORIGIN || 'http://localhost:5173',
  rootEnvPath: path.join(veriframeRoot, '.env'),
};

export function readVeriframeProviderFlags() {
  const fileEnv = parseEnvFile(env.rootEnvPath);
  const getVal = (k) => process.env[k] || fileEnv[k] || '';
  const omniUrl = getVal('OMNIROUTE_BASE_URL').trim();
  return {
    hasGeminiKey: isRealApiKey(getVal('GEMINI_API_KEY')),
    hasOpenaiKey: isRealApiKey(getVal('OPENAI_API_KEY')),
    hasTavilyKey: isRealApiKey(getVal('TAVILY_API_KEY')),
    hasElevenlabsKey: isRealApiKey(getVal('ELEVENLABS_API_KEY')),
    hasPexelsKey: isRealApiKey(getVal('PEXELS_API_KEY')),
    omnirouteEnabled: Boolean(omniUrl),
    omnirouteBaseUrl: omniUrl || 'http://localhost:20128/v1',
    ollamaModel: getVal('OLLAMA_MODEL') || 'qwen2.5:3b-instruct',
    hasGoogleCloudProject: Boolean(getVal('GOOGLE_CLOUD_PROJECT').trim()),
  };
}
