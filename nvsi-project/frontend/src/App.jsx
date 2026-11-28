import React, { useState, useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Navbar } from './components/Navbar';
import { Sidebar } from './components/Sidebar';
import { Toast } from './components/Toast';
import { LiveChain } from './views/LiveChain';
import { Surface3D } from './views/Surface3D';
import { Forecasts } from './views/Forecasts';
import { Metrics } from './views/Metrics';
import { SectorAnalysis } from './views/SectorAnalysis';
import { OptionsStrategyLab } from './views/OptionsStrategyLab';
import { api } from './api';

export function App() {
  const [symbol, setSymbol] = useState('NIFTY');
  const [symbols, setSymbols] = useState(['NIFTY', 'BANKNIFTY']);
  const [model, setModel] = useState('transformer');
  const [source, setSource] = useState('bhavcopy');
  const [isConnected, setIsConnected] = useState(true);
  const [lastUpdated, setLastUpdated] = useState(() => new Date().toISOString());

  // Check backend health and available symbols
  useEffect(() => {
    let isMounted = true;
    const checkConnection = async () => {
      try {
        const syms = await api.getSymbols();
        if (isMounted) {
          if (syms?.length) setSymbols(syms);
          setIsConnected(true);
          setLastUpdated(new Date().toISOString());
        }
      } catch {
        if (isMounted) setIsConnected(false);
      }
    };

    checkConnection();
    const interval = setInterval(checkConnection, 12000);
    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, []);

  return (
    <BrowserRouter>
      <div className="min-h-screen bg-warm-bg text-warm-text flex flex-col font-sans">
        {/* Top Navbar */}
        <Navbar
          symbol={symbol}
          setSymbol={setSymbol}
          symbols={symbols}
          model={model}
          setModel={setModel}
          source={source}
          setSource={setSource}
          isConnected={isConnected}
          lastUpdated={lastUpdated}
        />

        {/* Main Body */}
        <div className="flex-1 flex overflow-hidden">
          {/* Sidebar */}
          <Sidebar />

          {/* View Container */}
          <main className="flex-1 overflow-y-auto p-6 bg-warm-bg">
            <Routes>
              {/* Core Views */}
              <Route path="/chain" element={<LiveChain symbol={symbol} source={source} />} />
              <Route path="/surface" element={<Surface3D symbol={symbol} model={model} source={source} />} />
              <Route path="/forecast" element={<Forecasts symbol={symbol} model={model} source={source} />} />
              <Route path="/metrics" element={<Metrics symbol={symbol} source={source} />} />

              {/* Analysis Views */}
              <Route path="/sectors" element={<SectorAnalysis source={source} />} />
              <Route path="/strategy" element={<OptionsStrategyLab symbol={symbol} source={source} />} />

              {/* Redirects for removed Analysis items */}
              <Route path="/market" element={<Navigate to="/chain" replace />} />
              <Route path="/sr" element={<Navigate to="/chain" replace />} />
              <Route path="/backtest" element={<Navigate to="/chain" replace />} />
              <Route path="/alerts" element={<Navigate to="/chain" replace />} />

              {/* Fallback */}
              <Route path="/" element={<Navigate to="/chain" replace />} />
              <Route path="*" element={<Navigate to="/chain" replace />} />
            </Routes>
          </main>
        </div>

        {/* Global Error Toast */}
        <Toast />
      </div>
    </BrowserRouter>
  );
}

export default App;
