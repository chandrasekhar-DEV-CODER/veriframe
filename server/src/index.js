import express from 'express';
import cors from 'cors';
import { env } from './config/env.js';
import { connectMongo } from './db/mongo.js';
import systemRoutes from './routes/system.js';
import runsRoutes from './routes/runs.js';
import { syncRunsWithMongo } from './services/runStore.js';
import { warmSystemProbe } from './services/systemProbe.js';
import { activeRuns } from './services/pipelineRunner.js';

export function createApp() {
  const app = express();
  app.use(cors({ origin: [env.clientOrigin, 'http://127.0.0.1:5173'], credentials: true }));
  app.use(express.json({ limit: '2mb' }));

  app.use('/api', systemRoutes);
  app.use('/api/runs', runsRoutes);

  app.use((err, _req, res, _next) => {
    console.error('[server] Unhandled error:', err);
    res.status(err.statusCode || 500).json({
      error: err.message || 'Internal server error',
    });
  });

  return app;
}

async function start() {
  await connectMongo();
  await syncRunsWithMongo(activeRuns).catch((err) => {
    console.warn('[sync] Initial disk->Mongo sync skipped:', err?.message || err);
  });

  const app = createApp();
  app.listen(env.port, () => {
    console.log(`[server] VeriFrame Control Plane listening on http://127.0.0.1:${env.port}`);
    warmSystemProbe();
  });
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].replace(/\\/g, '/'))) {
  start();
} else if (process.env.VERIFRAME_TEST !== '1') {
  start();
}
