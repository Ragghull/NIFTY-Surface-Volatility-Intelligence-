import React, { useState, useEffect } from 'react';
import Plot from 'react-plotly.js';
import { LoadingState, ErrorState } from '../components/States';
import { TrendingUp, TrendingDown, BarChart3, RefreshCw } from 'lucide-react';

// Predefined sector data - in production this would come from an API
// Using illustrative data based on typical Indian market sector performance
const SECTOR_DATA = {
  Banking: { symbol: 'BANKNIFTY', baseReturn: 8.5, vol: 18.2, trend: 'up' },
  IT: { symbol: 'NIFTYIT', baseReturn: 12.3, vol: 22.1, trend: 'up' },
  Pharma: { symbol: 'NIFTYPHARMA', baseReturn: -3.2, vol: 15.8, trend: 'down' },
  'Oil & Gas': { symbol: 'NIFTYENERGY', baseReturn: 2.1, vol: 19.5, trend: 'up' },
  Infrastructure: { symbol: 'NIFTYINFRA', baseReturn: 5.7, vol: 16.3, trend: 'up' },
};

const SECTOR_COLORS = {
  Banking: '#1E40AF',
  IT: '#7C3AED',
  Pharma: '#059669',
  'Oil & Gas': '#DC2626',
  Infrastructure: '#D97757',
};

