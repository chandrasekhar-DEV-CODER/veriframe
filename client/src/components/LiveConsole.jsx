import React, { useEffect, useRef, useState } from 'react';
import { Radio, Terminal } from 'lucide-react';

export function LiveConsole({ run, logs = [], sseConnected }) {
  const [autoScroll, setAutoScroll] = useState(true);
  const [filterLevel, setFilterLevel] = useState('ALL');
  const endRef = useRef(null);

  const syntheticAuditLogs = React.useMemo(() => {
    if (logs && logs.length > 0) return logs;
    if (!run) return [];
    const entries = [];
    if (run.cliCommand) {
      entries.push({ ts: run.createdAt, level: 'INFO', stage: 'cli', message: run.cliCommand });
    }
    const m = run.summaryMetrics || {};
    if (m.deviceTier) {
      entries.push({
        ts: run.createdAt,
        level: 'INFO',
        stage: 'probe',
        message: `Device tier=${m.deviceTier}, selected_llm=${m.selectedLlm || 'default'}`,
      });
    }
    if (m.sourcesIndexed || m.claimsIndexed) {
      entries.push({
        ts: run.createdAt,
        level: 'STAGE',
        stage: 'hybrid_rag',
        message: `Hybrid RAG indexed ${m.sourcesIndexed || 0} sources, ${m.claimsIndexed || 0} claims (top_rag_matches=${m.topRagMatches || 0}).`,
      });
    }
    if (m.beatsGenerated) {
      entries.push({
        ts: run.createdAt,
        level: 'STAGE',
        stage: 'script',
        message: `Generated ${m.beatsGenerated} beats via ${m.engineUsed?.llm_backend || 'local'} (${m.engineUsed?.llm_model || 'default'}).`,
      });
    }
    if (m.uniqueImagesUsed || m.uniqueClipsUsed) {
      entries.push({
        ts: run.completedAt || run.createdAt,
        level: m.zeroWebmClean ? 'STAGE' : 'WARN',
        stage: 'manifest',
        message: `Visual manifest: ${m.uniqueImagesUsed || 0} images, ${m.uniqueClipsUsed || 0} clips, ${m.webmCount || 0} .webm files.`,
      });
    }
    if (run.errorLog) {
      entries.push({
        ts: run.updatedAt || run.createdAt,
        level: 'ERROR',
        stage: run.currentStage || 'failed',
        message: run.errorLog,
      });
    }
    return entries;
  }, [logs, run]);

  const filtered = syntheticAuditLogs.filter((l) => {
    if (filterLevel === 'WARN_ERR') return l.level === 'WARN' || l.level === 'ERROR';
    if (filterLevel === 'STAGE') return l.level === 'STAGE';
    return true;
  });

  useEffect(() => {
    if (autoScroll && endRef.current) {
      endRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [filtered.length, autoScroll]);

  return (
    <div className="flex min-h-[210px] flex-1 flex-col overflow-hidden rounded-2xl border border-zinc-800/90 bg-zinc-950">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 bg-zinc-900/60 px-3.5 py-2">
        <div className="flex items-center gap-2">
          <Terminal className="h-3.5 w-3.5 text-zinc-400" />
          <span className="text-xs font-semibold text-zinc-200">
            Execution Stream {run ? `· ${run.runId}` : ''}
          </span>
          {sseConnected && (
            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
              <Radio className="h-3 w-3 animate-pulse" />
              SSE LIVE
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <div className="flex rounded-lg border border-zinc-800 bg-zinc-950 p-0.5 text-[10px]">
            {[
              ['ALL', 'All'],
              ['STAGE', 'Stages'],
              ['WARN_ERR', 'Warn/Err'],
            ].map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => setFilterLevel(k)}
                className={`rounded-md px-2 py-0.5 font-medium transition ${
                  filterLevel === k ? 'bg-zinc-800 text-zinc-100' : 'text-zinc-500 hover:text-zinc-300'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <label className="inline-flex cursor-pointer items-center gap-1 text-[11px] text-zinc-400">
            <input
              type="checkbox"
              checked={autoScroll}
              onChange={(e) => setAutoScroll(e.target.checked)}
              className="h-3 w-3 accent-sky-500"
            />
            <span>Auto-scroll</span>
          </label>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-3 font-mono text-[11px] leading-relaxed">
        {filtered.length === 0 ? (
          <div className="text-zinc-500">
            {run
              ? 'No log lines recorded for this filter.'
              : 'Select a run on the left or launch a new briefing above.'}
          </div>
        ) : (
          filtered.map((entry, idx) => {
            const color =
              entry.level === 'ERROR'
                ? 'text-rose-400'
                : entry.level === 'WARN'
                  ? 'text-amber-300'
                  : entry.level === 'STAGE'
                    ? 'text-emerald-300'
                    : 'text-zinc-300';
            const timeStr = entry.ts ? new Date(entry.ts).toLocaleTimeString() : '';
            return (
              <div key={`${idx}-${entry.ts}`} className="flex gap-2 py-0.5 hover:bg-zinc-900/50">
                <span className="shrink-0 text-zinc-600">{timeStr}</span>
                <span
                  className={`shrink-0 w-12 font-semibold ${
                    entry.level === 'ERROR'
                      ? 'text-rose-400'
                      : entry.level === 'WARN'
                        ? 'text-amber-400'
                        : entry.level === 'STAGE'
                          ? 'text-sky-400'
                          : 'text-zinc-500'
                  }`}
                >
                  [{entry.level}]
                </span>
                <span className={`break-words whitespace-pre-wrap ${color}`}>{entry.message}</span>
              </div>
            );
          })
        )}
        <div ref={endRef} />
      </div>
    </div>
  );
}
