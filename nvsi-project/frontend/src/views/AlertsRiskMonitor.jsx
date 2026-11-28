import React, { useState, useEffect, useMemo } from 'react';
import Plot from 'react-plotly.js';
import { api, isUsingDemoData } from '../api';
import { LoadingState, EmptyState, ErrorState } from '../components/States';
import { DemoBadgeInline } from '../components/DemoBadge';
import { Bell, AlertTriangle, TrendingUp, TrendingDown, Target, Calendar, Clock, RefreshCw, Info, X, CheckCircle, XCircle } from 'lucide-react';

// Alert types and their configurations
const ALERT_TYPES = {
  iv_spike: { label: 'IV Spike', description: 'IV change exceeds threshold', icon: TrendingUp },
  price_level: { label: 'Price Level', description: 'Price crosses a level', icon: Target },
  expiry_reminder: { label: 'Expiry Reminder', description: 'Days to expiry threshold', icon: Calendar },
  volatility_regime: { label: 'Vol Regime', description: 'Volatility regime change', icon: AlertTriangle },
};

// Local storage for demo alerts (in production would be backend-managed)
function getStoredAlerts() {
  try {
    const stored = localStorage.getItem('nvsi_alerts');
    return stored ? JSON.parse(stored) : [];
  } catch {
    return [];
  }
}

function saveAlerts(alerts) {
  localStorage.setItem('nvsi_alerts', JSON.stringify(alerts));
}

