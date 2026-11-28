import React, { useState, useEffect, useMemo } from 'react';
import Plot from 'react-plotly.js';
import { api, isUsingDemoData } from '../api';
import { LoadingState, EmptyState, ErrorState } from '../components/States';
import { DemoBadgeInline } from '../components/DemoBadge';
import { ShieldCheck, TrendingDown, GitCompare, Award } from 'lucide-react';

export function Metrics({ symbol, source = 'bhavcopy' }) {
  const [metricsData, setMetricsData] = useState(null);
  const [arbReports, setArbReports] = useState([]);
  const [selectedModel, setSelectedModel] = useState('transformer');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [mRes, aRes] = await Promise.all([
        api.getMetrics(symbol, source),
        api.getArbitrageReports(symbol, 50, source),
      ]);
      setMetricsData(mRes);
      setArbReports(aRes);
    } catch (err) {
      setError(err.message || 'Failed to load model metrics');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [symbol, source]);

  // Learning curve plot for selected model
  const learningCurveData = useMemo(() => {
    if (!metricsData?.models) return [];

    const activeKey = `${selectedModel}_active`;
    const uniformKey = `${selectedModel}_uniform`;

    const activeRounds = metricsData.models[activeKey] || [];
    const uniformRounds = metricsData.models[uniformKey] || [];

    const traces = [];

    if (activeRounds.length) {
      traces.push({
        x: activeRounds.map((r) => `R${r.round_idx}`),
        y: activeRounds.map((r) => r.val_rmse),
        type: 'scatter',
        mode: 'lines+markers',
        name: `${selectedModel.toUpperCase()} (Active)`,
        line: { color: '#D97757', width: 2.5 },
        marker: { size: 6, color: '#D97757' },
      });
    }

    if (uniformRounds.length) {
      traces.push({
        x: uniformRounds.map((r) => `R${r.round_idx}`),
        y: uniformRounds.map((r) => r.val_rmse),
        type: 'scatter',
        mode: 'lines+markers',
        name: `${selectedModel.toUpperCase()} (Uniform)`,
        line: { color: '#141413', width: 2, dash: 'dash' },
        marker: { size: 5, color: '#141413' },
      });
    }

    return traces;
  }, [metricsData, selectedModel]);

  if (loading) return <LoadingState message="Compiling model benchmarks and arbitrage reports..." />;
  if (error) return <ErrorState error={error} onRetry={loadData} />;

  const walkForward = metricsData?.walk_forward || [];
  const arbSummary = metricsData?.arbitrage_summary || null;

  return (
    <div className="space-y-6">
      {/* Title & Explanatory Caption */}
      <div>
        <div className="flex items-center space-x-3">
          <h1 className="font-serif text-2xl font-bold text-warm-text">
            Model Evaluation & Arbitrage Repair Metrics
          </h1>
          {isUsingDemoData() && <DemoBadgeInline />}
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          Rigorous walk-forward validation against naive persistence baselines, accompanied by dual-projection arbitrage repair diagnostics.
        </p>
      </div>

      {/* 1. Clear Arbitrage Repair Summary Panel */}
      {arbSummary && (
        <div className="bg-warm-panel border border-warm-border rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center space-x-2">
              <ShieldCheck className="w-5 h-5 text-warm-terracotta" />
              <h2 className="font-serif text-base font-semibold text-warm-text">
                Arbitrage Repair Summary ({source})
              </h2>
            </div>
            <span className="text-[11px] font-mono text-warm-muted bg-warm-panelMuted px-2 py-0.5 rounded border border-warm-border">
              {arbSummary.total_surfaces} Surfaces Evaluated
            </span>
          </div>
          <p className="text-xs text-warm-muted font-sans mb-4">
            Isotonic regression eliminates calendar spread arbitrage; convex projection repairs butterfly spread arbitrage with minimal IV adjustment.
          </p>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 font-mono">
            <div className="bg-warm-panelMuted border border-warm-border rounded-xl p-3">
              <div className="text-[11px] text-warm-muted uppercase font-sans">Calendar Violations</div>
              <div className="text-base font-bold text-warm-text mt-1">
                <span className="text-warm-muted line-through mr-1">{arbSummary.calendar_before}</span>
                <span className="text-warm-terracotta">→ {arbSummary.calendar_after}</span>
              </div>
              <div className="text-[10px] text-warm-muted font-sans mt-0.5">Repaired across all expiries</div>
            </div>

            <div className="bg-warm-panelMuted border border-warm-border rounded-xl p-3">
              <div className="text-[11px] text-warm-muted uppercase font-sans">Butterfly Violations</div>
              <div className="text-base font-bold text-warm-text mt-1">
                <span className="text-warm-muted line-through mr-1">{arbSummary.butterfly_before}</span>
                <span className="text-warm-terracotta">→ {arbSummary.butterfly_after}</span>
              </div>
              <div className="text-[10px] text-warm-muted font-sans mt-0.5">Convex smile enforced</div>
            </div>

            <div className="bg-warm-panelMuted border border-warm-border rounded-xl p-3">
              <div className="text-[11px] text-warm-muted uppercase font-sans">Mean Max IV Change</div>
              <div className="text-base font-bold text-warm-text mt-1">
                {(arbSummary.mean_max_iv_change * 100).toFixed(2)}%
              </div>
              <div className="text-[10px] text-warm-muted font-sans mt-0.5">Average surface shift</div>
            </div>

            <div className="bg-warm-panelMuted border border-warm-border rounded-xl p-3">
              <div className="text-[11px] text-warm-muted uppercase font-sans">Max IV Change</div>
              <div className="text-base font-bold text-warm-terracottaDark mt-1">
                {(arbSummary.max_iv_change * 100).toFixed(2)}%
              </div>
              <div className="text-[10px] text-warm-muted font-sans mt-0.5">Largest single-point repair</div>
            </div>
          </div>
        </div>
      )}

      {/* 2. Walk-Forward Results Table with Baselines */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-5 shadow-sm">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center space-x-2">
            <Award className="w-5 h-5 text-warm-terracotta" />
            <h2 className="font-serif text-base font-semibold text-warm-text">
              Walk-Forward Evaluation with Baselines ({source})
            </h2>
          </div>
          <span className="text-xs font-mono text-warm-muted">3 Expanding Folds · Zero Leakage</span>
        </div>
        <p className="text-xs text-warm-muted font-sans mb-3">
          Comparing neural architectures against naive persistence (t-1) and rolling-5 mean baselines on out-of-sample forward test folds.
        </p>

        {walkForward.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-xs border-collapse">
              <thead className="bg-warm-panelMuted text-warm-muted border-b border-warm-border">
                <tr>
                  <th className="px-3.5 py-2.5">Model / Architecture</th>
                  <th className="px-3.5 py-2.5">Mode</th>
                  <th className="px-3.5 py-2.5">Lookback</th>
                  <th className="px-3.5 py-2.5">Mean RMSE</th>
                  <th className="px-3.5 py-2.5">Std RMSE</th>
                  <th className="px-3.5 py-2.5">Shock Period RMSE</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-warm-border">
                {walkForward.map((row, idx) => {
                  const isBaseline = row.model.toLowerCase().includes('baseline');
                  return (
                    <tr
                      key={idx}
                      className={`hover:bg-warm-panelMuted/50 transition-colors ${
                        isBaseline ? 'bg-warm-panelMuted/30 font-semibold' : ''
                      }`}
                    >
                      <td className="px-3.5 py-2.5 text-warm-text flex items-center space-x-2">
                        <span
                          className={`w-2 h-2 rounded-full ${
                            isBaseline ? 'bg-warm-terracotta' : 'bg-warm-muted'
                          }`}
                        />
                        <span>{row.model}</span>
                      </td>
                      <td className="px-3.5 py-2.5 text-warm-muted">
                        <span className="px-2 py-0.5 rounded text-[10px] bg-warm-panelMuted border border-warm-border font-medium">
                          {row.mode}
                        </span>
                      </td>
                      <td className="px-3.5 py-2.5 text-warm-muted">{row.lookback} days</td>
                      <td className="px-3.5 py-2.5 font-bold text-warm-text">
                        {row.mean_rmse?.toFixed(5) ?? '—'}
                      </td>
                      <td className="px-3.5 py-2.5 text-warm-muted">
                        ±{row.std_rmse?.toFixed(5) ?? '—'}
                      </td>
                      <td className="px-3.5 py-2.5 text-warm-terracottaDark">
                        {row.shock_rmse ? row.shock_rmse.toFixed(5) : '—'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="py-6 text-center text-xs font-sans text-warm-muted">
            No walk-forward metrics loaded for {source}.
          </div>
        )}
      </div>

      {/* 3. Learning Curves (Active vs Uniform) */}
      {learningCurveData.length > 0 && (
        <div className="bg-warm-panel border border-warm-border rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center space-x-2">
              <TrendingDown className="w-4 h-4 text-warm-terracotta" />
              <h3 className="font-serif text-sm font-semibold text-warm-text">
                Active Learning Convergence (Val RMSE over Rounds)
              </h3>
            </div>
            <div className="flex items-center space-x-1.5 text-xs font-mono">
              <span className="text-warm-muted">Architecture:</span>
              <select
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                className="bg-warm-panelMuted border border-warm-border rounded px-2.5 py-0.5 text-warm-text font-medium"
              >
                <option value="transformer">Transformer</option>
                <option value="lstm">LSTM</option>
                <option value="gru">GRU</option>
              </select>
            </div>
          </div>
          <p className="text-[11px] text-warm-muted font-sans mb-2">
            Demonstrating step-budget efficiency with uncertainty-guided acquisition vs uniform sampling.
          </p>

          <Plot
            data={learningCurveData}
            layout={{
              autosize: true,
              height: 280,
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              margin: { l: 45, r: 20, b: 35, t: 15 },
              xaxis: {
                title: { text: 'Training Round', font: { color: '#5E5D59', size: 11 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
              },
              yaxis: {
                title: { text: 'Validation RMSE', font: { color: '#5E5D59', size: 11 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
              },
              legend: { font: { color: '#141413', size: 11 }, x: 0.6, y: 0.95 },
            }}
            config={{ responsive: true, displayModeBar: false }}
            useResizeHandler
            className="w-full"
          />
        </div>
      )}

      {/* 4. Individual Arbitrage Reports Table */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-5 shadow-sm">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center space-x-2">
            <GitCompare className="w-4 h-4 text-warm-muted" />
            <h3 className="font-serif text-sm font-semibold text-warm-text">
              Recent Arbitrage Repair Log
            </h3>
          </div>
          <span className="text-xs font-mono text-warm-muted">
            Latest {arbReports.length} snapshots
          </span>
        </div>
        <p className="text-[11px] text-warm-muted font-sans mb-3">
          Detailed breakdown of pre-repair arbitrage violations detected in raw data and eliminated by projection.
        </p>

        <div className="overflow-x-auto max-h-[280px] overflow-y-auto">
          <table className="w-full text-left font-mono text-xs border-collapse">
            <thead className="bg-warm-panelMuted text-warm-muted sticky top-0 border-b border-warm-border">
              <tr>
                <th className="px-3.5 py-2">Timestamp</th>
                <th className="px-3.5 py-2">Calendar (Before → After)</th>
                <th className="px-3.5 py-2">Butterfly (Before → After)</th>
                <th className="px-3.5 py-2">Max IV Adjustment</th>
                <th className="px-3.5 py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-warm-border">
              {arbReports.map((r) => (
                <tr key={r.id} className="hover:bg-warm-panelMuted/50 transition-colors">
                  <td className="px-3.5 py-2 text-warm-muted">
                    {r.timestamp?.slice(0, 10)}
                  </td>
                  <td className="px-3.5 py-2">
                    <span className="text-warm-muted">{r.calendar_before}</span>
                    <span className="text-warm-border mx-1">→</span>
                    <span className="text-warm-text font-bold">{r.calendar_after}</span>
                  </td>
                  <td className="px-3.5 py-2">
                    <span className="text-warm-muted">{r.butterfly_before}</span>
                    <span className="text-warm-border mx-1">→</span>
                    <span className="text-warm-text font-bold">{r.butterfly_after}</span>
                  </td>
                  <td className="px-3.5 py-2 text-warm-terracottaDark font-medium">
                    {(r.max_iv_change * 100).toFixed(2)}%
                  </td>
                  <td className="px-3.5 py-2">
                    {r.is_arbitrage_free ? (
                      <span className="px-2 py-0.5 rounded text-[10px] font-medium bg-warm-panelMuted border border-warm-border text-warm-text">
                        Arbitrage-Free
                      </span>
                    ) : (
                      <span className="px-2 py-0.5 rounded text-[10px] font-medium bg-warm-terracottaLight border border-warm-terracotta text-warm-terracottaDark">
                        Violations
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
