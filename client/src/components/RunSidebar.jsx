import React from 'react';
import { Film, Image as ImageIcon, RefreshCw, Search, ShieldCheck, ShieldAlert } from 'lucide-react';
import { StatusBadge, formatDuration } from './StatusBadge';

const FILTERS = ['all', 'completed', 'running', 'failed'];

export function RunSidebar({
  runs,
  counts,
  selectedRunId,
  onSelectRun,
  searchQuery,
  onSearchChange,
  statusFilter,
  onStatusFilterChange,
  onRefresh,
  syncing,
  loading,
}) {
  return (
    <aside className="flex h-full min-h-0 flex-col border-r border-zinc-800/80 bg-zinc-950/90">
      <div className="border-b border-zinc-800/80 px-3.5 py-3">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Runs &amp; Sessions
            </h2>
            <p className="mt-0.5 text-[11px] text-zinc-500">
              {counts?.total ?? runs.length} total · {counts?.completed ?? 0} completed
            </p>
          </div>
          <button
            type="button"
            onClick={onRefresh}
            disabled={syncing}
            title="Re-sync MongoDB & runs/ folder"
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-xs font-medium text-zinc-300 transition hover:border-zinc-700 hover:bg-zinc-800 hover:text-white disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin text-sky-400' : ''}`} />
            <span>Sync</span>
          </button>
        </div>

        <div className="relative mt-2.5">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-zinc-500" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Filter runId, topic, tier..."
            className="w-full rounded-lg border border-zinc-800 bg-zinc-900/80 py-1.5 pl-8 pr-3 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-sky-500/60 focus:outline-none focus:ring-1 focus:ring-sky-500/40"
          />
        </div>

        <div className="mt-2.5 flex items-center gap-1">
          {FILTERS.map((f) => {
            const active = statusFilter === f;
            return (
              <button
                key={f}
                type="button"
                onClick={() => onStatusFilterChange(f)}
                className={`flex-1 rounded-md px-2 py-1 text-[11px] font-medium capitalize transition ${
                  active
                    ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                    : 'text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200 border border-transparent'
                }`}
              >
                {f}
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-2.5 space-y-2">
        {loading && runs.length === 0 ? (
          <div className="p-4 text-center text-xs text-zinc-500">Scanning runs/ &amp; MongoDB...</div>
        ) : runs.length === 0 ? (
          <div className="rounded-xl border border-dashed border-zinc-800 p-4 text-center text-xs text-zinc-500">
            No matching runs found.
          </div>
        ) : (
          runs.map((run) => {
            const selected = run.runId === selectedRunId;
            const m = run.summaryMetrics || {};
            const imgs = m.uniqueImagesUsed ?? 0;
            const clips = m.uniqueClipsUsed ?? 0;
            const runtime = formatDuration(m.totalDurationSec);
            const webmClean = m.zeroWebmClean !== false;

            return (
              <button
                key={run.runId}
                type="button"
                onClick={() => onSelectRun(run.runId)}
                className={`w-full rounded-xl border p-3 text-left transition ${
                  selected
                    ? 'border-sky-500/60 bg-sky-950/25 shadow-sm shadow-sky-950/30'
                    : 'border-zinc-800/80 bg-zinc-900/45 hover:border-zinc-700 hover:bg-zinc-900/80'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="truncate font-mono text-[11px] font-medium text-sky-300">
                    {run.runId}
                  </span>
                  <StatusBadge status={run.status} compact />
                </div>

                <p className="mt-1.5 line-clamp-2 text-xs font-medium leading-snug text-zinc-100">
                  {run.topic || 'Untitled briefing'}
                </p>

                <div className="mt-2.5 flex flex-wrap items-center justify-between gap-1.5 text-[11px] text-zinc-400">
                  <div className="flex items-center gap-2">
                    <span className="inline-flex items-center gap-1 rounded bg-zinc-800/80 px-1.5 py-0.5 text-zinc-300">
                      <ImageIcon className="h-3 w-3 text-sky-400" />
                      {imgs} {imgs === 1 ? 'image' : 'images'}
                    </span>
                    {clips > 0 && (
                      <span className="inline-flex items-center gap-1 rounded bg-zinc-800/80 px-1.5 py-0.5 text-zinc-300">
                        <Film className="h-3 w-3 text-violet-400" />
                        {clips} {clips === 1 ? 'clip' : 'clips'}
                      </span>
                    )}
                    {m.hasMp4 ? (
                      <span className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                        MP4
                      </span>
                    ) : run.status === 'completed' && !run.render ? (
                      <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] text-zinc-400">
                        Script Only
                      </span>
                    ) : null}
                  </div>
                  <div className="flex items-center gap-1.5">
                    {webmClean ? (
                      <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" title="0 .webm clean" />
                    ) : (
                      <ShieldAlert
                        className="h-3.5 w-3.5 text-amber-400"
                        title={`${m.webmCount} .webm asset(s)`}
                      />
                    )}
                    <span className="font-mono text-[11px] text-zinc-400">{runtime}</span>
                  </div>
                </div>
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}
