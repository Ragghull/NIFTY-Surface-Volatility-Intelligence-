import React, { memo } from 'react';
import Plot from 'react-plotly.js';

/**
 * Memoized Plotly 3D Surface component styled for warm monochrome theme with Z-axis clipping at 50% IV.
 */
function PlotlySurfaceComponent({
  data,
  title = 'Implied Volatility Surface',
  uirevision = 'constant_camera',
  height = 560,
  zRange = [0, 0.5],
}) {
  return (
    <div className="w-full rounded-xl overflow-hidden bg-warm-panel border border-warm-border p-3 shadow-sm">
      <div className="flex items-center justify-between px-2 pt-1 pb-2">
        <h3 className="font-serif text-base font-semibold text-warm-text">
          {title}
        </h3>
        <span className="text-[11px] font-mono text-warm-muted bg-warm-panelMuted border border-warm-border px-2 py-0.5 rounded">
          axis clipped at 50% IV
        </span>
      </div>
      <Plot
        data={data}
        layout={{
          autosize: true,
          height: height,
          uirevision: uirevision,
          paper_bgcolor: 'transparent',
          plot_bgcolor: 'transparent',
          margin: { l: 20, r: 20, b: 20, t: 30 },
          scene: {
            xaxis: {
              title: { text: 'Log-Moneyness ln(K/F)', font: { color: '#5E5D59', size: 11 } },
              gridcolor: '#E8E6DC',
              color: '#141413',
              zerolinecolor: '#D97757',
            },
            yaxis: {
              title: { text: 'Expiry (Years)', font: { color: '#5E5D59', size: 11 } },
              gridcolor: '#E8E6DC',
              color: '#141413',
              zerolinecolor: '#5E5D59',
            },
            zaxis: {
              title: { text: 'Implied Volatility', font: { color: '#5E5D59', size: 11 } },
              range: zRange,
              gridcolor: '#E8E6DC',
              color: '#141413',
            },
            camera: {
              eye: { x: 1.6, y: -1.6, z: 1.2 },
            },
          },
        }}
        config={{
          responsive: true,
          displayModeBar: true,
          displaylogo: false,
          modeBarButtonsToRemove: ['toImage'],
        }}
        useResizeHandler
        className="w-full"
      />
    </div>
  );
}

export const PlotlySurface = memo(PlotlySurfaceComponent);
