import React, { useState, useEffect, useMemo } from 'react';
import Plot from 'react-plotly.js';
import { api, isUsingDemoData } from '../api';
import { LoadingState, EmptyState, ErrorState } from '../components/States';
import { DemoBadgeInline } from '../components/DemoBadge';
import { BarChart3, TrendingUp, TrendingDown, Activity, RefreshCw, Info, AlertTriangle } from 'lucide-react';

// Simple backtest engine for demonstration
function runBacktest(prices, signals, initialCapital = 100000, positionSize = 0.1) {
  if (!prices.length || !signals.length || prices.length !== signals.length) {
    return null;
  }

  let capital = initialCapital;
  let shares = 0;
  let equity = [initialCapital];
  const trades = [];
  let inPosition = false;

  for (let i = 1; i < prices.length; i++) {
    const signal = signals[i - 1];
    const price = prices[i];
    const prevPrice = prices[i - 1];

    // Simple signal: 1 = long, -1 = short, 0 = neutral
    if (signal === 1 && !inPosition) {
      // Buy
      const positionValue = capital * positionSize;
      shares = positionValue / price;
      capital -= positionValue;
      inPosition = true;
      trades.push({ type: 'BUY', price, idx: i, value: positionValue });
    } else if (signal === -1 && inPosition) {
      // Sell
      const positionValue = shares * price;
      capital += positionValue;
      trades.push({ type: 'SELL', price, idx: i, value: positionValue });
      shares = 0;
      inPosition = false;
    } else if (signal === 0 && inPosition) {
      // Exit on neutral
      const positionValue = shares * price;
      capital += positionValue;
      trades.push({ type: 'SELL', price, idx: i, value: positionValue });
      shares = 0;
      inPosition = false;
    }

    // Calculate equity
    const currentEquity = capital + (shares * price);
    equity.push(currentEquity);
  }

  // Close any open position
  if (inPosition) {
    const finalValue = shares * prices[prices.length - 1];
    capital += finalValue;
    trades.push({ type: 'CLOSE', price: prices[prices.length - 1], idx: prices.length - 1, value: finalValue });
  }

  const finalEquity = capital;
  const totalReturn = ((finalEquity - initialCapital) / initialCapital) * 100;
  
  // Calculate metrics
  const returns = [];
  for (let i = 1; i < equity.length; i++) {
    returns.push((equity[i] - equity[i - 1]) / equity[i - 1]);
  }

  const avgReturn = returns.length > 0 ? returns.reduce((a, b) => a + b, 0) / returns.length : 0;
  const stdReturn = returns.length > 0 
    ? Math.sqrt(returns.map(r => Math.pow(r - avgReturn, 2)).reduce((a, b) => a + b, 0) / returns.length)
    : 0;
  
  // Max drawdown
  let maxEquity = equity[0];
  let maxDrawdown = 0;
  for (const e of equity) {
    if (e > maxEquity) maxEquity = e;
    const drawdown = (maxEquity - e) / maxEquity;
    if (drawdown > maxDrawdown) maxDrawdown = drawdown;
  }

  // Win rate
  let wins = 0;
  let losses = 0;
  for (const t of trades) {
    if (t.type === 'SELL' || t.type === 'CLOSE') {
      const entryTrade = trades.find(tr => tr.idx < t.idx && (tr.type === 'BUY'));
      if (entryTrade) {
        if (t.price > entryTrade.price) wins++;
        else losses++;
      }
    }
  }
  const winRate = (wins + losses) > 0 ? (wins / (wins + losses)) * 100 : 0;

  return {
    equity,
    totalReturn,
    trades: trades.length,
    winRate,
    maxDrawdown: maxDrawdown * 100,
    sharpeRatio: stdReturn > 0 ? (avgReturn / stdReturn) * Math.sqrt(252) : 0,
    tradesList: trades,
  };
}

// Generate signals based on simple moving average crossover
function generateSignals(prices, shortWindow = 5, longWindow = 20) {
  if (prices.length < longWindow) return prices.map(() => 0);
  
  const signals = [];
  
  for (let i = 0; i < prices.length; i++) {
    if (i < longWindow) {
      signals.push(0);
      continue;
    }
    
    const shortMA = prices.slice(i - shortWindow, i).reduce((a, b) => a + b, 0) / shortWindow;
    const longMA = prices.slice(i - longWindow, i).reduce((a, b) => a + b, 0) / longWindow;
    
    if (shortMA > longMA) signals.push(1);
    else if (shortMA < longMA) signals.push(-1);
    else signals.push(0);
  }
  
  return signals;
}

