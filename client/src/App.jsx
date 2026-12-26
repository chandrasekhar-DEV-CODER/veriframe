import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Cpu, Database, Server } from 'lucide-react';
import {
  cancelRun,
  fetchCapabilities,
  fetchHealth,
  fetchRunDetail,
  fetchRuns,
  startRun,
  subscribeRunStream,
  syncRuns,
} from './api/veriframeApi';
import { RunSidebar } from './components/RunSidebar';
import { BriefingComposer } from './components/BriefingComposer';
import { PipelineStages } from './components/PipelineStages';
import { LiveConsole } from './components/LiveConsole';
import { InspectorCanvas } from './components/InspectorCanvas';

export default function App() {
  const [health, setHealth] = useState(null);
  const [capabilities, setCapabilities] = useState(null);
  const [runs, setRuns] = useState([]);
  const [counts, setCounts] = useState({ total: 0, completed: 0, running: 0, failed: 0 });
  const [loadingRuns, setLoadingRuns] = useState(true);
  const [syncing, setSyncing] = useState(false);

  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  const [selectedRunId, setSelectedRunId] = useState(null);
  const [selectedRunDetail, setSelectedRunDetail] = useState(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [launching, setLaunching] = useState(false);
  const [launchError, setLaunchError] = useState(null);
  const [sseConnected, setSseConnected] = useState(false);
  const [liveLogs, setLiveLogs] = useState([]);

  const streamCleanupRef = useRef(null);
  const didInitSelectRef = useRef(false);
  const activeStreamRunIdRef = useRef(null);

  const loadRunsList = useCallback(
    async ({ sync = false } = {}) => {
      try {
        const data = await fetchRuns({ q: searchQuery, status: statusFilter, sync });
        setRuns(data.runs || []);
        setCounts(data.counts || {});
        setHealth((prev) => ({ ...(prev || {}), mongo: data.mongo }));
        return data.runs || [];
      } catch (err) {
        console.error('Failed to load runs:', err);
        return [];
      } finally {
        setLoadingRuns(false);
      }
    },
    [searchQuery, statusFilter]
  );

  const loadDetail = useCallback(async (runId, { preserveLogs = false } = {}) => {
    if (!runId) return;
    setLoadingDetail(true);
    try {
      const data = await fetchRunDetail(runId);
      setSelectedRunDetail((prev) => {
        if (
          preserveLogs &&
          prev?.runId === runId &&
          ['running', 'queued'].includes(prev?.status)
        ) {
          return { ...data.run, stages: prev.stages, currentStage: prev.currentStage };
        }
        return data.run;
      });
      if (!preserveLogs) {
        setLiveLogs(data.run?.logs || []);
      }
    } catch (err) {
      console.error('Failed to load detail:', err);
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  // Initial load: health, capabilities, runs list
  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        const [h, c] = await Promise.all([fetchHealth(), fetchCapabilities()]);
        if (mounted) {
          setHealth(h);
          setCapabilities(c);
          if (c?.probing) {
            setTimeout(() => {
              fetchCapabilities().then((fresh) => mounted && setCapabilities(fresh));
            }, 4000);
          }
        }
      } catch (err) {
        console.warn('Initial system probe warning:', err);
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    let mounted = true;
    loadRunsList().then((items) => {
      if (!mounted) return;
      if (!didInitSelectRef.current && items.length > 0) {
        didInitSelectRef.current = true;
        const preferred =
          items.find((r) => r.runId === 'live_20261225_183107') || items[0];
        setSelectedRunId(preferred.runId);
      }
    });
    return () => {
      mounted = false;
    };
  }, [loadRunsList]);

  useEffect(() => {
    if (!selectedRunId) return;
    const isAlreadyStreamingSelected =
      activeStreamRunIdRef.current === selectedRunId &&
      selectedRunDetail?.runId === selectedRunId &&
      ['running', 'queued'].includes(selectedRunDetail?.status);
    loadDetail(selectedRunId, { preserveLogs: isAlreadyStreamingSelected });
  }, [selectedRunId, loadDetail]);

  // Attach SSE when selected run is active ('running' or 'queued')
  useEffect(() => {
    if (streamCleanupRef.current) {
      streamCleanupRef.current();
      streamCleanupRef.current = null;
    }
    setSseConnected(false);

    if (
      !selectedRunId ||
      !selectedRunDetail ||
      selectedRunDetail.runId !== selectedRunId ||
      !['running', 'queued'].includes(selectedRunDetail.status)
    ) {
      return undefined;
    }

    setSseConnected(true);
    activeStreamRunIdRef.current = selectedRunId;
    const unsubscribe = subscribeRunStream(selectedRunId, {
      onSnapshot: (payload) => {
        if (payload.run) {
          setSelectedRunDetail((prev) => ({ ...(prev || {}), ...payload.run }));
        }
        if (Array.isArray(payload.logs)) {
          setLiveLogs(payload.logs);
        }
      },
      onLog: (entry) => {
        setLiveLogs((prev) => [...prev.slice(-599), entry]);
      },
      onStage: (payload) => {
        setSelectedRunDetail((prev) =>
          prev
            ? {
                ...prev,
                topic: payload.topic || prev.topic,
                currentStage: payload.currentStage,
                stages: payload.stages,
                summaryMetrics: {
                  ...(prev.summaryMetrics || {}),
                  ...(payload.summaryMetrics || {}),
                },
              }
            : prev
        );
      },
      onArtifact: () => {
        loadDetail(selectedRunId, { preserveLogs: true });
      },
      onDone: (payload) => {
        setSseConnected(false);
        activeStreamRunIdRef.current = null;
        if (payload.run) {
          setSelectedRunDetail((prev) => ({
            ...(prev || {}),
            ...payload.run,
            artifacts: payload.artifacts || prev?.artifacts,
          }));
        }
        loadRunsList();
        loadDetail(selectedRunId);
      },
      onError: () => {
        setSseConnected(false);
      },
    });

    streamCleanupRef.current = unsubscribe;
    return () => {
      unsubscribe();
      streamCleanupRef.current = null;
      activeStreamRunIdRef.current = null;
    };
  }, [selectedRunId, selectedRunDetail?.status, selectedRunDetail?.runId, loadDetail, loadRunsList]);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const data = await syncRuns();
      setRuns(data.runs || []);
      setCounts(data.counts || {});
      setHealth((prev) => ({ ...(prev || {}), mongo: data.mongo }));
      if (selectedRunId) await loadDetail(selectedRunId);
    } finally {
      setSyncing(false);
    }
  };

  const handleLaunch = async (payload) => {
    setLaunching(true);
    setLaunchError(null);
    try {
      const data = await startRun(payload);
      const newRun = data.run;
      setRuns((prev) => [newRun, ...prev.filter((r) => r.runId !== newRun.runId)]);
      setSelectedRunId(newRun.runId);
      setSelectedRunDetail(newRun);
      setLiveLogs([]);
    } catch (err) {
      setLaunchError(err.message || String(err));
    } finally {
      setLaunching(false);
    }
  };

  const handleCancel = async (runId) => {
    try {
      await cancelRun(runId);
      loadRunsList();
    } catch (err) {
      setLaunchError(err.message || String(err));
    }
  };

  const mongoConnected = health?.mongo?.connected;
  const deviceTier = capabilities?.deviceProfile?.tier || 'tier1_compact';
  const vramGb =
    capabilities?.videoPlanApiOff?.device?.vram_gb ??
    capabilities?.deviceProfile?.vram_gb ??
    0;
  const ramGb =
    capabilities?.videoPlanApiOff?.device?.system_ram_gb ??
    capabilities?.deviceProfile?.total_ram_gb ??
    5.88;

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-zinc-950 text-zinc-100">
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-zinc-800/90 bg-zinc-950 px-4 py-2.5">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-sky-400 to-indigo-600 font-mono text-xs font-bold text-zinc-950 shadow-sm shadow-sky-500/30">
            VF
          </div>
          <div>
            <h1 className="text-sm font-semibold tracking-tight text-zinc-100">
              VeriFrame Control Workbench
            </h1>
            <p className="text-[11px] text-zinc-500">
              Codex Pipeline Runner · Claude Artifact Canvas · D:\veriframe
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-zinc-300">
            <Cpu className="h-3.5 w-3.5 text-violet-400" />
            <span className="font-mono">{deviceTier}</span>
            <span className="text-zinc-500">· {vramGb} GB VRAM · {ramGb} GB RAM</span>
          </span>

          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 ${
              mongoConnected
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : 'border-amber-500/30 bg-amber-500/10 text-amber-300'
            }`}
          >
            <Database className="h-3.5 w-3.5" />
            <span>{mongoConnected ? 'MongoDB Connected' : 'Disk Fallback Mode'}</span>
          </span>

          <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-1 text-sky-300">
            <Server className="h-3.5 w-3.5" />
            <span className="font-mono">Express :{health?.port || 5050}</span>
          </span>
        </div>
      </header>

      <main className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12">
        <div className="min-h-0 lg:col-span-3 xl:col-span-3">
          <RunSidebar
            runs={runs}
            counts={counts}
            selectedRunId={selectedRunId}
            onSelectRun={(id) => setSelectedRunId(id)}
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            statusFilter={statusFilter}
            onStatusFilterChange={setStatusFilter}
            onRefresh={handleSync}
            syncing={syncing}
            loading={loadingRuns}
          />
        </div>

        <div className="flex min-h-0 flex-col gap-3 overflow-y-auto bg-zinc-950/60 p-4 lg:col-span-4 xl:col-span-4">
          <BriefingComposer
            capabilities={capabilities}
            activeRun={selectedRunDetail}
            launching={launching}
            onLaunch={handleLaunch}
            onCancel={handleCancel}
          />

          {launchError && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-xs text-rose-200">
              {launchError}
            </div>
          )}

          <PipelineStages
            stages={selectedRunDetail?.stages}
            runStatus={selectedRunDetail?.status}
          />

          <LiveConsole
            run={selectedRunDetail}
            logs={liveLogs}
            sseConnected={sseConnected}
          />
        </div>

        <div className="min-h-0 lg:col-span-5 xl:col-span-5">
          <InspectorCanvas
            run={selectedRunDetail}
            capabilities={capabilities}
            loading={loadingDetail}
            onRerunWithRender={(r) =>
              handleLaunch({
                topic: r.topic,
                autoTopic: false,
                category: r.category || 'india_tech',
                lang: r.lang || 'en',
                maxPages: r.maxPages ?? 4,
                maxHops: r.maxHops ?? 0,
                allowVideoApi: Boolean(r.allowVideoApi),
                allowVerifyApi: Boolean(r.allowVerifyApi),
                render: true,
              })
            }
          />
        </div>
      </main>
    </div>
  );
}
