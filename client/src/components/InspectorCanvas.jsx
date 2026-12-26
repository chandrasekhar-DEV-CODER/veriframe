import React, { useState } from 'react';
import {
  Activity,
  FileJson,
  Film,
  Image as ImageIcon,
  Network,
  PlayCircle,
  Subtitles,
} from 'lucide-react';
import { StatusBadge } from './StatusBadge';
import { VisualManifestTab } from './VisualManifestTab';
import { KnowledgeGraphTab } from './KnowledgeGraphTab';
import { TelemetryTab } from './TelemetryTab';

const TABS = [
  { id: 'manifest', label: 'Visual Manifest', Icon: ImageIcon },
  { id: 'graph', label: 'Knowledge Graph', Icon: Network },
  { id: 'telemetry', label: 'Router & Telemetry', Icon: Activity },
];

export function InspectorCanvas({ run, capabilities, loading, onRerunWithRender }) {
  const [activeTab, setActiveTab] = useState('manifest');
  const [showPlayer, setShowPlayer] = useState(false);

  if (!run) {
    return (
      <section className="flex h-full items-center justify-center border-l border-zinc-800/80 bg-zinc-950/70 p-6">
        <div className="max-w-sm text-center">
          <FileJson className="mx-auto h-10 w-10 text-zinc-600" />
          <h3 className="mt-3 text-sm font-semibold text-zinc-200">Artifact &amp; Inspector Canvas</h3>
          <p className="mt-1 text-xs text-zinc-500">
            Select a historical run like <code className="text-sky-300">live_20261225_183107</code> or launch a new briefing to inspect its visual manifest, knowledge graph, and router telemetry.
          </p>
        </div>
      </section>
    );
  }

  const mp4Url = run.artifacts?.mp4Url;
  const srtText = run.artifacts?.srtText;
  const m = run.summaryMetrics || {};

  return (
    <section className="flex h-full min-h-0 flex-col border-l border-zinc-800/80 bg-zinc-950/75">
      <div className="border-b border-zinc-800/80 px-4 py-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs font-semibold text-sky-300">{run.runId}</span>
              <StatusBadge status={run.status} compact />
              {loading && (
                <span className="text-[11px] text-zinc-500 animate-pulse">Refreshing...</span>
              )}
            </div>
            <h2 className="mt-1 truncate text-sm font-semibold text-zinc-100" title={run.topic}>
              {run.topic}
            </h2>
          </div>

          {mp4Url && (
            <button
              type="button"
              onClick={() => setShowPlayer((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                showPlayer
                  ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200'
                  : 'border-zinc-800 bg-zinc-900 text-zinc-200 hover:border-zinc-700'
              }`}
            >
              <PlayCircle className="h-3.5 w-3.5 text-emerald-400" />
              <span>{showPlayer ? 'Hide MP4 Preview' : 'Preview Rendered MP4'}</span>
            </button>
          )}
        </div>

        <div className="mt-3 flex items-center gap-1.5">
          {TABS.map(({ id, label, Icon }) => {
            const active = activeTab === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => setActiveTab(id)}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                  active
                    ? 'border-sky-500/50 bg-sky-500/15 text-sky-200'
                    : 'border-zinc-800/80 bg-zinc-900/50 text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {showPlayer && mp4Url && (
          <div className="overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-900/60">
            <div className="flex items-center justify-between border-b border-zinc-800 px-3.5 py-2 text-xs">
              <div className="flex items-center gap-2 font-medium text-zinc-200">
                <Film className="h-3.5 w-3.5 text-emerald-400" />
                <span>veriframe_upgraded.mp4</span>
                {m.mp4SizeBytes > 0 && (
                  <span className="font-mono text-[11px] text-zinc-400">
                    ({(m.mp4SizeBytes / (1024 * 1024)).toFixed(1)} MB)
                  </span>
                )}
              </div>
              {run.artifacts?.srtUrl && (
                <a
                  href={run.artifacts.srtUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 font-mono text-[11px] text-sky-300 hover:underline"
                >
                  <Subtitles className="h-3.5 w-3.5" />
                  <span>veriframe_upgraded.srt</span>
                </a>
              )}
            </div>
            <video src={mp4Url} controls className="max-h-72 w-full bg-black" />
            {srtText && (
              <details className="border-t border-zinc-800 px-3.5 py-2 text-xs text-zinc-400">
                <summary className="cursor-pointer font-medium text-zinc-300">
                  Subtitles Transcript (SRT)
                </summary>
                <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[11px] text-zinc-300">
                  {srtText}
                </pre>
              </details>
            )}
          </div>
        )}

        {activeTab === 'manifest' && (
          <VisualManifestTab run={run} onRerunWithRender={onRerunWithRender} />
        )}
        {activeTab === 'graph' && <KnowledgeGraphTab run={run} />}
        {activeTab === 'telemetry' && <TelemetryTab run={run} capabilities={capabilities} />}
      </div>
    </section>
  );
}