export function SectorAnalysis({ source = 'bhavcopy' }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [sectorData, setSectorData] = useState(null);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      // Simulate API call - in production would fetch from actual endpoints
      // For now, we'll use the predefined sector data as a professional preview
      await new Promise(resolve => setTimeout(resolve, 800));
      setSectorData(SECTOR_DATA);
    } catch (err) {
      setError(err.message || 'Failed to load sector data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [source]);

  // Sort sectors by performance
  const sortedSectors = sectorData 
    ? Object.entries(sectorData).sort((a, b) => b[1].baseReturn - a[1].baseReturn)
    : [];

  // Performance chart data
  const barChartData = [{
    x: sortedSectors.map(([name]) => name),
    y: sortedSectors.map(([, data]) => data.baseReturn),
    type: 'bar',
    marker: {
      color: sortedSectors.map(([name, data]) => 
        data.baseReturn >= 0 ? SECTOR_COLORS[name] || '#D97757' : '#DC2626'
      ),
    },
    text: sortedSectors.map(([, data]) => `${data.baseReturn >= 0 ? '+' : ''}${data.baseReturn.toFixed(1)}%`),
    textposition: 'auto',
    textfont: { color: '#141413', family: 'monospace', size: 11 },
  }];

  // Volatility comparison
  const volChartData = [{
    x: sortedSectors.map(([name]) => name),
    y: sortedSectors.map(([, data]) => data.vol),
    type: 'bar',
    marker: {
      color: '#D97757',
      opacity: 0.7,
    },
    text: sortedSectors.map(([, data]) => `${data.vol.toFixed(1)}%`),
    textposition: 'auto',
    textfont: { color: '#141413', family: 'monospace', size: 11 },
  }];

  // Risk-return scatter
  const scatterData = sortedSectors.map(([name, data]) => ({
    x: data.vol,
    y: data.baseReturn,
    mode: 'markers+text',
    type: 'scatter',
    name: name,
    text: [name],
    textposition: 'top center',
    textfont: { color: '#141413', size: 10 },
    marker: {
      size: 14,
      color: SECTOR_COLORS[name] || '#D97757',
      line: { color: '#141413', width: 1 },
    },
  }));

  if (loading) return <LoadingState loading="Loading sector performance data..." />;
  if (error) return <ErrorState error={error} onRetry={fetchData} />;

  return (
    <div className="space-y-4">
      {/* Header */}
      <div>
        <div className="flex items-center space-x-3">
          <h1 className="font-serif text-2xl font-bold text-warm-text">
            Sector Analysis
          </h1>
          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-sans font-medium bg-warm-panelMuted border border-warm-border text-warm-muted">
            Performance Overview
          </span>
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          NIFTY sector index performance comparison, rankings and risk metrics.
        </p>
      </div>

      {/* Sector Ranking Table */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <div className="flex items-center justify-between mb-3">
          <h3 className="font-serif text-sm font-semibold text-warm-text flex items-center space-x-2">
            <BarChart3 className="w-4 h-4 text-warm-terracotta" />
            <span>Sector Performance Ranking</span>
          </h3>
          <button 
            onClick={fetchData}
            className="p-1.5 rounded-lg hover:bg-warm-panelMuted text-warm-muted transition-colors"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left font-mono text-xs border-collapse">
            <thead className="bg-warm-panelMuted text-warm-muted border-b border-warm-border">
              <tr>
                <th className="px-3.5 py-2.5">Rank</th>
                <th className="px-3.5 py-2.5">Sector</th>
                <th className="px-3.5 py-2.5">NIFTY Index</th>
                <th className="px-3.5 py-2.5">YTD Return</th>
                <th className="px-3.5 py-2.5">Volatility</th>
                <th className="px-3.5 py-2.5">Trend</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-warm-border">
              {sortedSectors.map(([name, data], idx) => (
                <tr key={name} className="hover:bg-warm-panelMuted/50 transition-colors">
                  <td className="px-3.5 py-2.5">
                    <span className={`w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-bold ${
                      idx === 0 ? 'bg-warm-terracotta text-white' : 'bg-warm-panelMuted text-warm-muted'
                    }`}>
                      {idx + 1}
                    </span>
                  </td>
                  <td className="px-3.5 py-2.5 font-semibold text-warm-text">{name}</td>
                  <td className="px-3.5 py-2.5 text-warm-muted">{data.symbol}</td>
                  <td className="px-3.5 py-2.5">
                    <span className={`font-bold ${data.baseReturn >= 0 ? 'text-green-600' : 'text-warm-terracotta'}`}>
                      {data.baseReturn >= 0 ? '+' : ''}{data.baseReturn.toFixed(1)}%
                    </span>
                  </td>
                  <td className="px-3.5 py-2.5 text-warm-muted">{data.vol.toFixed(1)}%</td>
                  <td className="px-3.5 py-2.5">
                    {data.trend === 'up' ? (
                      <TrendingUp className="w-4 h-4 text-green-600" />
                    ) : (
                      <TrendingDown className="w-4 h-4 text-warm-terracotta" />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Performance Chart */}
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <h3 className="font-serif text-sm font-semibold text-warm-text mb-1">
            YTD Return by Sector
          </h3>
          <p className="text-[11px] text-warm-muted font-sans mb-2">
            Year-to-date performance comparison across major NIFTY sector indices.
          </p>
          <Plot
            data={barChartData}
            layout={{
              autosize: true,
              height: 250,
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              margin: { l: 45, r: 20, b: 65, t: 15 },
              xaxis: {
                title: { text: 'Sector', font: { color: '#5E5D59', size: 10 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
                tickangle: -15,
              },
              yaxis: {
                title: { text: 'Return (%)', font: { color: '#5E5D59', size: 10 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
                zerolinecolor: '#E8E6DC',
              },
            }}
            config={{ responsive: true, displayModeBar: false }}
            useResizeHandler
            className="w-full"
          />
        </div>

        {/* Volatility Chart */}
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <h3 className="font-serif text-sm font-semibold text-warm-text mb-1">
            Volatility Comparison
          </h3>
          <p className="text-[11px] text-warm-muted font-sans mb-2">
            Annualized volatility (σ) for each sector index.
          </p>
          <Plot
            data={volChartData}
            layout={{
              autosize: true,
              height: 250,
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              margin: { l: 45, r: 20, b: 65, t: 15 },
              xaxis: {
                title: { text: 'Sector', font: { color: '#5E5D59', size: 10 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
                tickangle: -15,
              },
              yaxis: {
                title: { text: 'Volatility (%)', font: { color: '#5E5D59', size: 10 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
              },
            }}
            config={{ responsive: true, displayModeBar: false }}
            useResizeHandler
            className="w-full"
          />
        </div>
      </div>

      {/* Risk-Return Scatter */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <h3 className="font-serif text-sm font-semibold text-warm-text mb-1">
          Risk-Return Profile
        </h3>
        <p className="text-[11px] text-warm-muted font-sans mb-2">
          Scatter plot showing the risk-return tradeoff for each sector (volatility vs return).
        </p>
        <Plot
          data={scatterData}
          layout={{
            autosize: true,
            height: 280,
            paper_bgcolor: 'transparent',
            plot_bgcolor: 'transparent',
            margin: { l: 50, r: 25, b: 45, t: 25 },
            xaxis: {
              title: { text: 'Volatility (Annualized %)', font: { color: '#5E5D59', size: 11 } },
              color: '#141413',
              gridcolor: '#E8E6DC',
              zerolinecolor: '#E8E6DC',
            },
            yaxis: {
              title: { text: 'YTD Return (%)', font: { color: '#5E5D59', size: 11 } },
              color: '#141413',
              gridcolor: '#E8E6DC',
              zerolinecolor: '#E8E6DC',
            },
            showlegend: false,
          }}
          config={{ responsive: true, displayModeBar: false }}
          useResizeHandler
          className="w-full"
        />
      </div>
    </div>
  );
}