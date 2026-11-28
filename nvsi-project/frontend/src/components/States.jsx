import React from 'react';
import { Loader2, Database, AlertCircle, RefreshCw } from 'lucide-react';

export function LoadingState({ message = 'Loading market data...' }) {
  return (
    <div className="flex flex-col items-center justify-center p-12 text-center text-warm-muted font-sans">
      <Loader2 className="w-7 h-7 text-warm-terracotta animate-spin mb-3" />
      <span className="text-sm font-medium text-warm-text">{message}</span>
      <span className="text-xs text-warm-muted mt-1">Communicating with NVSI backend</span>
    </div>
  );
}

export function EmptyState({ message = 'No data available', onRetry }) {
  return (
    <div className="flex flex-col items-center justify-center p-12 text-center border border-dashed border-warm-border rounded-xl bg-warm-panel">
      <Database className="w-9 h-9 text-warm-muted mb-3" />
      <h3 className="text-sm font-semibold text-warm-text font-serif">{message}</h3>
      <p className="text-xs text-warm-muted font-sans mt-1 max-w-sm">
        Ensure ingestion pipeline has populated surfaces for this ticker.
      </p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-4 px-3.5 py-1.5 rounded-lg bg-warm-panelMuted hover:bg-warm-border text-xs font-medium text-warm-text border border-warm-border flex items-center space-x-1.5 transition-colors"
        >
          <RefreshCw className="w-3.5 h-3.5 text-warm-muted" />
          <span>Refresh</span>
        </button>
      )}
    </div>
  );
}

export function ErrorState({ error = 'Failed to load data', onRetry }) {
  return (
    <div className="flex flex-col items-center justify-center p-10 text-center border border-warm-border rounded-xl bg-warm-panel shadow-sm">
      <AlertCircle className="w-8 h-8 text-warm-terracotta mb-2" />
      <h3 className="text-sm font-serif font-semibold text-warm-text">{error}</h3>
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-4 px-3.5 py-1.5 rounded-lg bg-warm-terracotta hover:bg-warm-terracottaDark text-xs font-medium text-white flex items-center space-x-1.5 transition-colors"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Retry Connection</span>
        </button>
      )}
    </div>
  );
}
