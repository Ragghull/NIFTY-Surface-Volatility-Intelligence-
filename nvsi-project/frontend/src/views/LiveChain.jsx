import React, { useState, useEffect, useMemo } from 'react';
import { api, isUsingDemoData } from '../api';
import { LoadingState, EmptyState, ErrorState } from '../components/States';
import { DemoBadgeInline } from '../components/DemoBadge';
import { ArrowUpDown, Filter, ShieldAlert } from 'lucide-react';

export function LiveChain({ symbol, source = 'bhavcopy' }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // Filters & Sorting
  const [typeFilter, setTypeFilter] = useState('ALL'); // ALL, CALL, PUT
  const [sortField, setSortField] = useState('strike');
  const [sortAsc, setSortAsc] = useState(true);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getLatestChain(symbol, source);
      setData(res);
    } catch (err) {
      setError(err.message || 'Failed to load end-of-day option chain');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [symbol, source]);

  // Filtered and sorted quotes
  const quotes = useMemo(() => {
    if (!data?.quotes) return [];
    let list = [...data.quotes];

    if (typeFilter === 'CALL') {
      list = list.filter((q) => q.is_call);
    } else if (typeFilter === 'PUT') {
      list = list.filter((q) => !q.is_call);
    }

    list.sort((a, b) => {
      let va = a[sortField] ?? 0;
      let vb = b[sortField] ?? 0;
      if (typeof va === 'boolean') {
        va = va ? 1 : 0;
        vb = vb ? 1 : 0;
      }
      return sortAsc ? va - vb : vb - va;
    });

    return list;
  }, [data, typeFilter, sortField, sortAsc]);

  const handleSort = (field) => {
    if (sortField === field) {
      setSortAsc(!sortAsc);
    } else {
      setSortField(field);
      setSortAsc(true);
    }
  };

  if (loading) return <LoadingState message="Fetching latest end-of-day option chain quotes..." />;
  if (error) return <ErrorState error={error} onRetry={fetchData} />;
  if (!data || !data.quotes?.length) return <EmptyState message={`No option quotes found for ${symbol}`} onRetry={fetchData} />;

  const spot = data.spot_price;
  const isBhavcopy = source === 'bhavcopy';
  const dataDate = data.timestamp ? data.timestamp.slice(0, 10) : '—';

  return (
    <div className="space-y-4">
      {/* Title & Explanatory Caption */}
      <div>
        <div className="flex items-center space-x-3">
          <h1 className="font-serif text-2xl font-bold text-warm-text">
            Latest End-of-Day Chain
          </h1>
          {isUsingDemoData() ? (
            <DemoBadgeInline />
          ) : (
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-sans font-medium bg-warm-panelMuted border border-warm-border text-warm-muted">
              {isBhavcopy ? 'Source: NSE bhavcopy (real, end-of-day)' : 'Source: Synthetic generator'}
            </span>
          )}
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          Implied Volatility (IV) inverts Black-Scholes pricing. Delta measures directional sensitivity, Gamma convexity, Vega vol sensitivity, and Theta daily decay.
        </p>
      </div>

      {/* Top Header Summary Card */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 flex flex-wrap items-center justify-between gap-4 shadow-sm">
        <div className="flex items-center space-x-5">
          <div>
            <span className="text-[11px] font-mono uppercase text-warm-muted">Data Date</span>
            <div className="text-lg font-serif font-bold text-warm-text">
              {dataDate}
            </div>
          </div>
          <div className="border-l border-warm-border pl-5">
            <span className="text-[11px] font-mono uppercase text-warm-muted">Spot Close</span>
            <div className="text-lg font-mono font-bold text-warm-text">
              ₹{spot.toLocaleString(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}
            </div>
          </div>
          <div className="border-l border-warm-border pl-5 hidden md:block">
            <span className="text-[11px] font-mono uppercase text-warm-muted">Market Liquidity</span>
            <div className="text-xs text-warm-muted font-sans mt-0.5">
              Bid/Ask not available in end-of-day data
            </div>
          </div>
          {data.shock_flag && (
            <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-lg bg-warm-terracottaLight border border-warm-terracotta text-warm-terracottaDark text-xs font-mono font-bold">
              <ShieldAlert className="w-4 h-4 text-warm-terracotta" />
              <span>Regime Shock</span>
            </div>
          )}
        </div>

        {/* Filter controls */}
        <div className="flex items-center space-x-2">
          <div className="flex items-center space-x-1 bg-warm-panelMuted border border-warm-border rounded-lg p-1">
            <Filter className="w-3.5 h-3.5 text-warm-muted ml-1.5" />
            {['ALL', 'CALL', 'PUT'].map((opt) => (
              <button
                key={opt}
                onClick={() => setTypeFilter(opt)}
                className={`px-2.5 py-1 text-xs font-mono rounded font-medium transition-colors ${
                  typeFilter === opt
                    ? 'bg-warm-panel text-warm-text font-bold shadow-sm border border-warm-border'
                    : 'text-warm-muted hover:text-warm-text'
                }`}
              >
                {opt}
              </button>
            ))}
          </div>
          <span className="text-xs font-mono text-warm-muted">
            {quotes.length} / {data.quote_count} quotes
          </span>
        </div>
      </div>

      {/* Option Chain Table */}
      <div className="bg-warm-panel border border-warm-border rounded-xl overflow-hidden shadow-sm">
        <div className="overflow-x-auto max-h-[620px] overflow-y-auto">
          <table className="w-full text-left font-mono text-xs border-collapse">
            <thead className="bg-warm-panelMuted text-warm-muted sticky top-0 z-10 border-b border-warm-border">
              <tr>
                {[
                  { key: 'strike', label: 'Strike' },
                  { key: 'is_call', label: 'Type' },
                  { key: 'tte', label: 'TTE (Yrs)' },
                  { key: 'price', label: 'Price (₹)' },
                  { key: 'iv', label: 'Implied Vol' },
                  { key: 'delta', label: 'Delta (Δ)' },
                  { key: 'gamma', label: 'Gamma (Γ)' },
                  { key: 'vega', label: 'Vega (𝒱)' },
                  { key: 'theta', label: 'Theta (Θ)' },
                ].map((col) => (
                  <th
                    key={col.key}
                    onClick={() => handleSort(col.key)}
                    className="px-3.5 py-2.5 font-medium hover:text-warm-text cursor-pointer select-none transition-colors"
                  >
                    <div className="flex items-center space-x-1">
                      <span>{col.label}</span>
                      <ArrowUpDown className="w-3 h-3 opacity-40" />
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-warm-border">
              {quotes.map((q, idx) => {
                const isCall = q.is_call;
                const isITM = isCall ? spot > q.strike : q.strike > spot;

                return (
                  <tr
                    key={idx}
                    className={`hover:bg-warm-panelMuted/60 transition-colors ${
                      isITM ? 'bg-warm-bg/40' : ''
                    }`}
                  >
                    {/* Strike */}
                    <td className="px-3.5 py-2 font-semibold text-warm-text">
                      ₹{q.strike.toLocaleString()}
                    </td>

                    {/* Option Type */}
                    <td className="px-3.5 py-2">
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                          isCall
                            ? 'bg-warm-panel border border-warm-border text-warm-text'
                            : 'bg-warm-panelMuted border border-warm-border text-warm-muted'
                        }`}
                      >
                        {isCall ? 'CE (Call)' : 'PE (Put)'}
                      </span>
                      {isITM && (
                        <span className="ml-1.5 px-1 py-0.5 rounded text-[9px] font-mono border border-warm-border text-warm-muted">
                          ITM
                        </span>
                      )}
                    </td>

                    {/* TTE */}
                    <td className="px-3.5 py-2 text-warm-muted">{q.tte.toFixed(4)}</td>

                    {/* Price */}
                    <td className="px-3.5 py-2 font-medium text-warm-text">
                      ₹{q.price.toFixed(2)}
                    </td>

                    {/* Implied Vol */}
                    <td className="px-3.5 py-2 font-semibold text-warm-terracottaDark">
                      {q.iv ? `${(q.iv * 100).toFixed(2)}%` : '—'}
                    </td>

                    {/* Delta */}
                    <td className="px-3.5 py-2 text-warm-muted">
                      {q.delta !== null ? q.delta.toFixed(4) : '—'}
                    </td>

                    {/* Gamma */}
                    <td className="px-3.5 py-2 text-warm-muted">
                      {q.gamma !== null ? q.gamma.toFixed(6) : '—'}
                    </td>

                    {/* Vega */}
                    <td className="px-3.5 py-2 text-warm-muted">
                      {q.vega !== null ? q.vega.toFixed(3) : '—'}
                    </td>

                    {/* Theta */}
                    <td className="px-3.5 py-2 text-warm-muted">
                      {q.theta !== null ? q.theta.toFixed(2) : '—'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
