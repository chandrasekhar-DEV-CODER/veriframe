import React, { useState } from 'react';
import {
  CheckCircle2,
  Film,
  Image as ImageIcon,
  Layers,
  Play,
  ShieldAlert,
  ShieldCheck,
  X,
} from 'lucide-react';

export function VisualManifestTab({ run, onRerunWithRender }) {
  const [lightboxAsset, setLightboxAsset] = useState(null);

  const manifest = run?.artifacts?.usedVisualManifest;
  const brollFiles = run?.artifacts?.brollFiles || [];
  const brollVideoFiles = run?.artifacts?.brollVideoFiles || [];
  const m = run?.summaryMetrics || {};

  const usedImages = Array.isArray(manifest?.used_images) ? manifest.used_images : [];
  const usedClips = Array.isArray(manifest?.used_clips) ? manifest.used_clips : [];

  const uniqueImagesUsed = manifest?.unique_images_used ?? m.uniqueImagesUsed ?? usedImages.length;
  const uniqueClipsUsed = manifest?.unique_clips_used ?? m.uniqueClipsUsed ?? usedClips.length;
  const totalTrackedAssets = uniqueImagesUsed + uniqueClipsUsed;
  const webmCount = m.webmCount ?? 0;
  const zeroWebmClean = webmCount === 0;

  const brollMap = new Map(brollFiles.map((f) => [f.filename.toLowerCase(), f]));
  const videoMap = new Map(brollVideoFiles.map((f) => [f.filename.toLowerCase(), f]));

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
        <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/60 p-3">
          <div className="flex items-center justify-between text-[11px] text-zinc-400">
            <span>Unique Images Used</span>
            <ImageIcon className="h-3.5 w-3.5 text-sky-400" />
          </div>
          <div className="mt-1.5 font-mono text-2xl font-bold text-zinc-50">
            {uniqueImagesUsed}
          </div>
          <div className="mt-0.5 text-[10px] text-zinc-500">
            {brollFiles.length} file(s) in broll/
          </div>
        </div>

        <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/60 p-3">
          <div className="flex items-center justify-between text-[11px] text-zinc-400">
            <span>Unique Clips Used</span>
            <Film className="h-3.5 w-3.5 text-violet-400" />
          </div>
          <div className="mt-1.5 font-mono text-2xl font-bold text-zinc-50">
            {uniqueClipsUsed}
          </div>
          <div className="mt-0.5 text-[10px] text-zinc-500">
            {brollVideoFiles.length} file(s) in broll_video/
          </div>
        </div>

        <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/60 p-3">
          <div className="flex items-center justify-between text-[11px] text-zinc-400">
            <span>Total Tracked Assets</span>
            <Layers className="h-3.5 w-3.5 text-cyan-400" />
          </div>
          <div className="mt-1.5 font-mono text-2xl font-bold text-zinc-50">
            {totalTrackedAssets}
          </div>
          <div className="mt-0.5 text-[10px] text-zinc-500">
            {manifest ? 'From used_visual_manifest.json' : 'No manifest written'}
          </div>
        </div>

        <div
          className={`rounded-xl border p-3 ${
            zeroWebmClean
              ? 'border-emerald-500/35 bg-emerald-950/15'
              : 'border-amber-500/40 bg-amber-950/20'
          }`}
        >
          <div className="flex items-center justify-between text-[11px] text-zinc-300">
            <span>Zero .webm Status</span>
            {zeroWebmClean ? (
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
            ) : (
              <ShieldAlert className="h-3.5 w-3.5 text-amber-400" />
            )}
          </div>
          <div
            className={`mt-1.5 font-mono text-lg font-bold ${
              zeroWebmClean ? 'text-emerald-300' : 'text-amber-300'
            }`}
          >
            {zeroWebmClean ? 'CLEAN (0)' : `${webmCount} .webm`}
          </div>
          <div className="mt-0.5 text-[10px] text-zinc-400">
            {zeroWebmClean ? 'All .webm clips filtered out' : 'Legacy .webm clips present'}
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/45 p-3.5">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold text-zinc-200">
              Manifested Images ({usedImages.length})
            </h3>
            <p className="text-[11px] text-zinc-500">
              Assets recorded in <code className="text-zinc-300">used_visual_manifest.json</code> (click any badge to preview)
            </p>
          </div>
          {usedImages.length > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-sky-500/10 px-2 py-0.5 text-[10px] font-medium text-sky-300">
              <CheckCircle2 className="h-3 w-3" />
              Deduplicated LRU Manifest
            </span>
          )}
        </div>

        {usedImages.length === 0 ? (
          <div className="mt-3 rounded-lg border border-dashed border-zinc-800 p-4 text-center text-xs text-zinc-400 space-y-2.5">
            {!run?.render && !m.hasMp4 ? (
              <>
                <p>
                  This run executed with <strong className="text-zinc-200">Render MP4 OFF</strong> (crawl, knowledge graph, and script only), so B-roll fetching and <code className="text-zinc-300">used_visual_manifest.json</code> were skipped.
                </p>
                {onRerunWithRender && run?.topic && (
                  <button
                    type="button"
                    onClick={() => onRerunWithRender(run)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-sky-400"
                  >
                    <Play className="h-3.5 w-3.5 fill-current" />
                    <span>Run &ldquo;{run.topic}&rdquo; with Render MP4 ON</span>
                  </button>
                )}
              </>
            ) : (
              <p className="text-zinc-500">
                No images recorded in <code className="text-zinc-400">used_visual_manifest.json</code> for this run.
              </p>
            )}
          </div>
        ) : (
          <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-4">
            {usedImages.map((imgName, idx) => {
              const fileInfo = brollMap.get(String(imgName).toLowerCase());
              const isPng = String(imgName).toLowerCase().endsWith('.png');
              return (
                <button
                  key={`${imgName}-${idx}`}
                  type="button"
                  onClick={() => fileInfo && setLightboxAsset(fileInfo)}
                  className="group overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950/80 text-left transition hover:border-sky-500/50"
                >
                  <div className="relative aspect-video w-full overflow-hidden bg-zinc-900">
                    {fileInfo ? (
                      <img
                        src={fileInfo.url}
                        alt={imgName}
                        loading="lazy"
                        className="h-full w-full object-cover transition duration-200 group-hover:scale-105"
                      />
                    ) : (
                      <div className="flex h-full items-center justify-center text-[10px] text-zinc-600">
                        Missing on disk
                      </div>
                    )}
                    <span
                      className={`absolute right-1.5 top-1.5 rounded px-1.5 py-0.5 font-mono text-[9px] font-semibold uppercase ${
                        isPng
                          ? 'bg-violet-500/80 text-white'
                          : 'bg-sky-500/80 text-zinc-950'
                      }`}
                    >
                      {isPng ? 'PNG' : 'JPG'}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-1 px-2 py-1.5">
                    <span className="truncate font-mono text-[11px] font-medium text-zinc-200">
                      {imgName}
                    </span>
                    {fileInfo && (
                      <span className="shrink-0 font-mono text-[10px] text-zinc-500">
                        {Math.round(fileInfo.sizeBytes / 1024)}KB
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div className="rounded-xl border border-zinc-800/90 bg-zinc-900/45 p-3.5">
        <h3 className="text-xs font-semibold text-zinc-200">
          Video Clips Recorded ({usedClips.length}) &amp; broll_video/ ({brollVideoFiles.length})
        </h3>
        {usedClips.length === 0 && brollVideoFiles.length === 0 ? (
          <p className="mt-2 text-xs text-zinc-500">
            Zero motion/AI clips tracked — rendered exclusively via verified stills with Ken Burns zoompan.
          </p>
        ) : (
          <div className="mt-2.5 flex flex-wrap gap-2">
            {(usedClips.length > 0 ? usedClips : brollVideoFiles.map((f) => f.filename)).map(
              (clipName, idx) => {
                const isWebm = String(clipName).toLowerCase().endsWith('.webm');
                const info = videoMap.get(String(clipName).toLowerCase());
                return (
                  <div
                    key={`${clipName}-${idx}`}
                    className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 font-mono text-xs ${
                      isWebm
                        ? 'border-amber-500/40 bg-amber-950/20 text-amber-200'
                        : 'border-zinc-800 bg-zinc-950 text-zinc-200'
                    }`}
                  >
                    <Film className="h-3.5 w-3.5" />
                    <span>{clipName}</span>
                    {info && (
                      <span className="text-[10px] text-zinc-400">
                        {(info.sizeBytes / (1024 * 1024)).toFixed(1)} MB
                      </span>
                    )}
                    {isWebm && (
                      <span className="rounded bg-amber-500/20 px-1 py-0.5 text-[9px] font-bold uppercase text-amber-300">
                        .webm
                      </span>
                    )}
                  </div>
                );
              }
            )}
          </div>
        )}
      </div>

      {brollFiles.length > usedImages.length && (
        <div className="rounded-xl border border-zinc-800/80 bg-zinc-900/35 p-3.5">
          <h3 className="text-xs font-semibold text-zinc-300">
            All Images in output/broll/ ({brollFiles.length})
          </h3>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {brollFiles.map((f) => (
              <button
                key={f.filename}
                type="button"
                onClick={() => setLightboxAsset(f)}
                className="rounded-md border border-zinc-800 bg-zinc-950 px-2 py-1 font-mono text-[11px] text-zinc-300 hover:border-sky-500/50 hover:text-white"
              >
                {f.filename}
              </button>
            ))}
          </div>
        </div>
      )}

      {lightboxAsset && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
          onClick={() => setLightboxAsset(null)}
        >
          <div
            className="max-w-3xl overflow-hidden rounded-2xl border border-zinc-700 bg-zinc-950 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-zinc-800 px-4 py-2.5">
              <span className="font-mono text-xs font-medium text-zinc-200">
                {lightboxAsset.filename} ({Math.round(lightboxAsset.sizeBytes / 1024)} KB)
              </span>
              <button
                type="button"
                onClick={() => setLightboxAsset(null)}
                className="rounded-lg p-1 text-zinc-400 hover:bg-zinc-800 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <img
              src={lightboxAsset.url}
              alt={lightboxAsset.filename}
              className="max-h-[75vh] w-full object-contain bg-black"
            />
          </div>
        </div>
      )}
    </div>
  );
}
