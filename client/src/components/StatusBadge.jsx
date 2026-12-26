import React from 'react';

const STYLES = {
  completed: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  running: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  queued: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  failed: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  skipped: 'bg-zinc-700/30 text-zinc-400 border-zinc-600/30',
  pending: 'bg-zinc-800/70 text-zinc-400 border-zinc-700/60',
};

export function StatusBadge({ status = 'pending', compact = false }) {
  const key = String(status).toLowerCase();
  const cls = STYLES[key] || STYLES.pending;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-medium capitalize ${
        compact ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-0.5 text-xs'
      } ${cls}`}
    >
      {key === 'running' && (
        <span className="h-1.5 w-1.5 rounded-full bg-sky-400 animate-pulse" />
      )}
      {key === 'completed' && <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />}
      {key === 'failed' && <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />}
      {key === 'queued' && <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />}
      <span>{key}</span>
    </span>
  );
}

export function formatDuration(sec) {
  if (sec === null || sec === undefined || Number.isNaN(Number(sec))) return '—';
  const n = Number(sec);
  if (n < 60) return `${n.toFixed(1)}s`;
  const m = Math.floor(n / 60);
  const rem = (n % 60).toFixed(0).padStart(2, '0');
  return `${m}m ${rem}s`;
}
