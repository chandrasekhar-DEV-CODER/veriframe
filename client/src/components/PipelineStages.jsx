import React from 'react';
import {
  CheckCircle2,
  Circle,
  Loader2,
  MinusCircle,
  XCircle,
} from 'lucide-react';
import { formatDuration } from './StatusBadge';

const STAGE_ORDER = [
  'topic_crawl',
  'hybrid_rag',
  'script_voiceover',
  'verify_hygiene',
  'video_manifest',
  'render',
];

const STAGE_TITLES = {
  topic_crawl: 'Topic & Crawl',
  hybrid_rag: 'Hybrid RAG & Knowledge Graph',
  script_voiceover: 'Script & Voiceover',
  verify_hygiene: 'Priority Verification & Media Hygiene',
  video_manifest: 'Video Router & Visual Manifest',
  render: 'Render',
};

function StageIcon({ status }) {
  if (status === 'completed') return <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />;
  if (status === 'running') return <Loader2 className="h-4 w-4 text-sky-400 animate-spin shrink-0" />;
  if (status === 'failed') return <XCircle className="h-4 w-4 text-rose-400 shrink-0" />;
  if (status === 'skipped') return <MinusCircle className="h-4 w-4 text-zinc-500 shrink-0" />;
  return <Circle className="h-4 w-4 text-zinc-600 shrink-0" />;
}

export function PipelineStages({ stages = {}, runStatus }) {
  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
      {STAGE_ORDER.map((id, index) => {
        const s = stages[id] || { id, label: STAGE_TITLES[id], status: 'pending', detail: '' };
        const status = s.status || 'pending';
        const borderCls =
          status === 'running'
            ? 'border-sky-500/50 bg-sky-950/20'
            : status === 'completed'
              ? 'border-emerald-500/30 bg-emerald-950/10'
              : status === 'failed'
                ? 'border-rose-500/40 bg-rose-950/15'
                : 'border-zinc-800/80 bg-zinc-900/45';

        return (
          <div key={id} className={`rounded-xl border p-2.5 transition ${borderCls}`}>
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-1.5 min-w-0">
                <StageIcon status={status} />
                <span className="truncate text-xs font-medium text-zinc-100">
                  {index + 1}. {s.label || STAGE_TITLES[id]}
                </span>
              </div>
              {s.durationSec != null && (
                <span className="shrink-0 font-mono text-[10px] text-zinc-400">
                  {formatDuration(s.durationSec)}
                </span>
              )}
            </div>
            <p className="mt-1 truncate pl-5 text-[11px] text-zinc-400">
              {s.detail || (runStatus ? status : 'waiting')}
            </p>
          </div>
        );
      })}
    </div>
  );
}
