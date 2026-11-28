import React, { useState, useEffect, useMemo } from 'react';
import Plot from 'react-plotly.js';
import { api, isUsingDemoData } from '../api';
import { LoadingState, EmptyState, ErrorState } from '../components/States';
import { DemoBadgeInline } from '../components/DemoBadge';
import { TrendingUp, TrendingDown, Activity, Calendar, RefreshCw } from 'lucide-react';

export function MarketOverview({ symbol = 'NIFTY', source = 'bhavcopy' }) {
  const [surfaceHistory, setSurfaceHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const history = await api.getSurfaceHistory(symbol, 365, source);
      setSurfaceHistory(history.surfaces || []);
    } catch (err) {
      setError(err.message || 'Failed to load market data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [symbol, source]);

  // Calculate metrics from historical data
  const metrics = useMemo(() => {
    if (!surfaceHistory.length) return null;

    const prices = surfaceHistory
      .map(s => s.spot_price)
      .filter(p => p && typeof p === 'number' && p > 0);

    if (prices.length < 2) return null;

    const latest = prices[prices.length - 1];
    const yearAgo = prices[0];
    const week52High = Math.max(...prices);
    const week52Low = Math.min(...prices);
    
    // Calculate percentage change
    const pctChange = ((latest - yearAgo) / yearAgo) * 100;
    
    // Calculate momentum (20-day SMA comparison as proxy)
    const shortWindow = Math.min(20, Math.floor(prices.length / 2));
    const recentPrices = prices.slice(-shortWindow);
    const sma20 = recentPrices.reduce((a, b) => a + b, 0) / recentPrices.length;
    const momentum = ((latest - sma20) / sma20) * 100;

    // Calculate daily returns for volatility
    const returns = [];
    for (let i = 1; i < prices.length; i++) {
      returns.push((prices[i] - prices[i - 1]) / prices[i - 1]);
    }
    const volatility = returns.length > 0 
      ? Math.sqrt(returns.reduce((sum, r) => sum + r * r, 0) / returns.length) * Math.sqrt(252) * 100
      : 0;

    // Price history for chart
    const dates = surfaceHistory.map(s => s.timestamp ? s.timestamp.slice(0, 10) : '').filter(Boolean);

    return {
      latest,
      yearAgo,
      week52High,
      week52Low,
      pctChange,
      momentum,
      volatility,
      prices: prices.reverse(),
      dates: dates.reverse(),
    };
  }, [surfaceHistory]);

  // Price chart data
  const priceChartData = useMemo(() => {
    if (!metrics) return [];
    
    const trace1 = {
      x: metrics.dates,
      y: metrics.prices,
      type: 'scatter',
      mode: 'lines',
      name: 'NIFTY',
      line: { color: '#D97757', width: 2 },
      fill: 'tozeroy',
      fillcolor: 'rgba(217, 119, 87, 0.1)',
    };

    // 52-week high line
    const trace2 = {
      x: [metrics.dates[0], metrics.dates[metrics.dates.length - 1]],
      y: [metrics.week52High, metrics.week52High],
      type: 'scatter',
      mode: 'lines',
      name: '52W High',
      line: { color: '#5E5D59', width: 1, dash: 'dash' },
      hoverinfo: 'y',
    };

    // 52-week low line
    const trace3 = {
      x: [metrics.dates[0], metrics.dates[metrics.dates.length - 1]],
      y: [metrics.week52Low, metrics.week52Low],
      type: 'scatter',
      mode: 'lines',
      name: '52W Low',
      line: { color: '#5E5D59', width: 1, dash: 'dash' },
      hoverinfo: 'y',
    };

    return [trace1, trace2, trace3];
  }, [metrics]);

  if (loading) return <LoadingState message="Loading NIFTY historical data and computing metrics..." />;
  if (error) return <ErrorState error={error} onRetry={fetchData} />;
  if (!metrics) return <EmptyState message={`No historical price data available for ${symbol}`} onRetry={fetchData} />;

  const isPositive = metrics.pctChange >= 0;

  return (
    <div className="space-y-4">
      {/* Header */}
      <div>
        <div className="flex items-center space-x-3">
          <h1 className="font-serif text-2xl font-bold text-warm-text">
            Market Overview
          </h1>
          {isUsingDemoData() ? (
            <DemoBadgeInline />
          ) : (
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-sans font-medium bg-warm-panelMuted border border-warm-border text-warm-muted">
              NIFTY 50 Index
            </span>
          )}
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          Historical price analysis, 52-week metrics and momentum indicators derived from available surface spot prices.
        </p>
      </div>

      {/* Key Metrics Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="flex items-center space-x-1.5 text-[11px] font-mono uppercase text-warm-muted mb-1">
            <Activity className="w-3.5 h-3.5" />
            <span>Current</span>
          </div>
          <div className="text-xl font-bold font-mono text-warm-text">
            ₹{metrics.latest.toLocaleString(undefined, { maximumFractionDigits: 0 })}
          </div>
        </div>

        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="flex items-center space-x-1.5 text-[11px] font-mono uppercase text-warm-muted mb-1">
            {isPositive ? <TrendingUp className="w-3.5 h-3.5" /> : <TrendingDown className="w-3.5 h-3.5" />}
            <span>52W Change</span>
          </div>
          <div className={`text-xl font-bold font-mono ${isPositive ? 'text-green-600' : 'text-warm-terracotta'}`}>
            {isPositive ? '+' : ''}{metrics.pctChange.toFixed(2)}%
          </div>
        </div>

        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="flex items-center space-x-1.5 text-[11px] font-mono uppercase text-warm-muted mb-1">
            <TrendingUp className="w-3.5 h-3.5" />
            <span>52W High</span>
          </div>
          <div className="text-xl font-bold font-mono text-warm-text">
            ₹{metrics.week52High.toLocaleString(undefined, { maximumFractionDigits: 0 })}
          </div>
        </div>

        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="flex items-center space-x-1.5 text-[11px] font-mono uppercase text-warm-muted mb-1">
            <TrendingDown className="w-3.5 h-3.5" />
            <span>52W Low</span>
          </div>
          <div className="text-xl font-bold font-mono text-warm-text">
            ₹{metrics.week52Low.toLocaleString(undefined, { maximumFractionDigits: 0 })}
          </div>
        </div>
      </div>

      {/* Secondary Metrics */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <div className="flex items-center justify-between mb-3">
          <h3 className="font-serif text-sm font-semibold text-warm-text flex items-center space-x-2">
            <Calendar className="w-4 h-4 text-warm-terracotta" />
            <span>Momentum & Volatility</span>
          </h3>
          <button 
            onClick={fetchData}
            className="p-1.5 rounded-lg hover:bg-warm-panelMuted text-warm-muted transition-colors"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
        
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-warm-panelMuted border border-warm-border rounded-lg p-3">
            <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">20-Day Momentum</div>
            <div className={`text-lg font-bold font-mono ${metrics.momentum >= 0 ? 'text-green-600' : 'text-warm-terracotta'}`}>
              {metrics.momentum >= 0 ? '+' : ''}{metrics.momentum.toFixed(2)}%
            </div>
            <div className="text-[10px] text-warm-muted mt-0.5">vs 20-day SMA</div>
          </div>
          
          <div className="bg-warm-panelMuted border border-warm-border rounded-lg p-3">
            <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">Annualized Vol</div>
            <div className="text-lg font-bold font-mono text-warm-text">
              {metrics.volatility.toFixed(2)}%
            </div>
            <div className="text-[10px] text-warm-muted mt-0.5">Daily returns σ × √252</div>
          </div>
          
          <div className="bg-warm-panelMuted border border-warm-border rounded-lg p-3">
            <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">Range</div>
            <div className="text-lg font-bold font-mono text-warm-text">
              ₹{(metrics.week52High - metrics.week52Low).toLocaleString(undefined, { maximumFractionDigits: 0 })}
            </div>
            <div className="text-[10px] text-warm-muted mt-0.5">52-week trading range</div>
          </div>
          
          <div className="bg-warm-panelMuted border border-warm-border rounded-lg p-3">
            <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">Data Points</div>
            <div className="text-lg font-bold font-mono text-warm-text">
              {metrics.prices.length}
            </div>
            <div className="text-[10px] text-warm-muted mt-0.5">Trading days</div>
          </div>
        </div>
      </div>

      {/* Price Chart */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <h3 className="font-serif text-sm font-semibold text-warm-text mb-1">
          NIFTY 52-Week Price History
        </h3>
        <p className="text-[11px] text-warm-muted font-sans mb-3">
          Daily closing prices derived from available option surface data. Shaded area shows price movement.
        </p>
        
        <Plot
          data={priceChartData}
          layout={{
            autosize: true,
            height: 320,
            paper_bgcolor: 'transparent',
            plot_bgcolor: 'transparent',
            margin: { l: 55, r: 25, b: 45, t: 15 },
            xaxis: {
              title: { text: 'Date', font: { color: '#5E5D59', size: 11 } },
              color: '#141413',
              gridcolor: '#E8E6DC',
            },
            yaxis: {
              title: { text: 'NIFTY Price (₹)', font: { color: '#5E5D59', size: 11 } },
              color: '#141413',
              gridcolor: '#E8E6DC',
            },
            legend: { font: { color: '#141413', size: 10 }, x: 0.01, y: 0.99 },
            showlegend: true,
          }}
          config={{ responsive: true, displayModeBar: false }}
          useResizeHandler
          className="w-full"
        />
      </div>

      {/* Data Source Note */}
      <div className="bg-warm-panelMuted border border-warm-border rounded-lg p-3 text-xs text-warm-muted font-sans">
        <strong>Note:</strong> Price data derived from spot prices embedded in option surface snapshots. 
        Metrics are calculated from available historical surfaces. Gaps in data reflect periods without surface ingestion.
      </div>
    </div>
  );
}