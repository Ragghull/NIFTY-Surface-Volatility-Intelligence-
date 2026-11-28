import React, { useState, useEffect, useMemo } from 'react';
import Plot from 'react-plotly.js';
import { api, isUsingDemoData } from '../api';
import { LoadingState, EmptyState, ErrorState } from '../components/States';
import { DemoBadgeInline } from '../components/DemoBadge';
import { TrendingUp, TrendingDown, Target, AlertTriangle, RefreshCw, Info } from 'lucide-react';

// Support/Resistance calculation using classical pivot-based method
function calculateSupportResistance(prices, lookback = 20) {
  const levels = [];
  const n = prices.length;
  
  if (n < lookback * 2) {
    return { support: [], resistance: [], breakout: null };
  }

  // Use local extrema detection
  const window = 5;
  for (let i = window; i < n - window; i++) {
    const isSupport = prices[i] === Math.min(...prices.slice(i - window, i + window + 1));
    const isResistance = prices[i] === Math.max(...prices.slice(i - window, i + window + 1));
    
    if (isSupport || isResistance) {
      levels.push({ price: prices[i], idx: i, type: isSupport ? 'support' : 'resistance' });
    }
  }

  // Cluster nearby levels
  const tolerance = 0.015; // 1.5% clustering tolerance
  const clustered = [];
  
  for (const level of levels) {
    const existing = clustered.find(c => 
      Math.abs(c.price - level.price) / c.price < tolerance
    );
    if (existing) {
      existing.count++;
      existing.prices.push(level.price);
      existing.price = existing.prices.reduce((a, b) => a + b, 0) / existing.prices.length;
    } else {
      clustered.push({ ...level, count: 1, prices: [level.price] });
    }
  }

  // Sort by strength (count)
  clustered.sort((a, b) => b.count - a.count);

  // Get top supports and resistances
  const support = clustered.filter(l => l.type === 'support').slice(0, 3).map(l => l.price);
  const resistance = clustered.filter(l => l.type === 'resistance').slice(0, 3).map(l => l.price);

  // Determine breakout status
  const currentPrice = prices[prices.length - 1];
  let breakout = null;
  
  if (resistance.length > 0 && currentPrice > resistance[0] * 1.005) {
    breakout = 'bullish';
  } else if (support.length > 0 && currentPrice < support[0] * 0.995) {
    breakout = 'bearish';
  } else if (resistance.length > 0 && currentPrice > resistance[0] * 0.98) {
    breakout = 'near_resistance';
  } else if (support.length > 0 && currentPrice < support[0] * 1.02) {
    breakout = 'near_support';
  }

  return { support, resistance, breakout };
}

