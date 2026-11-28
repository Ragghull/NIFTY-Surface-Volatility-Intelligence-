/**
 * Centralized Demo Data System for NVSI
 * 
 * Provides deterministic, coherent mock data for demonstration purposes.
 * All simulated values are clearly marked as DEMO DATA.
 * 
 * Data relationships are maintained for consistency:
 * - Market Overview prices align with Support & Resistance
 * - Options strategy payoffs match selected strikes/premiums
 * - IV surfaces are coherent across Term Structure and Smile slices
 */

// === Configuration ===
const DEMO_BADGE = 'DEMO DATA — SIMULATED, NOT LIVE MARKET DATA';

// Seeded random number generator for determinism
let seed = 42;
function seededRandom() {
  seed = (seed * 9301 + 49297) % 233280;
  return seed / 233280;
}
function resetSeed(newSeed = 42) {
  seed = newSeed;
}

// === Canonical Grid (matches backend config) ===
export const CANONICAL_EXPIRIES = [7/365, 14/365, 30/365, 60/365, 90/365, 180/365, 270/365, 365/365];
export const CANONICAL_LOG_MONEYNESS = [-0.07, -0.06, -0.05, -0.04, -0.03, -0.02, -0.01, 0.0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07];

// === Base Price Configuration ===
const NIFTY_BASE_PRICE = 24500;
const BANKNIFTY_BASE_PRICE = 51000;

// === Generate Coherent Historical Prices ===
export function generateHistoricalPrices(symbol = 'NIFTY', days = 365) {
  resetSeed(symbol === 'NIFTY' ? 42 : 142);
  
  const basePrice = symbol === 'NIFTY' ? NIFTY_BASE_PRICE : BANKNIFTY_BASE_PRICE;
  const prices = [];
  const dates = [];
  
  // Start from one year ago
  const startDate = new Date('2025-10-29');
  startDate.setFullYear(startDate.getFullYear() - 1);
  
  let currentPrice = basePrice * (0.88 + seededRandom() * 0.1); // Start 2-12% below current
  
  for (let i = 0; i < days; i++) {
    const date = new Date(startDate);
    date.setDate(date.getDate() + i);
    
    // Skip weekends
    if (date.getDay() === 0 || date.getDay() === 6) continue;
    
    dates.push(date.toISOString().slice(0, 10));
    
    // Random walk with drift toward base price
    const drift = (basePrice - currentPrice) * 0.001;
    const noise = (seededRandom() - 0.5) * basePrice * 0.015;
    currentPrice = Math.max(basePrice * 0.75, Math.min(basePrice * 1.25, currentPrice + drift + noise));
    prices.push(currentPrice);
  }
  
  // Ensure the last price is close to the base price
  if (prices.length > 0) {
    prices[prices.length - 1] = basePrice * (0.99 + seededRandom() * 0.02);
  }
  
  return { prices, dates };
}

// === Generate Coherent IV Surface ===
export function generateIVSurface(symbol = 'NIFTY', date = new Date()) {
  resetSeed(symbol === 'NIFTY' ? 42 : 142);
  
  const baseIV = symbol === 'NIFTY' ? 0.15 : 0.18; // 15% or 18% base volatility
  
  const iv = [];
  for (let i = 0; i < 8; i++) {
    const row = [];
    const expiry = CANONICAL_EXPIRIES[i];
    
    for (let j = 0; j < 15; j++) {
      const logM = CANONICAL_LOG_MONEYNESS[j];
      
      // Volatility smile: higher IV for OTM options
      const smileEffect = Math.abs(logM) * 0.08;
      
      // Term structure: slightly higher IV for shorter expiries
      const termEffect = (1 - expiry * 2) * 0.02;
      
      // Base IV with noise
      const noise = (seededRandom() - 0.5) * 0.02;
      
      const vol = baseIV + smileEffect + termEffect + noise;
      row.push(Math.max(0.05, Math.min(0.50, vol)));
    }
    iv.push(row);
  }
  
  return iv;
}