export function BacktestingDashboard({ symbol = 'NIFTY', source = 'bhavcopy' }) {
  const [surfaceHistory, setSurfaceHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  
  // Backtest parameters
  const [params, setParams] = useState({
    initialCapital: 100000,
    positionSize: 0.1,
    shortWindow: 5,
    longWindow: 20,
    strategy: 'ma_crossover',
  });
  
  const [results, setResults] = useState(null);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const history = await api.getSurfaceHistory(symbol, 120, source);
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

  // Run backtest when parameters or data change
  useEffect(() => {
    if (!surfaceHistory.length) return;
    
    const prices = surfaceHistory
      .map(s => s.spot_price)
      .filter(p => p && typeof p === 'number' && p > 0)
      .reverse();

    if (prices.length < params.longWindow + 10) {
      setResults(null);
      return;
    }

    // Generate signals based on strategy
    let signals;
    if (params.strategy === 'ma_crossover') {
      signals = generateSignals(prices, params.shortWindow, params.longWindow);
    } else if (params.strategy === 'momentum') {
      signals = prices.map((p, i) => {
        if (i < 10) return 0;
        const change = (p - prices[i - 5]) / prices[i - 5];
        if (change > 0.02) return 1;
        if (change < -0.02) return -1;
        return 0;
      });
    } else {
      signals = prices.map(() => 0);
    }

    const backtestResults = runBacktest(
      prices, 
      signals, 
      params.initialCapital, 
      params.positionSize
    );
    
    setResults(backtestResults);
  }, [surfaceHistory, params]);

  // Chart data
  const chartData = useMemo(() => {
    if (!results?.equity || !surfaceHistory.length) return [];
    
    const dates = surfaceHistory
      .map(s => s.timestamp ? s.timestamp.slice(0, 10) : '')
      .filter(Boolean)
      .reverse()
      .slice(-results.equity.length);

    // Equity curve
    const equityTrace = {
      x: dates,
      y: results.equity,
      type: 'scatter',
      mode: 'lines',
      name: 'Strategy Equity',
      line: { color: '#D97757', width: 2 },
      fill: 'tozeroy',
      fillcolor: 'rgba(217, 119, 87, 0.1)',
    };

    // Initial capital line
    const baselineTrace = {
      x: [dates[0], dates[dates.length - 1]],
      y: [params.initialCapital, params.initialCapital],
      type: 'scatter',
      mode: 'lines',
      name: 'Initial Capital',
      line: { color: '#5E5D59', width: 1, dash: 'dash' },
    };

    return [equityTrace, baselineTrace];
  }, [results, surfaceHistory, params.initialCapital]);

  const handleParamChange = (field, value) => {
    setParams(prev => ({ ...prev, [field]: field === 'strategy' ? value : parseFloat(value) || 0 }));
  };

  if (loading) return <LoadingState message="Loading historical data for backtesting..." />;
  if (error) return <ErrorState error={error} onRetry={fetchData} />;
  if (!results) return <EmptyState message="Insufficient data for backtesting analysis" onRetry={fetchData} />;

  return (
    <div className="space-y-4">
      {/* Header */}
      <div>
        <div className="flex items-center space-x-3">
          <h1 className="font-serif text-2xl font-bold text-warm-text">
            Backtesting Dashboard
          </h1>
          {isUsingDemoData() ? (
            <DemoBadgeInline />
          ) : (
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-sans font-medium bg-warm-terracottaLight border border-warm-terracotta text-warm-terracottaDark">
              <Info className="w-3 h-3 inline mr-1" />
              Illustrative
            </span>
          )}
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          Strategy backtesting on historical spot prices from available surface data. Results are illustrative and require live data for verified performance.
        </p>
      </div>

      {/* Parameters */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <div className="flex items-center justify-between mb-3">
          <h3 className="font-serif text-sm font-semibold text-warm-text flex items-center space-x-2">
            <Activity className="w-4 h-4 text-warm-terracotta" />
            <span>Backtest Parameters</span>
          </h3>
          <button 
            onClick={fetchData}
            className="p-1.5 rounded-lg hover:bg-warm-panelMuted text-warm-muted transition-colors"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div>
            <label className="block text-[10px] font-mono uppercase text-warm-muted mb-1">Initial Capital (₹)</label>
            <input
              type="number"
              value={params.initialCapital}
              onChange={(e) => handleParamChange('initialCapital', e.target.value)}
              className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1.5 font-mono text-xs text-warm-text"
            />
          </div>
          
          <div>
            <label className="block text-[10px] font-mono uppercase text-warm-muted mb-1">Position Size (%)</label>
            <input
              type="number"
              value={params.positionSize * 100}
              onChange={(e) => handleParamChange('positionSize', parseFloat(e.target.value) / 100)}
              className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1.5 font-mono text-xs text-warm-text"
              max={100}
            />
          </div>
          
          <div>
            <label className="block text-[10px] font-mono uppercase text-warm-muted mb-1">Strategy</label>
            <select
              value={params.strategy}
              onChange={(e) => handleParamChange('strategy', e.target.value)}
              className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1.5 font-mono text-xs text-warm-text"
            >
              <option value="ma_crossover">MA Crossover</option>
              <option value="momentum">Momentum</option>
              <option value="passive">Passive (Hold)</option>
            </select>
          </div>
          
          <div>
            <label className="block text-[10px] font-mono uppercase text-warm-muted mb-1">Short MA Window</label>
            <input
              type="number"
              value={params.shortWindow}
              onChange={(e) => handleParamChange('shortWindow', e.target.value)}
              className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1.5 font-mono text-xs text-warm-text"
              min={1}
            />
          </div>
          
          <div>
            <label className="block text-[10px] font-mono uppercase text-warm-muted mb-1">Long MA Window</label>
            <input
              type="number"
              value={params.longWindow}
              onChange={(e) => handleParamChange('longWindow', e.target.value)}
              className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1.5 font-mono text-xs text-warm-text"
              min={1}
            />
          </div>
        </div>
      </div>

      {/* Performance Metrics */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <div className={`bg-warm-panel border rounded-xl p-4 shadow-sm ${
          results.totalReturn >= 0 ? 'border-green-200 bg-green-50' : 'border-warm-border'
        }`}>
          <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">Total Return</div>
          <div className={`text-xl font-bold font-mono ${results.totalReturn >= 0 ? 'text-green-600' : 'text-warm-terracotta'}`}>
            {results.totalReturn >= 0 ? '+' : ''}{results.totalReturn.toFixed(2)}%
          </div>
        </div>

        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">Win Rate</div>
          <div className="text-xl font-bold font-mono text-warm-text">
            {results.winRate.toFixed(1)}%
          </div>
        </div>

        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">Total Trades</div>
          <div className="text-xl font-bold font-mono text-warm-text">
            {results.trades}
          </div>
        </div>

        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">Max Drawdown</div>
          <div className="text-xl font-bold font-mono text-warm-terracotta">
            -{results.maxDrawdown.toFixed(2)}%
          </div>
        </div>

        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">Sharpe Ratio</div>
          <div className="text-xl font-bold font-mono text-warm-text">
            {results.sharpeRatio.toFixed(2)}
          </div>
        </div>
      </div>

      {/* Equity Curve Chart */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <h3 className="font-serif text-sm font-semibold text-warm-text mb-1">
          Strategy Equity Curve
        </h3>
        <p className="text-[11px] text-warm-muted font-sans mb-3">
          Portfolio value over time based on backtested strategy signals. Dashed line shows initial capital baseline.
        </p>
        
        <Plot
          data={chartData}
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
              title: { text: 'Portfolio Value (₹)', font: { color: '#5E5D59', size: 11 } },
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

      {/* Trade Log */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <div className="flex items-center justify-between mb-3">
          <h3 className="font-serif text-sm font-semibold text-warm-text flex items-center space-x-2">
            <BarChart3 className="w-4 h-4 text-warm-muted" />
            <span>Recent Trades</span>
          </h3>
          <span className="text-xs font-mono text-warm-muted">
            {results.tradesList.length} total trades
          </span>
        </div>

        <div className="overflow-x-auto max-h-[200px] overflow-y-auto">
          <table className="w-full text-left font-mono text-xs border-collapse">
            <thead className="bg-warm-panelMuted text-warm-muted sticky top-0 border-b border-warm-border">
              <tr>
                <th className="px-3 py-2">#</th>
                <th className="px-3 py-2">Type</th>
                <th className="px-3 py-2">Price (₹)</th>
                <th className="px-3 py-2">Value (₹)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-warm-border">
              {results.tradesList.slice(-20).reverse().map((trade, idx) => (
                <tr key={idx} className="hover:bg-warm-panelMuted/50">
                  <td className="px-3 py-1.5 text-warm-muted">{results.tradesList.length - idx}</td>
                  <td className="px-3 py-1.5">
                    <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                      trade.type === 'BUY' ? 'bg-green-100 text-green-700' :
                      trade.type === 'SELL' ? 'bg-warm-terracottaLight text-warm-terracottaDark' :
                      'bg-warm-panelMuted text-warm-muted'
                    }`}>
                      {trade.type}
                    </span>
                  </td>
                  <td className="px-3 py-1.5 text-warm-text">{trade.price.toFixed(0)}</td>
                  <td className="px-3 py-1.5 text-warm-muted">{trade.value.toFixed(0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Disclaimer */}
      <div className="bg-warm-terracottaLight border border-warm-terracotta rounded-lg p-3 text-xs text-warm-terracottaDark font-sans">
        <AlertTriangle className="w-4 h-4 inline mr-1.5 -mt-0.5" />
        <strong>Backtest Disclaimer:</strong> Past performance does not guarantee future results. 
        This backtest uses limited historical data from option surface spot prices and simple signal generation. 
        Real trading involves slippage, commission, liquidity constraints, and market impact not modeled here.
        Not investment advice.
      </div>
    </div>
  );
}