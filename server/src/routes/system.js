import express from 'express';
import { getMongoStatus } from '../db/mongo.js';
import { getSystemCapabilities } from '../services/systemProbe.js';
import { env } from '../config/env.js';
import fs from 'node:fs';

const router = express.Router();

router.get('/health', (_req, res) => {
  res.json({
    ok: true,
    service: 'veriframe-control-plane',
    port: env.port,
    mongo: getMongoStatus(),
    pythonExists: fs.existsSync(env.veriframePython),
    runsDirExists: fs.existsSync(env.runsDir),
    timestamp: new Date().toISOString(),
  });
});

router.get('/system/capabilities', async (req, res) => {
  const refresh = req.query.refresh === '1' || req.query.refresh === 'true';
  const data = await getSystemCapabilities({ refresh });
  res.json({
    ...data,
    mongo: getMongoStatus(),
  });
});

export default router;
