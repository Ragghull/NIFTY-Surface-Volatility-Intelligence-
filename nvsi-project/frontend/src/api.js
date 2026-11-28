/**
 * API client and WebSocket helpers for NVSI Volatility Forecaster.
 * 
 * Provides fallback to demo data when backend is unavailable.
 * Demo data is clearly marked with a badge.
 */

import {
  generateSurfaceHistory,
  generateOptionChain,
  generateForecast,
  generateMetrics,
  generateArbitrageReports,
  isValidSurfaceData,
  isValidChainData,
  isValidMetricsData,
  DemoBadge,
} from './demoData';

const API_BASE = import.meta.env.VITE_API_URL || '/api';
const WS_BASE = import.meta.env.VITE_WS_URL || 
  (window.location.protocol === 'https:' ? 'wss://' : 'ws://') + 
  (import.meta.env.VITE_API_URL ? import.meta.env.VITE_API_URL.replace(/^http/, 'ws') : window.location.host);

// Global Error listener callback
let globalErrorListener = null;

export function registerErrorListener(listener) {
  globalErrorListener = listener;
}

function notifyError(message) {
  if (globalErrorListener) {
    globalErrorListener(message);
  }
  console.error('[NVSI API Error]', message);
}

// Track whether we're using demo data
let usingDemoData = false;

export function isUsingDemoData() {
  return usingDemoData;
}

export function getDemoBadge() {
  return DemoBadge();
}

async function fetchJson(endpoint) {
  try {
    const res = await fetch(`${API_BASE}${endpoint}`);
    if (!res.ok) {
      let errDetail = res.statusText;
      try {
        const errJson = await res.json();
        errDetail = errJson.detail || errDetail;
      } catch {
        // ignore
      }
      throw new Error(`API ${res.status}: ${errDetail}`);
    }
    const data = await res.json();
    usingDemoData = false;
    return data;
  } catch (err) {
    notifyError(err.message || 'Network communication failure');
    throw err;
  }
}

// Try API first, fall back to demo data
async function fetchWithDemoFallback(endpoint, demoGenerator, validator = null) {
  try {
    const data = await fetchJson(endpoint);
    if (validator && !validator(data)) {
      console.warn('[NVSI] API returned invalid data, using demo fallback');
      usingDemoData = true;
      return demoGenerator();
    }
    return data;
  } catch (err) {
    console.warn('[NVSI] API unavailable, using demo data:', err.message);
    usingDemoData = true;
    return demoGenerator();
  }
}

export const api = {
  getSymbols: async () => {
    try {
      return await fetchJson('/symbols');
    } catch {
      return ['NIFTY', 'BANKNIFTY'];
    }
  },
  
  getLatestSurface: async (symbol = 'NIFTY', source) => {
    try {
      const data = await fetchJson(`/surface/latest?symbol=${encodeURIComponent(symbol)}${source ? `&source=${encodeURIComponent(source)}` : ''}`);
      if (isValidSurfaceData(data)) return data;
    } catch {
      // Fall through to demo
    }
    usingDemoData = true;
    const history = generateSurfaceHistory(symbol, 1);
    return history[history.length - 1] || generateSurfaceHistory(symbol, 1)[0];
  },
  
  getSurfaceHistory: async (symbol = 'NIFTY', limit = 300, source) => {
    return fetchWithDemoFallback(
      `/surface/history?symbol=${encodeURIComponent(symbol)}&limit=${limit}${source ? `&source=${encodeURIComponent(source)}` : ''}`,
      () => ({ symbol, count: limit, surfaces: generateSurfaceHistory(symbol, limit) }),
      (data) => data?.surfaces?.length > 0
    );
  },
  
  getSurfaceByTimestamp: (timestamp, symbol = 'NIFTY', source) =>
    fetchJson(`/surface/${encodeURIComponent(timestamp)}?symbol=${encodeURIComponent(symbol)}${source ? `&source=${encodeURIComponent(source)}` : ''}`),
  
  getTermSlice: (symbol = 'NIFTY', strikeIdx = 7, source) =>
    fetchJson(`/slice/term?symbol=${encodeURIComponent(symbol)}&strike_idx=${strikeIdx}${source ? `&source=${encodeURIComponent(source)}` : ''}`),
  
  getSmileSlice: (symbol = 'NIFTY', expiryIdx = 0, source) =>
    fetchJson(`/slice/smile?symbol=${encodeURIComponent(symbol)}&expiry_idx=${expiryIdx}${source ? `&source=${encodeURIComponent(source)}` : ''}`),
  
  getForecast: async (model = 'transformer', symbol = 'NIFTY', source) => {
    return fetchWithDemoFallback(
      `/forecast/${encodeURIComponent(model)}?symbol=${encodeURIComponent(symbol)}${source ? `&source=${encodeURIComponent(source)}` : ''}`,
      () => generateForecast(model, symbol),
      isValidSurfaceData
    );
  },
  
  getLatestChain: async (symbol = 'NIFTY', source) => {
    return fetchWithDemoFallback(
      `/chain/latest?symbol=${encodeURIComponent(symbol)}${source ? `&source=${encodeURIComponent(source)}` : ''}`,
      () => generateOptionChain(symbol),
      isValidChainData
    );
  },
  
  getMetrics: async (symbol = 'NIFTY', source) => {
    return fetchWithDemoFallback(
      `/metrics?symbol=${encodeURIComponent(symbol)}${source ? `&source=${encodeURIComponent(source)}` : ''}`,
      () => generateMetrics(symbol),
      isValidMetricsData
    );
  },
  
  getArbitrageReports: async (symbol = 'NIFTY', limit = 50, source) => {
    return fetchWithDemoFallback(
      `/arbitrage/report?symbol=${encodeURIComponent(symbol)}&limit=${limit}${source ? `&source=${encodeURIComponent(source)}` : ''}`,
      () => generateArbitrageReports(symbol, limit),
      (data) => Array.isArray(data) && data.length > 0
    );
  },
};

/**
 * Creates an auto-reconnecting WebSocket connection to /ws/forecast.
 */
export function createForecastWebSocket({ symbol, model, onMessage, onStatusChange }) {
  let ws = null;
  let isClosedByUser = false;
  let reconnectTimeout = null;
  let reconnectDelay = 1000;

  function connect() {
    if (isClosedByUser) return;

    const wsUrl = `${WS_BASE}/ws/forecast?symbol=${encodeURIComponent(symbol)}&model=${encodeURIComponent(model)}`;
    onStatusChange?.('CONNECTING');

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
      onStatusChange?.('CONNECTED');
      reconnectDelay = 1000;
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        onMessage?.(data);
      } catch (err) {
        console.error('WebSocket parse error:', err);
      }
    };

    ws.onerror = (err) => {
      console.warn('WebSocket error:', err);
      onStatusChange?.('ERROR');
    };

    ws.onclose = () => {
      if (!isClosedByUser) {
        onStatusChange?.('DISCONNECTED');
        reconnectTimeout = setTimeout(() => {
          reconnectDelay = Math.min(reconnectDelay * 1.5, 10000);
          connect();
        }, reconnectDelay);
      } else {
        onStatusChange?.('CLOSED');
      }
    };
  }

  connect();

  return {
    close: () => {
      isClosedByUser = true;
      if (reconnectTimeout) clearTimeout(reconnectTimeout);
      if (ws) ws.close();
      onStatusChange?.('CLOSED');
    },
  };
}
