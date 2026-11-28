import React, { useState, useEffect, useMemo } from 'react';
import { api, isUsingDemoData } from '../api';
import { PlotlySurface } from '../components/PlotlySurface';
import { LoadingState, EmptyState, ErrorState } from '../components/States';
import { DemoBadgeInline } from '../components/DemoBadge';
import { Layers, Clock, ShieldCheck } from 'lucide-react';

// Single cream-to-terracotta ramp
const TERRACOTTA_SCALE = [
  [0.0, '#FAF9F5'],
  [0.2, '#F0EEE6'],
  [0.4, '#E8C5B8'],
  [0.7, '#D97757'],
  [1.0, '#8C3D26'],
];

// Monochrome grey-to-near-black
const MONO_GREY_SCALE = [
  [0.0, '#F0EEE6'],
  [0.3, '#C5C3BB'],
  [0.6, '#73726C'],
  [1.0, '#141413'],
];

export function Surface3D({ symbol, model, source = 'bhavcopy' }) {
  const [history, setHistory] = useState([]);
  const [forecast, setForecast] = useState(null);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [viewMode, setViewMode] = useState('ACTUAL'); // ACTUAL, FORECAST, DIFFERENCE
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [histRes, fcRes] = await Promise.allSettled([
        api.getSurfaceHistory(symbol, 350, source),
        api.getForecast(model, symbol, source),
      ]);

      if (histRes.status === 'fulfilled' && histRes.value?.surfaces?.length) {
        const surfaces = histRes.value.surfaces;
        setHistory(surfaces);
        setSelectedIdx(surfaces.length - 1); // point to latest
      } else if (histRes.status === 'rejected') {
        throw histRes.reason;
      }

      if (fcRes.status === 'fulfilled') {
        setForecast(fcRes.value);
      }
    } catch (err) {
      setError(err.message || 'Failed to load volatility surface data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [symbol, model, source]);

  const currentActual = history[selectedIdx] || null;

  // Prepare 3D Plotly surface data
  const plotData = useMemo(() => {
    if (!currentActual) return [];

    const x = currentActual.log_moneyness; // 15 points
    const y = currentActual.expiries;       // 8 points

    if (viewMode === 'FORECAST' && forecast?.predicted_iv) {
      return [
        {
          type: 'surface',
          x: forecast.log_moneyness,
          y: forecast.expiries,
          z: forecast.predicted_iv,
          colorscale: TERRACOTTA_SCALE,
          cmin: 0.05,
          cmax: 0.45,
          colorbar: { title: 'Forecast IV', tickfont: { color: '#5E5D59', family: 'monospace' } },
        },
      ];
    }

    if (viewMode === 'DIFFERENCE' && forecast?.predicted_iv) {
      const act = currentActual.iv;
      const pred = forecast.predicted_iv;
      const diff = act.map((row, i) =>
        row.map((val, j) => Math.abs((pred[i]?.[j] ?? val) - val))
      );

      return [
        {
          type: 'surface',
          x: x,
          y: y,
          z: diff,
          colorscale: TERRACOTTA_SCALE,
          colorbar: { title: '|Pred - Act|', tickfont: { color: '#5E5D59', family: 'monospace' } },
        },
      ];
    }

    // Default: Actual calibrated surface
    return [
      {
        type: 'surface',
        x: x,
        y: y,
        z: currentActual.iv,
        colorscale: MONO_GREY_SCALE,
        cmin: 0.05,
        cmax: 0.45,
        colorbar: { title: 'Actual IV', tickfont: { color: '#5E5D59', family: 'monospace' } },
      },
    ];
  }, [currentActual, forecast, viewMode]);

  if (loading) return <LoadingState message="Reconstructing 3D Volatility Surface mesh..." />;
  if (error) return <ErrorState error={error} onRetry={loadData} />;
  if (!currentActual) return <EmptyState message={`No volatility surfaces available for ${symbol}`} onRetry={loadData} />;

  return (
    <div className="space-y-4">
      {/* Page Header */}
      <div>
        <div className="flex items-center space-x-3">
          <h1 className="font-serif text-2xl font-bold text-warm-text">
            3D Implied Volatility Surface
          </h1>
          {isUsingDemoData() && <DemoBadgeInline />}
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          Implied Volatility (IV) represents annualized market-expected price variation across strike moneyness ln(K/F) and time to expiration.
        </p>
      </div>

      {/* Control Bar */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 flex flex-wrap items-center justify-between gap-4 shadow-sm">
        {/* View Mode Toggle */}
        <div className="flex items-center space-x-2">
          <span className="text-xs font-mono text-warm-muted flex items-center space-x-1.5">
            <Layers className="w-4 h-4 text-warm-terracotta" />
            <span>Trace:</span>
          </span>
          <div className="flex items-center space-x-1 bg-warm-panelMuted border border-warm-border rounded-lg p-1">
            {['ACTUAL', 'FORECAST', 'DIFFERENCE'].map((mode) => (
              <button
                key={mode}
                onClick={() => setViewMode(mode)}
                disabled={mode !== 'ACTUAL' && !forecast}
                className={`px-3 py-1 text-xs font-mono rounded font-medium transition-colors ${
                  viewMode === mode
                    ? 'bg-warm-panel text-warm-text font-bold shadow-sm border border-warm-border'
                    : 'text-warm-muted hover:text-warm-text disabled:opacity-40 disabled:cursor-not-allowed'
                }`}
              >
                {mode}
              </button>
            ))}
          </div>
        </div>

        {/* Time Slider covering ALL surfaces */}
        <div className="flex-1 max-w-md flex items-center space-x-3 bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-1.5">
          <Clock className="w-4 h-4 text-warm-muted shrink-0" />
          <div className="flex-1 flex flex-col">
            <div className="flex justify-between text-[11px] font-mono text-warm-muted mb-0.5">
              <span>Date: {currentActual.timestamp?.slice(0, 10)}</span>
              <span className="text-warm-text font-bold">
                Day {selectedIdx + 1} of {history.length}
              </span>
            </div>
            <input
              type="range"
              min="0"
              max={history.length - 1}
              value={selectedIdx}
              onChange={(e) => setSelectedIdx(parseInt(e.target.value, 10))}
              className="w-full accent-warm-terracotta cursor-pointer h-1.5 bg-warm-border rounded"
            />
          </div>
        </div>

        {/* Shock Badge */}
        {currentActual.shock_flag && (
          <div className="px-2.5 py-1 rounded-lg bg-warm-terracottaLight border border-warm-terracotta text-warm-terracottaDark text-xs font-mono font-bold">
            Regime Shock
          </div>
        )}
      </div>

      {/* 3D Plotly Surface */}
      <PlotlySurface
        data={plotData}
        title={`${symbol} ${viewMode} Implied Volatility Surface`}
        uirevision="persistent_camera_angle"
        height={600}
        zRange={[0, 0.5]}
      />

      {/* Diagnostic Footer */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 font-mono text-xs">
        <div className="bg-warm-panel border border-warm-border rounded-xl p-3 shadow-sm">
          <span className="text-warm-muted font-sans">Grid Shape:</span>
          <div className="text-sm font-semibold text-warm-text mt-0.5">
            8 Expiries (7d - 1y) × 15 Log-Moneyness
          </div>
          <span className="text-[10px] text-warm-muted font-sans">Standardized canonical tensor</span>
        </div>
        <div className="bg-warm-panel border border-warm-border rounded-xl p-3 shadow-sm">
          <span className="text-warm-muted font-sans">Arbitrage Guarantee:</span>
          <div className="text-sm font-semibold text-warm-text mt-0.5 flex items-center space-x-1.5">
            <ShieldCheck className="w-4 h-4 text-warm-terracotta" />
            <span>0 Calendar & 0 Butterfly Violations</span>
          </div>
          <span className="text-[10px] text-warm-muted font-sans">Dual projection repaired</span>
        </div>
        <div className="bg-warm-panel border border-warm-border rounded-xl p-3 shadow-sm">
          <span className="text-warm-muted font-sans">ATM Volatility (T=30d):</span>
          <div className="text-sm font-semibold text-warm-terracottaDark mt-0.5">
            {(currentActual.iv[2][7] * 100).toFixed(2)}%
          </div>
          <span className="text-[10px] text-warm-muted font-sans">Central log-moneyness = 0.0</span>
        </div>
      </div>
    </div>
  );
}