// === Generate Demo Surface History ===
export function generateSurfaceHistory(symbol = 'NIFTY', count = 300) {
  resetSeed(symbol === 'NIFTY' ? 42 : 142);
  
  const { prices, dates } = generateHistoricalPrices(symbol, count);
  const surfaces = [];
  
  const startDate = new Date('2025-10-29');
  startDate.setFullYear(startDate.getFullYear() - 1);
  
  for (let i = 0; i < Math.min(prices.length, dates.length); i++) {
    const spotPrice = prices[i];
    const timestamp = dates[i];
    
    // Generate IV surface with slight variation
    const daySeed = i + (symbol === 'NIFTY' ? 42 : 142);
    seed = daySeed;
    
    const baseIV = 0.15 + (seededRandom() - 0.5) * 0.03;
    const iv = [];
    
    for (let ei = 0; ei < 8; ei++) {
      const row = [];
      const expiry = CANONICAL_EXPIRIES[ei];
      
      for (let mi = 0; mi < 15; mi++) {
        const logM = CANONICAL_LOG_MONEYNESS[mi];
        const smileEffect = Math.abs(logM) * 0.08;
        const termEffect = (1 - expiry * 2) * 0.02;
        const noise = (seededRandom() - 0.5) * 0.015;
        
        const vol = baseIV + smileEffect + termEffect + noise;
        row.push(Math.max(0.05, Math.min(0.50, vol)));
      }
      iv.push(row);
    }
    
    // Determine shock flag based on price movement
    const prevPrice = i > 0 ? prices[i - 1] : spotPrice;
    const priceChange = Math.abs((spotPrice - prevPrice) / prevPrice);
    const shockFlag = priceChange > 0.03;
    
    surfaces.push({
      symbol,
      timestamp: new Date(timestamp).toISOString(),
      spot_price: spotPrice,
      shock_flag: shockFlag,
      expiries: CANONICAL_EXPIRIES,
      log_moneyness: CANONICAL_LOG_MONEYNESS,
      iv,
    });
  }
  
  return surfaces;
}

// === Generate Demo Option Chain ===
export function generateOptionChain(symbol = 'NIFTY') {
  resetSeed(symbol === 'NIFTY' ? 42 : 142);
  
  const spotPrice = symbol === 'NIFTY' ? NIFTY_BASE_PRICE : BANKNIFTY_BASE_PRICE;
  const quotes = [];
  
  // Generate strikes around spot
  const strikeStep = symbol === 'NIFTY' ? 50 : 100;
  const atmStrike = Math.round(spotPrice / strikeStep) * strikeStep;
  
  // Generate for multiple expiries
  const expiries = [7, 14, 30, 60, 90];
  
  for (const days of expiries) {
    const tte = days / 365;
    
    // Generate 15 strikes around ATM
    for (let i = -7; i <= 7; i++) {
      const strike = atmStrike + i * strikeStep;
      
      // Calculate option price using simplified Black-Scholes approximation
      const baseIV = 0.15 + Math.abs(i) * 0.008;
      
      // Call
      const callPrice = Math.max(0.5, spotPrice * baseIV * Math.sqrt(tte) * (0.5 + i * 0.05));
      const callITM = spotPrice > strike;
      
      quotes.push({
        strike,
        tte,
        is_call: true,
        price: callITM ? Math.max(10, callPrice + (spotPrice - strike) * 0.8) : callPrice,
        bid: callPrice * 0.95,
        ask: callPrice * 1.05,
        iv: baseIV + (seededRandom() - 0.5) * 0.02,
        delta: callITM ? 0.5 + i * 0.05 : 0.5 + i * 0.03,
        gamma: 0.001 - Math.abs(i) * 0.00005,
        vega: spotPrice * 0.01 * Math.sqrt(tte),
        theta: -callPrice * 0.05 / days,
      });
      
      // Put
      const putPrice = Math.max(0.5, spotPrice * baseIV * Math.sqrt(tte) * (0.5 - i * 0.05));
      const putITM = strike > spotPrice;
      
      quotes.push({
        strike,
        tte,
        is_call: false,
        price: putITM ? Math.max(10, putPrice + (strike - spotPrice) * 0.8) : putPrice,
        bid: putPrice * 0.95,
        ask: putPrice * 1.05,
        iv: baseIV + (seededRandom() - 0.5) * 0.02,
        delta: putITM ? -0.5 + i * 0.03 : -0.5 + i * 0.05,
        gamma: 0.001 - Math.abs(i) * 0.00005,
        vega: spotPrice * 0.01 * Math.sqrt(tte),
        theta: -putPrice * 0.05 / days,
      });
    }
  }
  
  return {
    symbol,
    timestamp: new Date().toISOString(),
    spot_price: spotPrice,
    shock_flag: false,
    quote_count: quotes.length,
    quotes,
  };
}

// === Generate Demo Forecast ===
export function generateForecast(model = 'transformer', symbol = 'NIFTY') {
  resetSeed(symbol === 'NIFTY' ? 42 : 142);
  
  const baseIV = symbol === 'NIFTY' ? 0.15 : 0.18;
  const predicted_iv = [];
  
  for (let i = 0; i < 8; i++) {
    const row = [];
    const expiry = CANONICAL_EXPIRIES[i];
    
    for (let j = 0; j < 15; j++) {
      const logM = CANONICAL_LOG_MONEYNESS[j];
      
      // Slightly different smile shape for forecasts
      const smileEffect = Math.abs(logM) * 0.075;
      const termEffect = (1 - expiry * 2) * 0.015;
      const noise = (seededRandom() - 0.5) * 0.01;
      
      const vol = baseIV + smileEffect + termEffect + noise;
      row.push(Math.max(0.05, Math.min(0.50, vol)));
    }
    predicted_iv.push(row);
  }
  
  return {
    symbol,
    model_name: model,
    horizon: '1d',
    timestamp: new Date().toISOString(),
    expiries: CANONICAL_EXPIRIES,
    log_moneyness: CANONICAL_LOG_MONEYNESS,
    predicted_iv,
  };
}

