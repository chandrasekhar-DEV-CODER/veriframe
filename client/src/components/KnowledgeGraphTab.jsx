import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileText,
  GitBranch,
  Network,
  Sparkles,
} from 'lucide-react';

function GraphTopologyPreview({ kg }) {
  const sources = (kg?.sources || []).slice(0, 6);
  const claims = (kg?.claims || []).slice(0, 6);
  const entities = useMemo(() => {
    const set = new Set();
    for (const c of claims) {
      for (const e of c.entities || []) set.add(e);
    }
    return Array.from(set).slice(0, 7);
  }, [claims]);

  if (!sources.length && !claims.length) return null;

  const srcPositions = sources.map((s, i) => ({
    id: s.source_id,
    label: s.title?.slice(0, 26) || s.source_id,
    x: 95,
    y: 38 + i * 44,
  }));
  const clmPositions = claims.map((c, i) => ({
    id: c.claim_id,
    label: `${c.claim_id}: ${c.statement?.slice(0, 24) || ''}`,
    x: 340,
    y: 38 + i * 44,
  }));
  const entPositions = entities.map((e, i) => ({
    id: `entity:${e.toLowerCase().replace(/\s+/g, '_')}`,
    label: e,
    x: 585,
    y: 36 + i * 38,
  }));

  const posMap = new Map();
  for (const p of [...srcPositions, ...clmPositions, ...entPositions]) {
    posMap.set(p.id, p);
  }

  const edges = (kg?.edges || []).filter((e) => posMap.has(e.from) && posMap.has(e.to));
  const height = Math.max(srcPositions.length, clmPositions.length, entPositions.length, 3) * 46 + 24;

  return (
    <div className="overflow-x-auto rounded-xl border border-zinc-800/90 bg-zinc-950/90 p-3">
      <div className="mb-2 flex items-center justify-between text-[11px] text-zinc-400">
        <span className="font-medium text-zinc-300">
          Graph Topology (Sources → Claims → Entities)
        </span>
        <div className="flex items-center gap-3 text-[10px]">
          <span className="text-sky-400">● Sources</span>
          <span className="text-emerald-400">● Claims</span>
          <span className="text-violet-400">● Entities</span>
        </div>
      </div>
      <svg viewBox={`0 0 680 ${height}`} className="w-full min-w-[540px]" style={{ maxHeight: 280 }}>
        {edges.map((e, i) => {
          const a = posMap.get(e.from);
          const b = posMap.get(e.to);
          const stroke =
            e.relation === 'REFUTES' || e.relation === 'CONTRADICTS'
              ? '#fb7185'
              : e.relation === 'SUPPORTS'
                ? '#38bdf8'
                : '#a78bfa';
          return (
            <line
              key={`${e.from}-${e.to}-${i}`}
              x1={a.x}
              y1={a.y}
              x2={b.x}
              y2={b.y}
              stroke={stroke}
              strokeOpacity={0.35}
              strokeWidth={1.5}
            />
          );
        })}

        {srcPositions.map((n) => (
          <g key={n.id}>
            <rect
              x={n.x - 84}
              y={n.y - 14}
              width={168}
              height={28}
              rx={7}
              fill="#0c192c"
              stroke="#0284c7"
              strokeOpacity={0.65}
            />
            <text x={n.x} y={n.y + 4} textAnchor="middle" fill="#bae6fd" fontSize="10" fontFamily="monospace">
              {n.label}
            </text>
          </g>
        ))}

        {clmPositions.map((n) => (
          <g key={n.id}>
            <rect
              x={n.x - 90}
              y={n.y - 14}
              width={180}
              height={28}
              rx={7}
              fill="#06281e"
              stroke="#10b981"
              strokeOpacity={0.65}
            />
            <text x={n.x} y={n.y + 4} textAnchor="middle" fill="#a7f3d0" fontSize="10" fontFamily="monospace">
              {n.label}
            </text>
          </g>
        ))}

        {entPositions.map((n) => (
          <g key={n.id}>
            <rect
              x={n.x - 74}
              y={n.y - 13}
              width={148}
              height={26}
              rx={13}
              fill="#1e1338"
              stroke="#8b5cf6"
              strokeOpacity={0.65}
            />
            <text x={n.x} y={n.y + 4} textAnchor="middle" fill="#ddd6fe" fontSize="10" fontFamily="monospace">
              {n.label}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

export function KnowledgeGraphTab({ run }) {
  const [section, setSection] = useState('overview');

  const kg = run?.artifacts?.knowledgeGraph;
  const dossier = run?.artifacts?.researchDossier;
  const vd = run?.artifacts?.videoDealing;
  const m = run?.summaryMetrics || {};

  const sources = kg?.sources || [];
  const claims = kg?.claims || [];
  const edges = kg?.edges || [];
  const beats = vd?.beats || vd?.script_beats || [];
  const claimVer = vd?.claim_verification;

  const entities = useMemo(() => {
    const map = new Map();
    for (const c of claims) {
      for (const ent of c.entities || []) {
        map.set(ent, (map.get(ent) || 0) + 1);
      }
    }
    return Array.from(map.entries()).sort((a, b) => b[1] - a[1]);
  }, [claims]);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
        <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/60 p-3">
          <div className="text-[11px] text-zinc-400">Sources Indexed</div>
          <div className="mt-1 font-mono text-2xl font-bold text-zinc-50">
            {m.sourcesIndexed ?? sources.length}
          </div>
          <div className="text-[10px] text-zinc-500">
            {dossier?.articles?.length ?? sources.length} crawled articles
          </div>
        </div>
        <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/60 p-3">
          <div className="text-[11px] text-zinc-400">Claims Indexed</div>
          <div className="mt-1 font-mono text-2xl font-bold text-emerald-300">
            {m.claimsIndexed ?? claims.length}
          </div>
          <div className="text-[10px] text-zinc-500">VerifiedClaimVectorStore</div>
        </div>
        <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/60 p-3">
          <div className="text-[11px] text-zinc-400">Top RAG Matches</div>
          <div className="mt-1 font-mono text-2xl font-bold text-sky-300">
            {m.topRagMatches ?? Math.min(8, claims.length)}
          </div>
          <div className="text-[10px] text-zinc-500">Hybrid vector retrieval</div>
        </div>
        <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/60 p-3">
          <div className="text-[11px] text-zinc-400">Graph Topology</div>
          <div className="mt-1 font-mono text-2xl font-bold text-violet-300">
            {kg?.node_count ?? 0}
            <span className="text-sm font-normal text-zinc-400"> / {kg?.edge_count ?? edges.length}</span>
          </div>
          <div className="text-[10px] text-zinc-500">Nodes / Edges</div>
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5 border-b border-zinc-800 pb-2.5">
        {[
          ['overview', 'Graph & Sources'],
          ['claims', `Claims (${claims.length})`],
          ['script', `Script Beats (${beats.length})`],
          ['dossier', 'Dossier & Risks'],
        ].map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setSection(id)}
            className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
              section === id
                ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                : 'border border-zinc-800 bg-zinc-900/60 text-zinc-400 hover:text-zinc-200'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {section === 'overview' && (
        <div className="space-y-4">
          <GraphTopologyPreview kg={kg} />

          {entities.length > 0 && (
            <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/45 p-3.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-zinc-200">
                <Network className="h-3.5 w-3.5 text-violet-400" />
                <span>Extracted Entities ({entities.length})</span>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {entities.map(([ent, cnt]) => (
                  <span
                    key={ent}
                    className="rounded-full border border-violet-500/30 bg-violet-500/10 px-2.5 py-0.5 font-mono text-[11px] text-violet-200"
                  >
                    {ent} <span className="text-violet-400">×{cnt}</span>
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-2">
            <h3 className="text-xs font-semibold text-zinc-200">
              Indexed Sources ({sources.length})
            </h3>
            {sources.length === 0 ? (
              <div className="rounded-xl border border-dashed border-zinc-800 p-4 text-xs text-zinc-500">
                No <code className="text-zinc-400">knowledge_graph.json</code> found for this run.
              </div>
            ) : (
              sources.map((src) => (
                <div
                  key={src.source_id}
                  className="rounded-xl border border-zinc-800/90 bg-zinc-900/50 p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[10px] text-sky-400">{src.source_id}</span>
                        <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] text-zinc-300">
                          cred {src.credibility_weight}
                        </span>
                        <span className="text-[10px] text-zinc-500">{src.domain}</span>
                      </div>
                      <h4 className="mt-1 text-xs font-medium text-zinc-100">{src.title}</h4>
                    </div>
                    {src.url && (
                      <a
                        href={src.url}
                        target="_blank"
                        rel="noreferrer"
                        className="shrink-0 rounded-lg border border-zinc-800 p-1.5 text-zinc-400 hover:border-zinc-700 hover:text-white"
                        title="Open source URL"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                  </div>
                  {src.excerpt && (
                    <p className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-zinc-400">
                      {src.excerpt}
                    </p>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {section === 'claims' && (
        <div className="space-y-3">
          {claims.map((clm) => (
            <div
              key={clm.claim_id}
              className="rounded-xl border border-zinc-800/90 bg-zinc-900/50 p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-[11px] font-semibold text-emerald-400">
                    {clm.claim_id}
                  </span>
                  <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                    {clm.verification_status}
                  </span>
                  <span className="rounded bg-zinc-800 px-1.5 py-0.5 font-mono text-[10px] text-zinc-300">
                    conf {clm.confidence_score}
                  </span>
                </div>
                <span className="font-mono text-[10px] text-zinc-500">
                  sources: {(clm.supporting_source_ids || []).join(', ')}
                </span>
              </div>
              <p className="mt-1.5 text-xs text-zinc-100">{clm.statement}</p>
            </div>
          ))}

          {claimVer && (
            <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/40 p-3.5 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-zinc-200">
                  Cross-Source Claim Verification ({claimVer.verification_mode})
                </span>
                <span className="font-mono text-[11px] text-zinc-400">
                  {claimVer.verified_claims?.length || 0} verified ·{' '}
                  {claimVer.disputed_or_unconfirmed?.length || 0} flagged
                </span>
              </div>
              {(claimVer.disputed_or_unconfirmed || []).map((item, idx) => (
                <div
                  key={idx}
                  className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-950/15 p-2.5 text-xs text-amber-200"
                >
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                  <div>
                    <div>{item.claim}</div>
                    <div className="mt-0.5 font-mono text-[10px] text-amber-400/90">
                      {item.reason || `corroboration_ratio=${item.corroboration_ratio}`}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {section === 'script' && (
        <div className="space-y-2.5">
          {vd?.beat_count_reason && (
            <div className="flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-900/60 px-3 py-1.5 font-mono text-[11px] text-zinc-400">
              <Sparkles className="h-3.5 w-3.5 text-sky-400" />
              <span>{vd.beat_count_reason}</span>
            </div>
          )}
          {beats.length === 0 ? (
            <div className="rounded-xl border border-dashed border-zinc-800 p-4 text-xs text-zinc-500">
              No script beats generated for this run.
            </div>
          ) : (
            beats.map((b, idx) => (
              <div
                key={`${b.tag}-${idx}`}
                className="rounded-xl border border-zinc-800/90 bg-zinc-900/50 p-3.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="rounded-md bg-sky-500/15 px-2 py-0.5 font-mono text-[11px] font-semibold text-sky-300">
                    {idx + 1}. {b.tag || b.beat || 'BEAT'}
                  </span>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-zinc-100">{b.spoken}</p>
                {Array.isArray(b.visual_queries) && b.visual_queries.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {b.visual_queries.map((q, qi) => (
                      <span
                        key={qi}
                        className="rounded border border-zinc-800 bg-zinc-950 px-2 py-0.5 font-mono text-[10px] text-zinc-400"
                      >
                        query: {q}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {section === 'dossier' && (
        <div className="space-y-3">
          {!dossier ? (
            <div className="rounded-xl border border-dashed border-zinc-800 p-4 text-xs text-zinc-500">
              No <code className="text-zinc-400">research_dossier.json</code> found.
            </div>
          ) : (
            <>
              {[
                ['Verified Facts', dossier.verified_facts, CheckCircle2, 'text-emerald-400'],
                ['Key Numbers & Specs', dossier.key_numbers_and_specs, FileText, 'text-sky-400'],
                ['Official Claims to Scrutinize', dossier.official_claims_to_scrutinize, GitBranch, 'text-violet-400'],
                ['Risks & Bottlenecks', dossier.risks_and_bottlenecks, AlertTriangle, 'text-amber-400'],
              ].map(([title, items, Icon, color]) => (
                <div
                  key={title}
                  className="rounded-xl border border-zinc-800/90 bg-zinc-900/50 p-3.5"
                >
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-zinc-200">
                    <Icon className={`h-3.5 w-3.5 ${color}`} />
                    <span>{title}</span>
                  </div>
                  {Array.isArray(items) && items.length > 0 ? (
                    <ul className="mt-2 space-y-1.5 text-xs text-zinc-300">
                      {items.map((txt, idx) => (
                        <li key={idx} className="leading-relaxed">
                          • {txt}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-1.5 text-xs text-zinc-500">None recorded.</p>
                  )}
                </div>
              ))}
            </>
          )}
        </div>
      )}
    </div>
  );
}
