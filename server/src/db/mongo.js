import mongoose from 'mongoose';
import { env } from '../config/env.js';

let lastConnectionError = null;
let lastAttemptAt = null;

export function maskMongoUri(uri) {
  if (!uri) return '';
  return uri.replace(/\/\/([^:]+):([^@]+)@/, '//$1:***@');
}

export function isMongoConnected() {
  return mongoose.connection.readyState === 1;
}

export function getMongoStatus() {
  const states = {
    0: 'disconnected',
    1: 'connected',
    2: 'connecting',
    3: 'disconnecting',
  };
  const state = states[mongoose.connection.readyState] || 'unknown';
  return {
    connected: mongoose.connection.readyState === 1,
    state,
    mode: mongoose.connection.readyState === 1 ? 'mongodb' : 'disk_fallback',
    uriMasked: maskMongoUri(env.mongodbUri),
    lastAttemptAt,
    lastError: lastConnectionError,
  };
}

export async function connectMongo() {
  lastAttemptAt = new Date().toISOString();
  try {
    mongoose.set('strictQuery', true);
    await mongoose.connect(env.mongodbUri, {
      serverSelectionTimeoutMS: 4000,
    });
    lastConnectionError = null;
    console.log(`[mongo] Connected to ${maskMongoUri(env.mongodbUri)}`);
    return true;
  } catch (err) {
    lastConnectionError = err?.message || String(err);
    console.warn(`[mongo] Unavailable (${lastConnectionError}); using runs/ disk fallback mode.`);
    return false;
  }
}

mongoose.connection.on('disconnected', () => {
  if (!lastConnectionError) {
    lastConnectionError = 'MongoDB disconnected';
  }
});

mongoose.connection.on('connected', () => {
  lastConnectionError = null;
});