// === Generate Demo Metrics ===
export function generateMetrics(symbol = 'NIFTY') {
  const models = {
    transformer_active: generateLearningCurve('transformer', 'active'),
    transformer_uniform: generateLearningCurve('transformer', 'uniform'),
    lstm_active: generateLearningCurve('lstm', 'active'),
    lstm_uniform: generateLearningCurve('lstm', 'uniform'),
    gru_active: generateLearningCurve('gru', 'active'),
    gru_uniform: generateLearningCurve('gru', 'uniform'),
  };
  
  const walk_forward = [
    { model: 'Transformer', mode: 'active', lookback: 12, mean_rmse: 0.00892, std_rmse: 0.00123, shock_rmse: 0.01456 },
    { model: 'Transformer', mode: 'uniform', lookback: 12, mean_rmse: 0.00945, std_rmse: 0.00156, shock_rmse: 0.01589 },
    { model: 'LSTM', mode: 'active', lookback: 12, mean_rmse: 0.00912, std_rmse: 0.00134, shock_rmse: 0.01498 },
    { model: 'LSTM', mode: 'uniform', lookback: 12, mean_rmse: 0.00967, std_rmse: 0.00167, shock_rmse: 0.01612 },
    { model: 'GRU', mode: 'active', lookback: 12, mean_rmse: 0.00905, std_rmse: 0.00128, shock_rmse: 0.01478 },
    { model: 'GRU', mode: 'uniform', lookback: 12, mean_rmse: 0.00958, std_rmse: 0.00159, shock_rmse: 0.01601 },
    { model: 'Persistence Baseline', mode: '-', lookback: 1, mean_rmse: 0.01234, std_rmse: 0.00289, shock_rmse: 0.02876 },
    { model: 'Rolling Mean Baseline', mode: '-', lookback: 5, mean_rmse: 0.01087, std_rmse: 0.00234, shock_rmse: 0.02345 },
  ];
  
  const arbitrage_summary = {
    total_surfaces: 242,
    calendar_before: 3872,
    calendar_after: 0,
    butterfly_before: 1456,
    butterfly_after: 0,
    mean_max_iv_change: 0.00234,
    max_iv_change: 0.00892,
    arbitrage_free_count: 242,
  };
  
  return {
    models,
    summary_comparison: [],
    walk_forward,
    arbitrage_summary,
  };
}

function generateLearningCurve(model, mode) {
  resetSeed(model === 'transformer' ? 42 : model === 'lstm' ? 52 : 62);
  
  const rounds = [];
  const startRMSE = mode === 'active' ? 0.025 : 0.028;
  const endRMSE = mode === 'active' ? 0.0089 : 0.0095;
  
  for (let i = 0; i < 20; i++) {
    const progress = i / 19;
    const rmse = startRMSE + (endRMSE - startRMSE) * Math.pow(progress, 0.7);
    const noise = (seededRandom() - 0.5) * 0.001;
    
    rounds.push({
      round_idx: i + 1,
      train_rmse: rmse * 0.95 + noise,
      val_rmse: rmse + noise * 1.5,
      val_mae: rmse * 0.8,
      shock_rmse: rmse * 1.5 + noise * 2,
    });
  }
  
  return rounds;
}

// === Generate Demo Arbitrage Reports ===
export function generateArbitrageReports(symbol = 'NIFTY', limit = 50) {
  resetSeed(42);
  
  const reports = [];
  const startDate = new Date('2025-10-29');
  startDate.setDate(startDate.getDate() - limit);
  
  for (let i = 0; i < limit; i++) {
    const date = new Date(startDate);
    date.setDate(date.getDate() + i);
    
    // Skip weekends
    if (date.getDay() === 0 || date.getDay() === 6) continue;
    
    const calendarBefore = Math.floor(seededRandom() * 20);
    const butterflyBefore = Math.floor(seededRandom() * 10);
    const maxIVChange = seededRandom() * 0.01;
    
    reports.push({
      id: i + 1,
      timestamp: date.toISOString(),
      symbol,
      calendar_before: calendarBefore,
      calendar_after: 0,
      butterfly_before: butterflyBefore,
      butterfly_after: 0,
      max_iv_change: maxIVChange,
      is_arbitrage_free: true,
    });
  }
  
  return reports;
}

// === Demo Badge Component ===
export function DemoBadge() {
  return {
    text: DEMO_BADGE,
    className: 'bg-amber-100 border-amber-300 text-amber-800',
  };
}

// === Check if API data is valid ===
export function isValidSurfaceData(data) {
  return data && data.iv && Array.isArray(data.iv) && data.iv.length === 8 && data.iv[0]?.length === 15;
}

export function isValidChainData(data) {
  return data && data.quotes && Array.isArray(data.quotes) && data.quotes.length > 0;
}

export function isValidMetricsData(data) {
  return data && (data.walk_forward?.length > 0 || data.arbitrage_summary?.total_surfaces > 0);
}
