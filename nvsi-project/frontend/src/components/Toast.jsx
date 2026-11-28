import React, { useState, useEffect } from 'react';
import { AlertTriangle, X } from 'lucide-react';
import { registerErrorListener } from '../api';

export function Toast() {
  const [error, setError] = useState(null);

  useEffect(() => {
    registerErrorListener((msg) => {
      setError(msg);
      const timer = setTimeout(() => setError(null), 6000);
      return () => clearTimeout(timer);
    });
  }, []);

  if (!error) return null;

  return (
    <div className="fixed bottom-4 right-4 z-50 max-w-md bg-warm-panel border border-warm-border rounded-xl p-3 shadow-lg flex items-start space-x-3">
      <AlertTriangle className="w-5 h-5 text-warm-terracotta shrink-0 mt-0.5" />
      <div className="flex-1">
        <h4 className="text-xs font-semibold text-warm-text font-serif">API Notification</h4>
        <p className="text-xs text-warm-muted font-sans mt-0.5 break-words">{error}</p>
      </div>
      <button
        onClick={() => setError(null)}
        className="text-warm-muted hover:text-warm-text p-0.5 transition-colors"
      >
        <X className="w-4 h-4" />
      </button>
    </div>
  );
}
