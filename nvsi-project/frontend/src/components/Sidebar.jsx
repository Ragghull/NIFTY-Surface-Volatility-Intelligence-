import React from 'react';
import { NavLink } from 'react-router-dom';
import { Table2, Box, TrendingUp, BarChart3, ShieldCheck, Building2, Calculator } from 'lucide-react';

const navItems = [
  { path: '/chain', label: 'Latest End-of-Day Chain', icon: Table2, desc: 'Option Greeks & quotes' },
  { path: '/surface', label: '3D Surface', icon: Box, desc: 'Calibrated volatility mesh' },
  { path: '/forecast', label: 'Forecasts', icon: TrendingUp, desc: 'Slices & model predictions' },
  { path: '/metrics', label: 'Metrics', icon: BarChart3, desc: 'Walk-forward evaluation & repair' },
];

const analysisItems = [
  { path: '/sectors', label: 'Sector Analysis', icon: Building2, desc: 'Sector performance rankings' },
  { path: '/strategy', label: 'Strategy Lab', icon: Calculator, desc: 'Options payoff calculator' },
];

export function Sidebar() {
  return (
    <aside className="w-60 border-r border-warm-border bg-warm-panel flex flex-col justify-between p-3 select-none overflow-y-auto">
      <div className="space-y-1">
        <div className="px-3 py-2 text-[11px] font-mono uppercase tracking-wider text-warm-muted">
          Core Views
        </div>
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.path}
              to={item.path}
              className={({ isActive }) =>
                `flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs transition-all ${
                  isActive
                    ? 'bg-warm-terracottaLight text-warm-terracottaDark font-medium border border-warm-border'
                    : 'text-warm-muted hover:text-warm-text hover:bg-warm-panelMuted border border-transparent'
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0 text-warm-muted" />
              <div className="flex flex-col">
                <span className="font-medium text-warm-text">{item.label}</span>
                <span className="text-[10px] text-warm-muted font-sans">{item.desc}</span>
              </div>
            </NavLink>
          );
        })}

        <div className="px-3 py-2 mt-4 text-[11px] font-mono uppercase tracking-wider text-warm-muted">
          Analysis
        </div>
        {analysisItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.path}
              to={item.path}
              className={({ isActive }) =>
                `flex items-center space-x-3 px-3 py-2.5 rounded-lg text-xs transition-all ${
                  isActive
                    ? 'bg-warm-terracottaLight text-warm-terracottaDark font-medium border border-warm-border'
                    : 'text-warm-muted hover:text-warm-text hover:bg-warm-panelMuted border border-transparent'
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0 text-warm-muted" />
              <div className="flex flex-col">
                <span className="font-medium text-warm-text">{item.label}</span>
                <span className="text-[10px] text-warm-muted font-sans">{item.desc}</span>
              </div>
            </NavLink>
          );
        })}
      </div>

      {/* Info Badge */}
      <div className="border border-warm-border rounded-xl p-3 bg-warm-panelMuted text-xs text-warm-muted mt-4">
        <div className="flex items-center space-x-1.5 text-warm-text font-medium mb-1">
          <ShieldCheck className="w-3.5 h-3.5 text-warm-terracotta" />
          <span>Arbitrage Repair</span>
        </div>
        <p className="text-[11px] text-warm-muted leading-relaxed font-sans">
          Calendar (isotonic) and Butterfly (convex) projection active.
        </p>
      </div>
    </aside>
  );
}