export function AlertsRiskMonitor({ symbol = 'NIFTY', source = 'bhavcopy' }) {
  const [surfaceHistory, setSurfaceHistory] = useState([]);
  const [latestChain, setLatestChain] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  
  // Alert management
  const [alerts, setAlerts] = useState(getStoredAlerts);
  const [activeAlerts, setActiveAlerts] = useState([]);
  const [alertHistory, setAlertHistory] = useState([]);
  
  // New alert form
  const [showAlertForm, setShowAlertForm] = useState(false);
  const [newAlert, setNewAlert] = useState({
    type: 'iv_spike',
    condition: 'above',
    value: 5,
    enabled: true,
  });

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [history, chain] = await Promise.all([
        api.getSurfaceHistory(symbol, 30, source),
        api.getLatestChain(symbol, source).catch(() => null),
      ]);
      setSurfaceHistory(history.surfaces || []);
      setLatestChain(chain);
    } catch (err) {
      setError(err.message || 'Failed to load market data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [symbol, source]);

  // Check alerts against current data
  useEffect(() => {
    if (!surfaceHistory.length) return;
    
    const triggeredAlerts = [];
    const historyEntries = [];
    
    // Get recent IV changes
    const recentSurfaces = surfaceHistory.slice(0, 5).reverse();
    if (recentSurfaces.length >= 2) {
      const currentIV = recentSurfaces[recentSurfaces.length - 1]?.iv;
      const prevIV = recentSurfaces[recentSurfaces.length - 2]?.iv;
      
      if (currentIV && prevIV) {
        const avgCurrentIV = currentIV.flat().reduce((a, b) => a + b, 0) / (currentIV.length * currentIV[0].length);
        const avgPrevIV = prevIV.flat().reduce((a, b) => a + b, 0) / (prevIV.length * prevIV[0].length);
        const ivChange = ((avgCurrentIV - avgPrevIV) / avgPrevIV) * 100;
        
        // Check IV spike alerts
        alerts.filter(a => a.type === 'iv_spike' && a.enabled).forEach(alert => {
          const isTriggered = alert.condition === 'above' ? ivChange > alert.value : ivChange < -alert.value;
          if (isTriggered) {
            triggeredAlerts.push({
              ...alert,
              triggeredAt: new Date().toISOString(),
              value: ivChange.toFixed(2),
            });
            historyEntries.push({
              alertId: alert.id,
              type: alert.type,
              triggeredAt: new Date().toISOString(),
              message: `IV ${alert.condition === 'above' ? 'spiked' : 'dropped'} by ${ivChange.toFixed(2)}%`,
              acknowledged: false,
            });
          }
        });
      }
    }
    
    // Check price level alerts
    if (latestChain?.spot_price) {
      alerts.filter(a => a.type === 'price_level' && a.enabled).forEach(alert => {
        const price = latestChain.spot_price;
        const isTriggered = alert.condition === 'above' 
          ? price > alert.value 
          : price < alert.value;
        
        if (isTriggered) {
          triggeredAlerts.push({
            ...alert,
            triggeredAt: new Date().toISOString(),
            value: price,
          });
          historyEntries.push({
            alertId: alert.id,
            type: alert.type,
            triggeredAt: new Date().toISOString(),
            message: `Price ${alert.condition === 'above' ? 'above' : 'below'} ₹${alert.value}`,
            acknowledged: false,
          });
        }
      });
    }
    
    setActiveAlerts(triggeredAlerts);
    setAlertHistory(prev => [...historyEntries, ...prev].slice(0, 50));
  }, [surfaceHistory, latestChain, alerts]);

  // Add new alert
  const handleAddAlert = () => {
    const alert = {
      ...newAlert,
      id: Date.now(),
      symbol,
      createdAt: new Date().toISOString(),
    };
    const updated = [...alerts, alert];
    setAlerts(updated);
    saveAlerts(updated);
    setShowAlertForm(false);
    setNewAlert({ type: 'iv_spike', condition: 'above', value: 5, enabled: true });
  };

  // Delete alert
  const handleDeleteAlert = (id) => {
    const updated = alerts.filter(a => a.id !== id);
    setAlerts(updated);
    saveAlerts(updated);
  };

  // Toggle alert enabled
  const handleToggleAlert = (id) => {
    const updated = alerts.map(a => a.id === id ? { ...a, enabled: !a.enabled } : a);
    setAlerts(updated);
    saveAlerts(updated);
  };

  // Acknowledge alert in history
  const handleAcknowledge = (idx) => {
    setAlertHistory(prev => prev.map((h, i) => 
      i === idx ? { ...h, acknowledged: true } : h
    ));
  };

  // IV volatility chart
  const ivChartData = useMemo(() => {
    if (!surfaceHistory.length) return [];
    
    const dates = surfaceHistory.map(s => s.timestamp?.slice(0, 10)).filter(Boolean).reverse();
    const avgIVs = surfaceHistory.map(s => {
      const iv = s.iv;
      if (!iv) return null;
      return iv.flat().reduce((a, b) => a + b, 0) / (iv.length * iv[0].length);
    }).filter(Boolean).reverse();

    return [{
      x: dates,
      y: avgIVs.map(iv => iv * 100),
      type: 'scatter',
      mode: 'lines+markers',
      name: 'Avg IV %',
      line: { color: '#D97757', width: 2 },
      marker: { size: 5, color: '#D97757' },
    }];
  }, [surfaceHistory]);

  if (loading) return <LoadingState message="Loading market data for risk monitoring..." />;
  if (error) return <ErrorState error={error} onRetry={fetchData} />;

  const unacknowledgedCount = alertHistory.filter(h => !h.acknowledged).length;

  return (
    <div className="space-y-4">
      {/* Header */}
      <div>
        <div className="flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <h1 className="font-serif text-2xl font-bold text-warm-text">
              Alerts & Risk Monitor
            </h1>
            {isUsingDemoData() ? (
              <DemoBadgeInline />
            ) : (
              unacknowledgedCount > 0 && (
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-sans font-medium bg-warm-terracotta text-white">
                  {unacknowledgedCount} new
                </span>
              )
            )}
          </div>
          <button
            onClick={() => setShowAlertForm(!showAlertForm)}
            className="px-3.5 py-1.5 rounded-lg bg-warm-terracotta hover:bg-warm-terracottaDark text-xs font-medium text-white flex items-center space-x-1.5 transition-colors"
          >
            <Bell className="w-3.5 h-3.5" />
            <span>Create Alert</span>
          </button>
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          Monitor IV changes, price levels and set alerts. Real-time notifications require backend integration.
        </p>
      </div>

      {/* Active Alerts Panel */}
      {activeAlerts.length > 0 && (
        <div className="bg-warm-terracottaLight border border-warm-terracotta rounded-xl p-4">
          <div className="flex items-center space-x-2 mb-3">
            <Bell className="w-4 h-4 text-warm-terracotta" />
            <h3 className="font-serif text-sm font-semibold text-warm-terracottaDark">
              Active Alerts ({activeAlerts.length})
            </h3>
          </div>
          <div className="space-y-2">
            {activeAlerts.map((alert, idx) => (
              <div key={idx} className="bg-warm-panel border border-warm-terracotta rounded-lg p-3 flex items-center justify-between">
                <div className="flex items-center space-x-2">
                  {ALERT_TYPES[alert.type]?.icon && (
                    React.createElement(ALERT_TYPES[alert.type].icon, { className: 'w-4 h-4 text-warm-terracotta' })
                  )}
                  <div>
                    <div className="text-sm font-medium text-warm-text">
                      {ALERT_TYPES[alert.type]?.label}: {alert.condition} {alert.value}%
                    </div>
                    <div className="text-xs text-warm-muted">
                      Triggered at {new Date(alert.triggeredAt).toLocaleTimeString()}
                    </div>
                  </div>
                </div>
                <button
                  onClick={() => handleAcknowledge(idx)}
                  className="px-2 py-1 rounded text-xs font-medium bg-warm-panelMuted hover:bg-warm-border text-warm-text"
                >
                  Acknowledge
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Create Alert Form */}
      {showAlertForm && (
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-serif text-sm font-semibold text-warm-text">Create New Alert</h3>
            <button onClick={() => setShowAlertForm(false)} className="text-warm-muted hover:text-warm-text">
              <X className="w-4 h-4" />
            </button>
          </div>
          
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div>
              <label className="block text-[10px] font-mono uppercase text-warm-muted mb-1">Alert Type</label>
              <select
                value={newAlert.type}
                onChange={(e) => setNewAlert(prev => ({ ...prev, type: e.target.value }))}
                className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1.5 font-mono text-xs text-warm-text"
              >
                {Object.entries(ALERT_TYPES).map(([key, val]) => (
                  <option key={key} value={key}>{val.label}</option>
                ))}
              </select>
            </div>
            
            <div>
              <label className="block text-[10px] font-mono uppercase text-warm-muted mb-1">Condition</label>
              <select
                value={newAlert.condition}
                onChange={(e) => setNewAlert(prev => ({ ...prev, condition: e.target.value }))}
                className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1.5 font-mono text-xs text-warm-text"
              >
                <option value="above">Above</option>
                <option value="below">Below</option>
              </select>
            </div>
            
            <div>
              <label className="block text-[10px] font-mono uppercase text-warm-muted mb-1">
                {newAlert.type === 'iv_spike' ? 'IV Change %' : 'Price (₹)'}
              </label>
              <input
                type="number"
                value={newAlert.value}
                onChange={(e) => setNewAlert(prev => ({ ...prev, value: parseFloat(e.target.value) }))}
                className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-2.5 py-1.5 font-mono text-xs text-warm-text"
              />
            </div>
            
            <div className="flex items-end">
              <button
                onClick={handleAddAlert}
                className="w-full px-3.5 py-1.5 rounded-lg bg-warm-terracotta hover:bg-warm-terracottaDark text-xs font-medium text-white transition-colors"
              >
                Add Alert
              </button>
            </div>
          </div>
        </div>
      )}

      {/* IV Monitor Chart */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <div className="flex items-center justify-between mb-1">
          <h3 className="font-serif text-sm font-semibold text-warm-text flex items-center space-x-2">
            <TrendingUp className="w-4 h-4 text-warm-terracotta" />
            <span>IV Surface Monitor</span>
          </h3>
          <button 
            onClick={fetchData}
            className="p-1.5 rounded-lg hover:bg-warm-panelMuted text-warm-muted transition-colors"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
        <p className="text-[11px] text-warm-muted font-sans mb-3">
          Average implied volatility across the surface. Use to monitor vol regime changes.
        </p>
        
        {ivChartData.length > 0 ? (
          <Plot
            data={ivChartData}
            layout={{
              autosize: true,
              height: 200,
              paper_bgcolor: 'transparent',
              plot_bgcolor: 'transparent',
              margin: { l: 45, r: 20, b: 35, t: 10 },
              xaxis: {
                color: '#141413',
                gridcolor: '#E8E6DC',
              },
              yaxis: {
                title: { text: 'IV %', font: { color: '#5E5D59', size: 10 } },
                color: '#141413',
                gridcolor: '#E8E6DC',
              },
              showlegend: false,
            }}
            config={{ responsive: true, displayModeBar: false }}
            useResizeHandler
            className="w-full"
          />
        ) : (
          <EmptyState message="No IV data available" />
        )}
      </div>

      {/* Configured Alerts */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <h3 className="font-serif text-sm font-semibold text-warm-text mb-3 flex items-center space-x-2">
          <Bell className="w-4 h-4 text-warm-muted" />
          <span>Configured Alerts</span>
          <span className="text-xs font-mono text-warm-muted">({alerts.length})</span>
        </h3>
        
        {alerts.length > 0 ? (
          <div className="space-y-2">
            {alerts.map((alert) => (
              <div key={alert.id} className="flex items-center justify-between bg-warm-panelMuted border border-warm-border rounded-lg p-3">
                <div className="flex items-center space-x-3">
                  <button
                    onClick={() => handleToggleAlert(alert.id)}
                    className={`w-8 h-5 rounded-full transition-colors flex items-center ${
                      alert.enabled ? 'bg-warm-terracotta justify-end' : 'bg-warm-border justify-start'
                    }`}
                  >
                    <div className="w-4 h-4 bg-white rounded-full mx-0.5" />
                  </button>
                  <div>
                    <div className="text-sm font-medium text-warm-text">
                      {ALERT_TYPES[alert.type]?.label}: {alert.condition} {alert.value}
                      {alert.type === 'iv_spike' ? '%' : ''}
                    </div>
                    <div className="text-[10px] text-warm-muted">
                      Created {new Date(alert.createdAt).toLocaleDateString()}
                    </div>
                  </div>
                </div>
                <button
                  onClick={() => handleDeleteAlert(alert.id)}
                  className="p-1.5 rounded hover:bg-warm-terracottaLight text-warm-muted hover:text-warm-terracotta"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-center py-6 text-xs text-warm-muted">
            No alerts configured. Create an alert to get started.
          </div>
        )}
      </div>

      {/* Alert History */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <h3 className="font-serif text-sm font-semibold text-warm-text mb-3 flex items-center space-x-2">
          <Clock className="w-4 h-4 text-warm-muted" />
          <span>Alert History</span>
        </h3>
        
        {alertHistory.length > 0 ? (
          <div className="space-y-1 max-h-[200px] overflow-y-auto">
            {alertHistory.map((entry, idx) => (
              <div 
                key={idx} 
                className={`flex items-center justify-between p-2 rounded border ${
                  entry.acknowledged 
                    ? 'bg-warm-panelMuted border-warm-border opacity-60' 
                    : 'bg-warm-terracottaLight border-warm-terracotta'
                }`}
              >
                <div className="flex items-center space-x-2">
                  {entry.acknowledged ? (
                    <CheckCircle className="w-3.5 h-3.5 text-green-600" />
                  ) : (
                    <XCircle className="w-3.5 h-3.5 text-warm-terracotta" />
                  )}
                  <div className="text-xs">
                    <span className="font-medium text-warm-text">{ALERT_TYPES[entry.type]?.label}</span>
                    <span className="text-warm-muted"> - {entry.message}</span>
                  </div>
                </div>
                <div className="flex items-center space-x-2">
                  <span className="text-[10px] text-warm-muted font-mono">
                    {new Date(entry.triggeredAt).toLocaleString()}
                  </span>
                  {!entry.acknowledged && (
                    <button
                      onClick={() => handleAcknowledge(idx)}
                      className="text-[10px] text-warm-terracotta hover:underline"
                    >
                      Ack
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-center py-6 text-xs text-warm-muted">
            No alert history yet.
          </div>
        )}
      </div>

      {/* Info Note */}
      <div className="bg-warm-panelMuted border border-warm-border rounded-lg p-3 text-xs text-warm-muted font-sans">
        <Info className="w-4 h-4 inline mr-1.5 -mt-0.5" />
        <strong>Note:</strong> Alerts are checked against available surface data on page load and refresh. 
        For real-time notifications, backend alert processing and WebSocket push notifications would need to be implemented.
        Alerts are stored in local storage for this demo.
      </div>
    </div>
  );
}