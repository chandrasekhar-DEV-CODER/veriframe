import mongoose from 'mongoose';

const BriefingRunSchema = new mongoose.Schema(
  {
    runId: { type: String, required: true, unique: true, index: true },
    topic: { type: String, required: true },
    autoTopic: { type: Boolean, default: false },
    category: { type: String, default: 'india_tech' },
    lang: { type: String, default: 'en' },
    maxPages: { type: Number, default: 4 },
    maxHops: { type: Number, default: 0 },
    allowVideoApi: { type: Boolean, default: false },
    allowVerifyApi: { type: Boolean, default: false },
    render: { type: Boolean, default: false },
    status: {
      type: String,
      enum: ['queued', 'running', 'completed', 'failed'],
      default: 'queued',
      index: true,
    },
    runDir: { type: String, default: '' },
    cliCommand: { type: String, default: '' },
    currentStage: { type: String, default: 'queued' },
    stages: { type: mongoose.Schema.Types.Mixed, default: {} },
    summaryMetrics: {
      uniqueImagesUsed: { type: Number, default: 0 },
      uniqueClipsUsed: { type: Number, default: 0 },
      totalTrackedAssets: { type: Number, default: 0 },
      brollDirectoryCount: { type: Number, default: 0 },
      brollVideoDirectoryCount: { type: Number, default: 0 },
      webmCount: { type: Number, default: 0 },
      zeroWebmClean: { type: Boolean, default: true },
      articlesCrawled: { type: Number, default: 0 },
      sourcesIndexed: { type: Number, default: 0 },
      claimsIndexed: { type: Number, default: 0 },
      topRagMatches: { type: Number, default: 0 },
      beatsGenerated: { type: Number, default: 0 },
      totalDurationSec: { type: Number, default: null },
      stageTimingsSec: { type: mongoose.Schema.Types.Mixed, default: null },
      deviceTier: { type: String, default: null },
      selectedLlm: { type: String, default: null },
      engineUsed: { type: mongoose.Schema.Types.Mixed, default: null },
      videoRouterPlan: { type: mongoose.Schema.Types.Mixed, default: null },
      verifyRouterStatus: { type: mongoose.Schema.Types.Mixed, default: null },
      hasMp4: { type: Boolean, default: false },
      hasSrt: { type: Boolean, default: false },
      mp4SizeBytes: { type: Number, default: 0 },
      mp4Path: { type: String, default: null },
      srtPath: { type: String, default: null },
    },
    logs: { type: [mongoose.Schema.Types.Mixed], default: [] },
    errorLog: { type: String, default: null },
    exitCode: { type: Number, default: null },
    startedAt: { type: Date, default: null },
    completedAt: { type: Date, default: null },
    origin: {
      type: String,
      enum: ['workbench', 'disk_sync'],
      default: 'workbench',
    },
  },
  {
    timestamps: true,
  }
);

BriefingRunSchema.index({ createdAt: -1 });
BriefingRunSchema.index({ status: 1, createdAt: -1 });

export const BriefingRun =
  mongoose.models.BriefingRun || mongoose.model('BriefingRun', BriefingRunSchema);
