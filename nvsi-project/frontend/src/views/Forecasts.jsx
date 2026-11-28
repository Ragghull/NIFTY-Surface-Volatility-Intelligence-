import React, { useState, useEffect, useMemo, useRef } from 'react';
import Plot from 'react-plotly.js';
import { api, isUsingDemoData, createForecastWebSocket } from '../api';
import { LoadingState, EmptyState, ErrorState } from '../components/States';
import { DemoBadgeInline } from '../components/DemoBadge';
import { Play, Pause, Radio, Cpu, Activity, Info } from 'lucide-react';

const TERRACOTTA_SCALE = [
  [0.0, '#FAF9F5'],
  [0.2, '#F0EEE6'],
  [0.4, '#E8C5B8'],
  [0.7, '#D97757'],
  [1.0, '#8C3D26'],
];

export function Forecasts({ symbol, model, source = 'bhavcopy' }) {
  const [actualSurface, setActualSurface] = useState(null);
  const [forecastSurface, setForecastSurface] = useState(null);
  const [strikeIdx, setStrikeIdx] = useState(7); // ATM default (0.0 log-moneyness)
  const [expiryIdx, setExpiryIdx] = useState(2); // 30d default
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // Real-time WebSocket streaming state
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamStatus, setStreamStatus] = useState('DISCONNECTED');
  const [streamStep, setStreamStep] = useState(0);
  const wsRef = useRef(null);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [act, fc] = await Promise.all([
        api.getLatestSurface(symbol, source),
        api.getForecast(model, symbol, source).catch(() => null),
      ]);
      setActualSurface(act);
      setForecastSurface(fc);
    } catch (err) {
      setError(err.message || 'Failed to fetch surface and forecast data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
    if (wsRef.current) {
      wsRef.current.close();
      setIsStreaming(false);
    }
  }, [symbol, model, source]);

  useEffect(() => {
    return () => {
      if (wsRef.current) wsRef.current.close();
    };
  }, []);

  const toggleStream = () => {
    if (isStreaming) {
      wsRef.current?.close();
      wsRef.current = null;
      setIsStreaming(false);
      setStreamStatus('STOPPED');
    } else {
      setIsStreaming(true);
      wsRef.current = createForecastWebSocket({
        symbol,
        model,
        onStatusChange: (status) => setStreamStatus(status),
        onMessage: (msg) => {
          setStreamStep(msg.step);
          setForecastSurface({
            symbol: msg.symbol,
            model_name: msg.model,
            horizon: '1h-stream',
            timestamp: msg.timestamp,
            expiries: msg.expiries,
            log_moneyness: msg.log_moneyness,
            predicted_iv: msg.iv,
          });
        },
      });
    }
  };

  // Term Structure Slice (Actual = dark grey line, Forecast = terracotta line)
  const termSliceData = useMemo(() => {
    if (!actualSurface) return [];
    const expiries = actualSurface.expiries;
    const actIV = actualSurface.iv.map((row) => row[strikeIdx]);

    const traces = [
      {
        x: expiries,
        y: actIV,
        type: 'scatter',
        mode: 'lines+markers',
        name: 'Actual Surface',
        line: { color: '#141413', width: 2.5 },
        marker: { size: 6, color: '#141413' },
      },
    ];

    if (forecastSurface?.predicted_iv) {
      const fcIV = forecastSurface.predicted_iv.map((row) => row[strikeIdx]);
      traces.push({
        x: expiries,
        y: fcIV,
        type: 'scatter',
        mode: 'lines+markers',
        name: `${model.toUpperCase()} Forecast`,
        line: { color: '#D97757', width: 2.5, dash: 'dash' },
        marker: { size: 6, color: '#D97757' },
      });
    }

    return traces;
  }, [actualSurface, forecastSurface, strikeIdx, model]);

  // Smile Slice (Actual = dark grey line, Forecast = terracotta line)
  const smileSliceData = useMemo(() => {
    if (!actualSurface) return [];
    const logM = actualSurface.log_moneyness;
    const actIV = actualSurface.iv[expiryIdx];

    const traces = [
      {
        x: logM,
        y: actIV,
        type: 'scatter',
        mode: 'lines+markers',
        name: 'Actual Smile',
        line: { color: '#141413', width: 2.5 },
        marker: { size: 6, color: '#141413' },
      },
    ];

    if (forecastSurface?.predicted_iv) {
      const fcIV = forecastSurface.predicted_iv[expiryIdx];
      traces.push({
        x: logM,
        y: fcIV,
        type: 'scatter',
        mode: 'lines+markers',
        name: `${model.toUpperCase()} Forecast`,
        line: { color: '#D97757', width: 2.5, dash: 'dash' },
        marker: { size: 6, color: '#D97757' },
      });
    }

    return traces;
  }, [actualSurface, forecastSurface, expiryIdx, model]);

  if (loading) return <LoadingState message="Computing term structure slices and neural predictions..." />;
  if (error) return <ErrorState error={error} onRetry={fetchData} />;
  if (!actualSurface) return <EmptyState message={`No surface data found for ${symbol}`} onRetry={fetchData} />;

  return (
    <div className="space-y-4">
      {/* Title & Explanatory Caption */}
      <div>
        <div className="flex items-center space-x-3">
          <h1 className="font-serif text-2xl font-bold text-warm-text">
            Volatility Forecasts & Slices
          </h1>
          {isUsingDemoData() && <DemoBadgeInline />}
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          Forward implied volatility predictions comparing deep sequence architectures against current calibrated surface slices.
        </p>
      </div>

      {/* Persistence Note Banner */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-3 flex items-start space-x-2.5 shadow-sm text-xs">
        <Info className="w-4 h-4 text-warm-terracotta shrink-0 mt-0.5" />
        <span className="text-warm-text font-sans">
          <strong>Forecast Note:</strong> Forecast overlap mainly reflects day-to-day persistence; see Metrics for baseline comparison.
        </span>
      </div>

      {/* Stream Controls Bar */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 flex flex-wrap items-center justify-between gap-4 shadow-sm">
        <div className="flex items-center space-x-3">
          <button
            onClick={toggleStream}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-mono font-medium flex items-center space-x-2 transition-all shadow-sm ${
              isStreaming
                ? 'bg-warm-panel text-warm-terracottaDark border border-warm-terracotta'
                : 'bg-warm-terracotta text-white hover:bg-warm-terracottaDark'
            }`}
          >
            {isStreaming ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
            <span>{isStreaming ? 'Stop Stream' : 'Stream Forecast (WS)'}</span>
          </button>

          {isStreaming && (
            <div className="flex items-center space-x-2 bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1 text-xs font-mono">
              <Radio className="w-3.5 h-3.5 text-warm-terracotta animate-pulse" />
              <span className="text-warm-muted">Status:</span>
              <span className="text-warm-text font-semibold">{streamStatus}</span>
              <span className="text-warm-muted ml-1">Step #{streamStep}</span>
            </div>
          )}
        </div>

        <div className="flex items-center space-x-3 text-xs font-mono text-warm-muted">
          <span className="flex items-center space-x-1.5">
            <Cpu className="w-4 h-4 text-warm-terracotta" />
            <span>Architecture:</span>
            <span className="text-warm-text font-semibold uppercase">{model}</span>
          </span>
          <span className="border-l border-warm-border pl-3">
            Horizon: <span className="text-warm-text font-semibold">1-Day / 1-Step</span>
          </span>
        </div>
      </div>

      {/* 2D Forecast Heatmap */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <div className="flex items-center justify-between mb-1">
          <h3 className="font-serif text-sm font-semibold text-warm-text flex items-center space-x-2">
            <Activity className="w-4 h-4 text-warm-terracotta" />
            <span>2D Implied Volatility Surface Heatmap</span>
          </h3>
          <span className="text-[11px] font-mono text-warm-muted">8 Expiries × 15 Log-Moneyness</span>
        </div>
        <p className="text-[11px] text-warm-muted font-sans mb-2">
          Visualizes implied volatility levels across the complete maturity spectrum and moneyness domain.
        </p>
        <Plot
          data={[
            {
              z: forecastSurface?.predicted_iv || actualSurface.iv,
              x: actualSurface.log_moneyness,
              y: actualSurface.expiries.map((e) => `${(e * 365).toFixed(0)}d`),
              type: 'heatmap',
              colorscale: TERRACOTTA_SCALE,
              colorbar: { title: 'IV', tickfont: { color: '#5E5D59', family: 'monospace' } },
            },
          ]}
          layout={{
            autosize: true,
            height: 270,
            paper_bgcolor: 'transparent',
            plot_bgcolor: 'transparent',
            margin: { l: 45, r: 25, b: 35, t: 15 },
            xaxis: {
              title: { text: 'Log-Moneyness ln(K/F)', font: { color: '#5E5D59', size: 11 } },
              color: '#141413',
              gridcolor: '#E8E6DC',
            },
            yaxis: {
              title: { text: 'Expiry', font: { color: '#5E5D59', size: 11 } },
              color: '#141413',
              gridcolor: '#E8E6DC',
            },
          }}
          config={{ responsive: true, displayModeBar: false }}
          useResizeHandler
          className="w-full"
        />
      </div>

      {/* Slices: Term Structure and Volatility Smile */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Term Structure Slice */}
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 flex flex-col shadow-sm">
          <div className="flex items-center justify-between mb-1">
            <h4 className="font-serif text-sm font-semibold text-warm-text">
              Term Structure Slice
            </h4>
            <div className="flex items-center space-x-1.5 text-xs font-mono">
              <span className="text-warm-muted">Moneyness:</span>
              <select
                value={strikeIdx}
                onChange={(e) => setStrikeIdx(parseInt(e.target.value, 10))}
                className="bg-warm-panelMuted border border-warm-border rounded px-2 py-0.5 text-warm-text font-medium"
              >
                {actualSurface.log_moneyness.map((k, i) => (
                  <option key={i} value={i}>
                    k = {k.toFixed(2)} {i === 7 ? '(ATM)' : ''}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <p className="text-[11px] text-warm-muted font-sans mb-2">
            Term structure shows how implied volatility varies with time to expiration at fixed strike moneyness.
          </p>
          <Plot
            data={termSliceData}
            layout={{
              autosize: true,
              height: 260,
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              margin: { l: 45, r: 20, b: 35, t: 15 },
              xaxis: {
                title: { text: 'Time to Expiry (Years)', font: { color: '#5E5D59', size: 11 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
              },
              yaxis: {
                title: { text: 'Implied Volatility', font: { color: '#5E5D59', size: 11 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
              },
              legend: { font: { color: '#141413', size: 10 }, x: 0.55, y: 0.95 },
            }}
            config={{ responsive: true, displayModeBar: false }}
            useResizeHandler
            className="w-full flex-1"
          />
        </div>

        {/* Volatility Smile Slice */}
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 flex flex-col shadow-sm">
          <div className="flex items-center justify-between mb-1">
            <h4 className="font-serif text-sm font-semibold text-warm-text">
              Volatility Smile Slice
            </h4>
            <div className="flex items-center space-x-1.5 text-xs font-mono">
              <span className="text-warm-muted">Expiry:</span>
              <select
                value={expiryIdx}
                onChange={(e) => setExpiryIdx(parseInt(e.target.value, 10))}
                className="bg-warm-panelMuted border border-warm-border rounded px-2 py-0.5 text-warm-text font-medium"
              >
                {actualSurface.expiries.map((exp, i) => (
                  <option key={i} value={i}>
                    {(exp * 365).toFixed(0)}d ({exp.toFixed(3)}y)
                  </option>
                ))}
              </select>
            </div>
          </div>
          <p className="text-[11px] text-warm-muted font-sans mb-2">
            Volatility smile shows implied volatility across moneyness ln(K/F) at a fixed expiration.
          </p>
          <Plot
            data={smileSliceData}
            layout={{
              autosize: true,
              height: 260,
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              margin: { l: 45, r: 20, b: 35, t: 15 },
              xaxis: {
                title: { text: 'Log-Moneyness ln(K/F)', font: { color: '#5E5D59', size: 11 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
              },
              yaxis: {
                title: { text: 'Implied Volatility', font: { color: '#5E5D59', size: 11 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
              },
              legend: { font: { color: '#141413', size: 10 }, x: 0.55, y: 0.95 },
            }}
            config={{ responsive: true, displayModeBar: false }}
            useResizeHandler
            className="w-full flex-1"
          />
        </div>
      </div>
    </div>
  );
}
