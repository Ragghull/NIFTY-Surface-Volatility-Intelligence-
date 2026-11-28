import React from 'react';
import { Activity, AlertTriangle } from 'lucide-react';
import { isUsingDemoData } from '../api';

export function Navbar({
  symbol,
  setSymbol,
  symbols = ['NIFTY', 'BANKNIFTY'],
  model,
  setModel,
  source = 'bhavcopy',
  setSource,
  isConnected,
  lastUpdated,
}) {
  const usingDemo = isUsingDemoData();

  return (
    <header className="h-14 border-b border-warm-border bg-warm-panel px-5 flex items-center justify-between sticky top-0 z-30 select-none">
      {/* Title & Brand */}
      <div className="flex items-center space-x-3">
        <div className="w-7 h-7 rounded-lg bg-warm-panelMuted border border-warm-border flex items-center justify-center text-warm-terracotta">
          <Activity className="w-4 h-4" />
        </div>
        <div className="flex items-baseline space-x-2">
          <span className="font-serif font-bold text-lg text-warm-text tracking-tight">
            NVSI
          </span>
          <span className="text-xs text-warm-muted font-sans hidden sm:inline">
            Neural Volatility Surface Forecaster
          </span>
        </div>
        
        {/* Demo Data Banner */}
        {usingDemo && (
          <span className="ml-3 px-2.5 py-0.5 rounded-full text-[10px] font-sans font-medium bg-amber-100 border border-amber-300 text-amber-800 flex items-center space-x-1">
            <AlertTriangle className="w-3 h-3" />
            <span>DEMO DATA</span>
          </span>
        )}
      </div>

      {/* Selectors and Controls */}
      <div className="flex items-center space-x-3">
        {/* Source Toggle */}
        <div className="flex items-center space-x-1.5 bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1">
          <span className="text-[11px] font-mono text-warm-muted uppercase">Source:</span>
          <select
            value={source}
            onChange={(e) => setSource?.(e.target.value)}
            className="bg-transparent text-xs font-mono font-medium text-warm-text focus:outline-none cursor-pointer"
          >
            <option value="bhavcopy">bhavcopy (real)</option>
            <option value="synthetic">synthetic</option>
          </select>
        </div>

        {/* Symbol Selector */}
        <div className="flex items-center space-x-1.5 bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1">
          <span className="text-[11px] font-mono text-warm-muted uppercase">Symbol:</span>
          <select
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            className="bg-transparent text-xs font-mono font-medium text-warm-text focus:outline-none cursor-pointer"
          >
            {symbols.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>

        {/* Model Selector */}
        <div className="flex items-center space-x-1.5 bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1">
          <span className="text-[11px] font-mono text-warm-muted uppercase">Model:</span>
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="bg-transparent text-xs font-mono font-medium text-warm-text focus:outline-none cursor-pointer"
          >
            <option value="transformer">Transformer</option>
            <option value="lstm">LSTM</option>
            <option value="gru">GRU</option>
          </select>
        </div>

        {/* Status Indicator */}
        <div className="flex items-center space-x-2 pl-2 border-l border-warm-border">
          <div
            className={`flex items-center space-x-1.5 text-xs font-mono px-2.5 py-1 rounded-full border ${
              isConnected
                ? 'bg-warm-panel border-warm-border text-warm-text'
                : 'bg-warm-terracottaLight border-warm-terracotta text-warm-terracottaDark'
            }`}
          >
            <span
              className={`w-2 h-2 rounded-full ${
                isConnected ? 'bg-warm-muted' : 'bg-warm-terracotta'
              }`}
            />
            <span className="text-[11px]">{isConnected ? 'ONLINE' : 'OFFLINE'}</span>
          </div>

          {lastUpdated && (
            <span className="text-[11px] font-mono text-warm-muted hidden md:inline">
              {new Date(lastUpdated).toLocaleTimeString()}
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