export function SupportResistance({ symbol = 'NIFTY', source = 'bhavcopy' }) {
  const [surfaceHistory, setSurfaceHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const history = await api.getSurfaceHistory(symbol, 60, source);
      setSurfaceHistory(history.surfaces || []);
    } catch (err) {
      setError(err.message || 'Failed to load historical data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [symbol, source]);

  // Extract prices and calculate S/R levels
  const analysis = useMemo(() => {
    if (!surfaceHistory.length) return null;

    const prices = surfaceHistory
      .map(s => s.spot_price)
      .filter(p => p && typeof p === 'number' && p > 0)
      .reverse();

    if (prices.length < 20) return null;

    const currentPrice = prices[prices.length - 1];
    const { support, resistance, breakout } = calculateSupportResistance(prices, 20);
    
    const dates = surfaceHistory.map(s => s.timestamp ? s.timestamp.slice(0, 10) : '').filter(Boolean).reverse();

    return {
      prices,
      dates,
      currentPrice,
      support,
      resistance,
      breakout,
    };
  }, [surfaceHistory]);

  // Chart data with S/R lines
  const chartData = useMemo(() => {
    if (!analysis) return [];

    const traces = [
      // Price line
      {
        x: analysis.dates,
        y: analysis.prices,
        type: 'scatter',
        mode: 'lines',
        name: 'NIFTY Price',
        line: { color: '#141413', width: 2 },
      },
    ];

    // Support lines
    analysis.support.forEach((level, idx) => {
      traces.push({
        x: [analysis.dates[0], analysis.dates[analysis.dates.length - 1]],
        y: [level, level],
        type: 'scatter',
        mode: 'lines',
        name: `Support ${idx + 1}`,
        line: { color: '#059669', width: 1.5, dash: 'dash' },
        hoverinfo: 'y',
      });
    });

    // Resistance lines
    analysis.resistance.forEach((level, idx) => {
      traces.push({
        x: [analysis.dates[0], analysis.dates[analysis.dates.length - 1]],
        y: [level, level],
        type: 'scatter',
        mode: 'lines',
        name: `Resistance ${idx + 1}`,
        line: { color: '#DC2626', width: 1.5, dash: 'dash' },
        hoverinfo: 'y',
      });
    });

    return traces;
  }, [analysis]);

  if (loading) return <LoadingState message="Calculating support and resistance levels..." />;
  if (error) return <ErrorState error={error} onRetry={fetchData} />;
  if (!analysis) return <EmptyState message={`Insufficient historical data for ${symbol}`} onRetry={fetchData} />;

  const isBullish = analysis.breakout === 'bullish';
  const isBearish = analysis.breakout === 'bearish';

  return (
    <div className="space-y-4">
      {/* Header */}
      <div>
        <div className="flex items-center space-x-3">
          <h1 className="font-serif text-2xl font-bold text-warm-text">
            Support & Resistance
          </h1>
          {isUsingDemoData() ? (
            <DemoBadgeInline />
          ) : (
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-sans font-medium bg-warm-panelMuted border border-warm-border text-warm-muted">
              {symbol} Price Zones
            </span>
          )}
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          Classical support/resistance detection using local extrema clustering. Derived from available historical spot prices.
        </p>
      </div>

      {/* Breakout Status Alert */}
      {analysis.breakout && (
        <div className={`rounded-xl p-4 border flex items-center space-x-3 ${
          isBullish ? 'bg-green-50 border-green-200' : 
          isBearish ? 'bg-warm-terracottaLight border-warm-terracotta' :
          'bg-warm-panelMuted border-warm-border'
        }`}>
          {isBullish ? (
            <TrendingUp className="w-5 h-5 text-green-600" />
          ) : isBearish ? (
            <TrendingDown className="w-5 h-5 text-warm-terracotta" />
          ) : (
            <AlertTriangle className="w-5 h-5 text-warm-muted" />
          )}
          <div>
            <div className={`text-sm font-semibold ${
              isBullish ? 'text-green-700' : 
              isBearish ? 'text-warm-terracottaDark' : 'text-warm-text'
            }`}>
              {isBullish ? 'Bullish Breakout' : 
               isBearish ? 'Bearish Breakdown' : 'Near Key Level'}
            </div>
            <div className="text-xs text-warm-muted font-sans">
              {isBullish ? 'Price breaking above resistance - monitor for continued momentum' :
               isBearish ? 'Price breaking below support - watch for further decline' :
               analysis.breakout === 'near_resistance' ? 'Approaching resistance level - consolidation likely' :
               'Approaching support level - potential bounce expected'}
            </div>
          </div>
        </div>
      )}

      {/* Current Price & Levels */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {/* Current Price Card */}
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="text-[11px] font-mono uppercase text-warm-muted mb-1">Current Price</div>
          <div className="text-2xl font-bold font-mono text-warm-text">
            ₹{analysis.currentPrice.toLocaleString(undefined, { maximumFractionDigits: 0 })}
          </div>
          <div className="text-[10px] text-warm-muted mt-1">Latest from surface data</div>
        </div>

        {/* Support Levels */}
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="flex items-center space-x-1.5 text-[11px] font-mono uppercase text-warm-muted mb-2">
            <TrendingDown className="w-3.5 h-3.5 text-green-600" />
            <span>Support Zones</span>
          </div>
          <div className="space-y-1.5">
            {analysis.support.length > 0 ? (
              analysis.support.map((level, idx) => (
                <div key={idx} className="flex justify-between items-center">
                  <span className="font-mono text-green-600 font-semibold">
                    ₹{level.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                  </span>
                  <span className="text-[10px] text-warm-muted">
                    {idx === 0 ? 'Strongest' : `Zone ${idx + 1}`}
                  </span>
                </div>
              ))
            ) : (
              <span className="text-xs text-warm-muted">No clear support</span>
            )}
          </div>
        </div>

        {/* Resistance Levels */}
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="flex items-center space-x-1.5 text-[11px] font-mono uppercase text-warm-muted mb-2">
            <TrendingUp className="w-3.5 h-3.5 text-warm-terracotta" />
            <span>Resistance Zones</span>
          </div>
          <div className="space-y-1.5">
            {analysis.resistance.length > 0 ? (
              analysis.resistance.map((level, idx) => (
                <div key={idx} className="flex justify-between items-center">
                  <span className="font-mono text-warm-terracottaDark font-semibold">
                    ₹{level.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                  </span>
                  <span className="text-[10px] text-warm-muted">
                    {idx === 0 ? 'Strongest' : `Zone ${idx + 1}`}
                  </span>
                </div>
              ))
            ) : (
              <span className="text-xs text-warm-muted">No clear resistance</span>
            )}
          </div>
        </div>
      </div>

      {/* Distance to Levels */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <div className="flex items-center justify-between mb-3">
          <h3 className="font-serif text-sm font-semibold text-warm-text flex items-center space-x-2">
            <Target className="w-4 h-4 text-warm-terracotta" />
            <span>Distance to Key Levels</span>
          </h3>
          <button 
            onClick={fetchData}
            className="p-1.5 rounded-lg hover:bg-warm-panelMuted text-warm-muted transition-colors"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>

        <div className="grid grid-cols-2 gap-4">
          {/* Distance to Support */}
          <div className="space-y-2">
            {analysis.support.length > 0 && (
              <>
                <div className="flex justify-between text-xs">
                  <span className="text-warm-muted">Nearest Support</span>
                  <span className="font-mono text-green-600 font-semibold">
                    ₹{analysis.support[0].toLocaleString(undefined, { maximumFractionDigits: 0 })}
                  </span>
                </div>
                <div className="h-2 bg-warm-panelMuted rounded-full overflow-hidden">
                  <div 
                    className="h-full bg-green-500 rounded-full"
                    style={{ width: `${Math.min(100, ((analysis.currentPrice - analysis.support[0]) / analysis.currentPrice) * 100 * 5)}%` }}
                  />
                </div>
                <div className="text-[10px] text-warm-muted">
                  {((analysis.currentPrice - analysis.support[0]) / analysis.currentPrice * 100).toFixed(2)}% below current
                </div>
              </>
            )}
          </div>

          {/* Distance to Resistance */}
          <div className="space-y-2">
            {analysis.resistance.length > 0 && (
              <>
                <div className="flex justify-between text-xs">
                  <span className="text-warm-muted">Nearest Resistance</span>
                  <span className="font-mono text-warm-terracottaDark font-semibold">
                    ₹{analysis.resistance[0].toLocaleString(undefined, { maximumFractionDigits: 0 })}
                  </span>
                </div>
                <div className="h-2 bg-warm-panelMuted rounded-full overflow-hidden">
                  <div 
                    className="h-full bg-warm-terracotta rounded-full"
                    style={{ width: `${Math.min(100, ((analysis.resistance[0] - analysis.currentPrice) / analysis.currentPrice) * 100 * 5)}%` }}
                  />
                </div>
                <div className="text-[10px] text-warm-muted">
                  {((analysis.resistance[0] - analysis.currentPrice) / analysis.currentPrice * 100).toFixed(2)}% above current
                </div>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Price Chart with S/R */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <h3 className="font-serif text-sm font-semibold text-warm-text mb-1">
          Price Chart with Support & Resistance
        </h3>
        <p className="text-[11px] text-warm-muted font-sans mb-3">
          Dashed lines show key support (green) and resistance (terracotta) zones detected from price action.
        </p>
        <Plot
          data={chartData}
          layout={{
            autosize: true,
            height: 340,
            paper_bgcolor: 'transparent',
            plot_bgcolor: 'transparent',
            margin: { l: 55, r: 25, b: 45, t: 15 },
            xaxis: {
              title: { text: 'Date', font: { color: '#5E5D59', size: 11 } },
              color: '#141413',
              gridcolor: '#E8E6DC',
            },
            yaxis: {
              title: { text: 'Price (₹)', font: { color: '#5E5D59', size: 11 } },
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

      {/* Methodology Note */}
      <div className="bg-warm-panelMuted border border-warm-border rounded-lg p-3 text-xs text-warm-muted font-sans">
        <Info className="w-4 h-4 inline mr-1.5 -mt-0.5" />
        <strong>Methodology:</strong> Support and resistance levels are detected using local extrema 
        (price pivot highs/lows) over a {Math.min(60, analysis.dates.length)}-day lookback window. 
        Nearby levels are clustered within a 1.5% tolerance. Line strength is determined by the number of touches.
      </div>
    </div>
  );
}