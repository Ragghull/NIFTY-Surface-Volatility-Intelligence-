/**
 * Demo Badge Component
 * 
 * Displays a visible but unobtrusive badge marking simulated content.
 * This is shown when the application is using demo data fallback.
 */

import React from 'react';
import { AlertTriangle } from 'lucide-react';
import { isUsingDemoData } from '../api';

export function DemoBadgeInline() {
  if (!isUsingDemoData()) return null;
  
  return (
    <span className="px-2.5 py-0.5 rounded-full text-[11px] font-sans font-medium bg-amber-100 border border-amber-300 text-amber-800 flex items-center space-x-1">
      <AlertTriangle className="w-3 h-3" />
      <span>DEMO DATA — SIMULATED, NOT LIVE MARKET DATA</span>
    </span>
  );
}

export function DemoBanner() {
  if (!isUsingDemoData()) return null;
  
  return (
    <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-800 font-sans flex items-center space-x-2">
      <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
      <span>
        <strong>DEMO DATA:</strong> Displaying simulated data for demonstration purposes. 
        This is NOT live market data. Connect to a running backend with real data for production use.
      </span>
    </div>
  );
}
