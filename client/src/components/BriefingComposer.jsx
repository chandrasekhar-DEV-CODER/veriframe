import React, { useState } from 'react';
import {
  Check,
  Copy,
  Play,
  Sliders,
  Sparkles,
  Square,
  Terminal,
  Video,
  ShieldCheck,
} from 'lucide-react';

const PRESET_TOPICS = [
  'India semiconductor manufacturing plants and PLI milestones 2026',
  'Deep-sea exploration and autonomous ocean floor mapping missions',
  'India quantum computing mission and research labs 2026',
];

export function BriefingComposer({
  capabilities,
  activeRun,
  launching,
  onLaunch,
  onCancel,
}) {
  const [topic, setTopic] = useState('India semiconductor manufacturing plants 2026');
  const [autoTopic, setAutoTopic] = useState(false);
  const [category, setCategory] = useState('india_tech');
  const [lang, setLang] = useState('en');
  const [maxPages, setMaxPages] = useState(4);
  const [maxHops, setMaxHops] = useState(0);
  const [allowVideoApi, setAllowVideoApi] = useState(false);
  const [allowVerifyApi, setAllowVerifyApi] = useState(false);
  const [renderMp4, setRenderMp4] = useState(true);
  const [copied, setCopied] = useState(false);

  const isRunning = activeRun?.status === 'running' || activeRun?.status === 'queued';

  const cliPreview = [
    `VERIFRAME_ALLOW_VIDEO_API=${allowVideoApi ? '1' : '0'}`,
    `VERIFRAME_ALLOW_VERIFY_API=${allowVerifyApi ? '1' : '0'}`,
    `PYTHONPATH=D:\\veriframe\\src`,
    `D:\\veriframe\\.venv\\Scripts\\python.exe -m veriframe.cli_live`,
    autoTopic
      ? `--auto-topic --category ${category}`
      : `--topic "${(topic || '<topic>').replace(/"/g, '\\"')}"`,
    `--lang ${lang}`,
    `--max-pages ${maxPages}`,
    `--max-hops ${maxHops}`,
    renderMp4 ? '--render' : null,
  ]
    .filter(Boolean)
    .join(' ');

  const deviceTier = capabilities?.deviceProfile?.tier || 'tier1_compact';
  const vramGb = capabilities?.videoPlanApiOff?.device?.vram_gb ?? capabilities?.deviceProfile?.vram_gb ?? 0;
  const ramGb = capabilities?.videoPlanApiOff?.device?.system_ram_gb ?? capabilities?.deviceProfile?.total_ram_gb ?? 5.88;

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!autoTopic && !topic.trim()) return;
    onLaunch({
      topic: topic.trim(),
      autoTopic,
      category,
      lang,
      maxPages: Number(maxPages),
      maxHops: Number(maxHops),
      allowVideoApi,
      allowVerifyApi,
      render: renderMp4,
    });
  };

  const handleCopyCli = async () => {
    try {
      await navigator.clipboard.writeText(cliPreview);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-2xl border border-zinc-800/90 bg-zinc-900/60 p-4 shadow-lg shadow-black/20"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-500/15 text-sky-400">
            <Sliders className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-zinc-100">Briefing Composer</h2>
            <p className="text-[11px] text-zinc-400">
              Hardware: <span className="font-mono text-zinc-300">{deviceTier}</span> ({vramGb} GB VRAM · {ramGb} GB RAM)
            </p>
          </div>
        </div>

        <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950/70 px-2.5 py-1 text-xs text-zinc-300 hover:border-zinc-700">
          <input
            type="checkbox"
            checked={autoTopic}
            onChange={(e) => setAutoTopic(e.target.checked)}
            className="h-3.5 w-3.5 accent-sky-500"
          />
          <Sparkles className="h-3.5 w-3.5 text-amber-400" />
          <span>Auto-Topic RSS</span>
        </label>
      </div>

      <div className="mt-3">
        {autoTopic ? (
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-[11px] font-medium text-zinc-400">
                RSS Discovery Category
              </label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full rounded-xl border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs text-zinc-100 focus:border-sky-500 focus:outline-none"
              >
                <option value="india_tech">india_tech</option>
                <option value="india_policy">india_policy</option>
                <option value="global">global</option>
                <option value="all">all</option>
              </select>
            </div>
            <div className="flex items-end">
              <p className="rounded-xl border border-zinc-800/80 bg-zinc-950/50 px-3 py-2 text-[11px] text-zinc-400">
                Automatically selects top converged headline from live RSS feeds.
              </p>
            </div>
          </div>
        ) : (
          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label className="text-[11px] font-medium text-zinc-400">
                Investigative Briefing Topic
              </label>
              <div className="flex flex-wrap gap-1">
                {PRESET_TOPICS.map((preset, idx) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => setTopic(preset)}
                    className="rounded-md border border-zinc-800 bg-zinc-950/80 px-1.5 py-0.5 text-[10px] text-zinc-400 hover:border-zinc-700 hover:text-zinc-200"
                  >
                    Preset {idx + 1}
                  </button>
                ))}
              </div>
            </div>
            <textarea
              rows={2}
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="Enter an investigative topic (e.g., India semiconductor fab expansion 2026)..."
              className="w-full resize-none rounded-xl border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-sky-500/70 focus:outline-none focus:ring-1 focus:ring-sky-500/40"
            />
          </div>
        )}
      </div>

      <div className="mt-3 grid grid-cols-3 gap-2.5">
        <div>
          <label className="mb-1 block text-[11px] font-medium text-zinc-400">Max Pages</label>
          <input
            type="number"
            min={1}
            max={40}
            value={maxPages}
            onChange={(e) => setMaxPages(Number(e.target.value))}
            className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 font-mono text-xs text-zinc-100 focus:border-sky-500 focus:outline-none"
          />
        </div>
        <div>
          <label className="mb-1 block text-[11px] font-medium text-zinc-400">Max Hops</label>
          <input
            type="number"
            min={0}
            max={5}
            value={maxHops}
            onChange={(e) => setMaxHops(Number(e.target.value))}
            className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 font-mono text-xs text-zinc-100 focus:border-sky-500 focus:outline-none"
          />
        </div>
        <div>
          <label className="mb-1 block text-[11px] font-medium text-zinc-400">Language</label>
          <select
            value={lang}
            onChange={(e) => setLang(e.target.value)}
            className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="en">English (en)</option>
            <option value="te">Telugu (te)</option>
            <option value="hi">Hindi (hi)</option>
            <option value="ta">Tamil (ta)</option>
            <option value="kn">Kannada (kn)</option>
            <option value="ml">Malayalam (ml)</option>
          </select>
        </div>
      </div>

      <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
        <button
          type="button"
          onClick={() => setAllowVerifyApi((v) => !v)}
          className={`flex items-center justify-between rounded-xl border px-3 py-2 text-left transition ${
            allowVerifyApi
              ? 'border-amber-500/50 bg-amber-500/10 text-amber-200'
              : 'border-zinc-800 bg-zinc-950/70 text-zinc-300 hover:border-zinc-700'
          }`}
        >
          <div>
            <div className="flex items-center gap-1.5 text-xs font-medium">
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>Allow Verify API</span>
            </div>
            <div className="mt-0.5 text-[10px] text-zinc-400">
              {allowVerifyApi ? 'Priority API chain ON' : 'Local heuristic filter'}
            </div>
          </div>
          <span
            className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
              allowVerifyApi ? 'bg-amber-500/20 text-amber-300' : 'bg-zinc-800 text-zinc-400'
            }`}
          >
            {allowVerifyApi ? '1' : '0'}
          </span>
        </button>

        <button
          type="button"
          onClick={() => setAllowVideoApi((v) => !v)}
          className={`flex items-center justify-between rounded-xl border px-3 py-2 text-left transition ${
            allowVideoApi
              ? 'border-violet-500/50 bg-violet-500/10 text-violet-200'
              : 'border-zinc-800 bg-zinc-950/70 text-zinc-300 hover:border-zinc-700'
          }`}
        >
          <div>
            <div className="flex items-center gap-1.5 text-xs font-medium">
              <Video className="h-3.5 w-3.5" />
              <span>Allow Video API</span>
            </div>
            <div className="mt-0.5 text-[10px] text-zinc-400">
              {allowVideoApi ? 'Veo / Gemini video chain' : 'device_local_fallback'}
            </div>
          </div>
          <span
            className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
              allowVideoApi ? 'bg-violet-500/20 text-violet-300' : 'bg-zinc-800 text-zinc-400'
            }`}
          >
            {allowVideoApi ? '1' : '0'}
          </span>
        </button>

        <button
          type="button"
          onClick={() => setRenderMp4((v) => !v)}
          className={`flex items-center justify-between rounded-xl border px-3 py-2 text-left transition ${
            renderMp4
              ? 'border-emerald-500/50 bg-emerald-500/10 text-emerald-200'
              : 'border-zinc-800 bg-zinc-950/70 text-zinc-300 hover:border-zinc-700'
          }`}
        >
          <div>
            <div className="flex items-center gap-1.5 text-xs font-medium">
              <Play className="h-3.5 w-3.5" />
              <span>Render MP4</span>
            </div>
            <div className="mt-0.5 text-[10px] text-zinc-400">
              {renderMp4 ? 'B-roll, manifest & MP4 (--render)' : 'Dry-run: script & graph only'}
            </div>
          </div>
          <span
            className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
              renderMp4 ? 'bg-emerald-500/20 text-emerald-300' : 'bg-zinc-800 text-zinc-400'
            }`}
          >
            {renderMp4 ? 'ON' : 'OFF'}
          </span>
        </button>
      </div>

      <div className="mt-3 rounded-xl border border-zinc-800/90 bg-zinc-950 px-3 py-2">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            <Terminal className="h-3 w-3" />
            CLI Preview
          </span>
          <button
            type="button"
            onClick={handleCopyCli}
            className="inline-flex items-center gap-1 text-[10px] text-zinc-400 hover:text-zinc-200"
          >
            {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
            <span>{copied ? 'Copied' : 'Copy'}</span>
          </button>
        </div>
        <pre className="mt-1 overflow-x-auto whitespace-pre-wrap break-all font-mono text-[11px] leading-relaxed text-sky-300/90">
          {cliPreview}
        </pre>
      </div>

      <div className="mt-3 flex items-center justify-between gap-2">
        <span className="text-[11px] text-zinc-500">
          Defaults: <code className="text-zinc-300">4 pages · 0 hops</code> · local-first routing
        </span>

        <div className="flex items-center gap-2">
          {isRunning && (
            <button
              type="button"
              onClick={() => onCancel(activeRun.runId)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/15 px-3 py-2 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/25"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
              <span>Stop Run</span>
            </button>
          )}
          <button
            type="submit"
            disabled={launching || (!autoTopic && !topic.trim())}
            className="inline-flex items-center gap-2 rounded-xl bg-sky-500 px-4 py-2 text-xs font-semibold text-zinc-950 shadow-sm shadow-sky-500/30 transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5 fill-current" />
            <span>{launching ? 'Starting...' : 'Run Briefing Pipeline'}</span>
          </button>
        </div>
      </div>
    </form>
  );
}
