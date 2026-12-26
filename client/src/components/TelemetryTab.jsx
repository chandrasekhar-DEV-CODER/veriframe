import React, { useEffect, useState } from 'react';
import { Check, Copy, Cpu, Clock, Route } from 'lucide-react';
import { formatDuration } from './StatusBadge';

export function TelemetryTab({ run, capabilities }) {
  const artifacts = run?.artifacts || {};
  const availablePayloads = [
    ['run_telemetry.json', artifacts.runTelemetry],
    ['used_visual_manifest.json', artifacts.usedVisualManifest],
    ['video_dealing.json', artifacts.videoDealing],
    ['research_dossier.json', artifacts.researchDossier],
    ['knowledge_graph.json', artifacts.knowledgeGraph],
  ].filter(([, data]) => data != null);

  const [selectedDoc, setSelectedDoc] = useState(availablePayloads[0]?.[0] || 'run_telemetry.json');
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setSelectedDoc(availablePayloads[0]?.[0] || 'run_telemetry.json');
  }, [run?.runId]);

  const m = run?.summaryMetrics || {};
  const engine = m.engineUsed || {};
  const timings = m.stageTimingsSec || {};
  const videoPlan = m.videoRouterPlan || {};
  const verifyStatus = m.verifyRouterStatus || {};

  const activeJsonPair =
    availablePayloads.find(([name]) => name === selectedDoc) || availablePayloads[0];
  const jsonString = activeJsonPair
    ? JSON.stringify(activeJsonPair[1], null, 2)
    : JSON.stringify(run, null, 2);

  const timingEntries = [
    ['crawl_sec', 'Topic & Crawl', timings.crawl_sec],
    ['hybrid_index_sec', 'Hybrid RAG Index', timings.hybrid_index_sec],
    ['script_sec', 'Script & Voiceover', timings.script_sec],
    ['broll_sec', 'B-Roll & Verify', timings.broll_sec],
    ['render_sec', 'FFmpeg Render', timings.render_sec],
    ['total_sec', 'Total Runtime', timings.total_sec],
  ];
  const maxStageSec = Math.max(
    1,
    ...timingEntries.filter(([k]) => k !== 'total_sec').map(([, , v]) => Number(v || 0))
  );

  const copyPayload = async () => {
    try {
      await navigator.clipboard.writeText(jsonString);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/55 p-3.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-zinc-200">
            <Route className="h-3.5 w-3.5 text-sky-400" />
            <span>Router Decision Chain</span>
          </div>
          <dl className="mt-2.5 space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">Video Router Stage</dt>
              <dd className="rounded bg-sky-500/15 px-2 py-0.5 font-mono text-[11px] text-sky-300">
                {videoPlan.stage || 'device_local_fallback'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">Video Backend</dt>
              <dd className="font-mono text-[11px] text-zinc-200">
                {videoPlan.backend || engine.video_backend || 'stock_ken_burns'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">Verify Router Stage</dt>
              <dd className="rounded bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] text-emerald-300">
                {verifyStatus.stage || 'local_heuristic_fallback'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">LLM Engine Used</dt>
              <dd className="font-mono text-[11px] text-zinc-200">
                {engine.llm_backend || 'local'} · {engine.llm_model || m.selectedLlm || '—'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">TTS Voice</dt>
              <dd className="font-mono text-[11px] text-zinc-200">
                {engine.tts_backend || 'edge-tts'} · {engine.tts_voice || 'en-IN-NeerjaNeural'}
              </dd>
            </div>
          </dl>
        </div>

        <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/55 p-3.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-zinc-200">
            <Cpu className="h-3.5 w-3.5 text-violet-400" />
            <span>Hardware &amp; Cost Profile</span>
          </div>
          <dl className="mt-2.5 space-y-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">Device Tier</dt>
              <dd className="font-mono text-[11px] text-violet-300">
                {m.deviceTier || capabilities?.deviceProfile?.tier || 'tier1_compact'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">CUDA VRAM / System RAM</dt>
              <dd className="font-mono text-[11px] text-zinc-200">
                {capabilities?.videoPlanApiOff?.device?.vram_gb ?? 0} GB VRAM ·{' '}
                {capabilities?.videoPlanApiOff?.device?.system_ram_gb ?? 5.88} GB RAM
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">Zero-Cost Mode</dt>
              <dd className="font-mono text-[11px] text-zinc-200">
                {engine.is_zero_cost === false ? 'false (API key active)' : 'true (local)'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">Cuts / Motion / Veo</dt>
              <dd className="font-mono text-[11px] text-zinc-200">
                {videoPlan.totalCuts ?? 0} cuts · {videoPlan.motionCutsUsed ?? 0} motion ·{' '}
                {videoPlan.veoClipsGenerated ?? 0} Veo
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-zinc-400">Fallbacks</dt>
              <dd className="font-mono text-[11px] text-zinc-400">
                {Array.isArray(engine.fallbacks) && engine.fallbacks.length > 0
                  ? engine.fallbacks.join(', ')
                  : 'none'}
              </dd>
            </div>
          </dl>
        </div>
      </div>

      <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/55 p-3.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-semibold text-zinc-200">
            <Clock className="h-3.5 w-3.5 text-amber-400" />
            <span>Stage Timings</span>
          </div>
          <span className="font-mono text-xs text-zinc-300">
            Total: {formatDuration(timings.total_sec ?? m.totalDurationSec)}
          </span>
        </div>

        <div className="mt-3 space-y-2">
          {timingEntries.map(([key, label, val]) => {
            const num = Number(val ?? 0);
            const pct =
              key === 'total_sec'
                ? num > 0
                  ? 100
                  : 0
                : Math.min(100, Math.round((num / maxStageSec) * 100));
            return (
              <div key={key} className="grid grid-cols-12 items-center gap-2 text-xs">
                <span className="col-span-4 truncate text-zinc-400">
                  {label} <span className="font-mono text-[10px] text-zinc-600">({key})</span>
                </span>
                <div className="col-span-6 h-2 overflow-hidden rounded-full bg-zinc-800">
                  <div
                    className={`h-full rounded-full ${
                      key === 'total_sec' ? 'bg-emerald-500' : 'bg-sky-500'
                    }`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <span className="col-span-2 text-right font-mono text-[11px] text-zinc-200">
                  {val != null ? `${Number(val).toFixed(2)}s` : '—'}
                </span>
              </div>
            );
          })}
        </div>
      </div>

      <div className="overflow-hidden rounded-xl border border-zinc-800/90 bg-zinc-950">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800 bg-zinc-900/70 px-3 py-2">
          <div className="flex flex-wrap gap-1">
            {availablePayloads.map(([name]) => (
              <button
                key={name}
                type="button"
                onClick={() => setSelectedDoc(name)}
                className={`rounded-md px-2 py-1 font-mono text-[11px] transition ${
                  activeJsonPair?.[0] === name
                    ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                    : 'text-zinc-400 hover:bg-zinc-800 hover:text-zinc-200 border border-transparent'
                }`}
              >
                {name}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={copyPayload}
            className="inline-flex items-center gap-1 rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-[11px] text-zinc-300 hover:border-zinc-700 hover:text-white"
          >
            {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
            <span>{copied ? 'Copied' : 'Copy JSON'}</span>
          </button>
        </div>
        <pre className="max-h-96 overflow-auto p-3 font-mono text-[11px] leading-relaxed text-zinc-300">
          {jsonString}
        </pre>
      </div>
    </div>
  );
}
