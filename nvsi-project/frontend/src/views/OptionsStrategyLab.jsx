import React, { useState, useEffect, useMemo } from 'react';
import Plot from 'react-plotly.js';
import { api } from '../api';
import { LoadingState } from '../components/States';
import { Calculator, Info, RefreshCw } from 'lucide-react';

// Strategy payoff calculations with safe boundary protection
const strategies = {
  'Bull Call Spread': {
    calculate: (spot, strikeLow, strikeHigh, premiumLow, premiumHigh) => {
      const safeSpot = Math.max(1, Number(spot) || 25000);
      const safeLow = Math.max(0, Number(strikeLow) || safeSpot * 0.98);
      const safeHigh = Math.max(0, Number(strikeHigh) || safeSpot * 1.02);
      const safePremLow = Math.max(0, Number(premiumLow) || 0);
      const safePremHigh = Math.max(0, Number(premiumHigh) || 0);

      const payoff = [];
      const range = Math.max(100, safeSpot * 0.4);
      const step = Math.max(1, range / 50);
      
      for (let price = safeSpot - range; price <= safeSpot + range; price += step) {
        const callLowPayoff = Math.max(0, price - safeLow) - safePremLow;
        const callHighPayoff = safePremHigh - Math.max(0, price - safeHigh);
        const totalPayoff = callLowPayoff + callHighPayoff;
        payoff.push({ price, payoff: totalPayoff });
      }
      return payoff;
    },
    description: 'Buy lower strike call (long), sell higher strike call (short). Limited risk, limited reward with bullish bias.',
    maxLoss: 'Net debit paid (Long Call Premium - Short Call Premium)',
    maxProfit: 'Strike difference - Net debit paid',
    breakeven: 'Lower strike + Net debit paid',
  },
  'Bear Put Spread': {
    calculate: (spot, strikeHigh, strikeLow, premiumHigh, premiumLow) => {
      const safeSpot = Math.max(1, Number(spot) || 25000);
      const safeHigh = Math.max(0, Number(strikeHigh) || safeSpot * 1.02);
      const safeLow = Math.max(0, Number(strikeLow) || safeSpot * 0.98);
      const safePremHigh = Math.max(0, Number(premiumHigh) || 0);
      const safePremLow = Math.max(0, Number(premiumLow) || 0);

      const payoff = [];
      const range = Math.max(100, safeSpot * 0.4);
      const step = Math.max(1, range / 50);
      
      for (let price = safeSpot - range; price <= safeSpot + range; price += step) {
        const putHighPayoff = Math.max(0, safeHigh - price) - safePremHigh;
        const putLowPayoff = safePremLow - Math.max(0, safeLow - price);
        const totalPayoff = putHighPayoff + putLowPayoff;
        payoff.push({ price, payoff: totalPayoff });
      }
      return payoff;
    },
    description: 'Buy higher strike put (long), sell lower strike put (short). Limited risk, limited reward with bearish bias.',
    maxLoss: 'Net debit paid (Long Put Premium - Short Put Premium)',
    maxProfit: 'Strike difference - Net debit paid',
    breakeven: 'Higher strike - Net debit paid',
  },
  'Straddle': {
    calculate: (spot, strike, callPrem, putPrem) => {
      const safeSpot = Math.max(1, Number(spot) || 25000);
      const safeStrike = Math.max(0, Number(strike) || safeSpot);
      const safeCallPrem = Math.max(0, Number(callPrem) || 0);
      const safePutPrem = Math.max(0, Number(putPrem) || 0);

      const payoff = [];
      const range = Math.max(100, safeSpot * 0.4);
      const step = Math.max(1, range / 50);
      
      for (let price = safeSpot - range; price <= safeSpot + range; price += step) {
        const callPayoff = Math.max(0, price - safeStrike) - safeCallPrem;
        const putPayoff = Math.max(0, safeStrike - price) - safePutPrem;
        const totalPayoff = callPayoff + putPayoff;
        payoff.push({ price, payoff: totalPayoff });
      }
      return payoff;
    },
    description: 'Buy ATM call and ATM put at the same strike. Profitable from large price moves in either direction (volatility expansion).',
    maxLoss: 'Total premium paid (Call Premium + Put Premium)',
    maxProfit: 'Unlimited on upside / substantial on downside',
    breakeven: 'Strike ± Total premium paid',
  },
};

export function OptionsStrategyLab({ symbol = 'NIFTY', source = 'bhavcopy' }) {
  const [, setChainData] = useState(null);
  const [loading, setLoading] = useState(true);
  
  // Strategy selection and parameters
  const [strategyType, setStrategyType] = useState('Bull Call Spread');
  const [strikes, setStrikes] = useState({ lower: null, upper: null, atm: null });
  const [userParams, setUserParams] = useState({
    spot: 25000,
    lowerStrike: 24800,
    upperStrike: 25200,
    straddleStrike: 25000,
    lowerPremium: 350,
    upperPremium: 280,
    atmCallPremium: 400,
    atmPutPremium: 380,
    daysToExpiry: 30,
  });

  const fetchData = async () => {
    setLoading(true);
    try {
      const chain = await api.getLatestChain(symbol, source);
      setChainData(chain);

      // Extract ATM strike and premiums
      if (chain?.quotes?.length) {
        const spot = Math.round(Number(chain.spot_price) || 25000);
        const sortedStrikes = [...new Set(chain.quotes.map(q => Number(q.strike)))].filter(s => s > 0).sort((a, b) => a - b);
        
        const atmStrike = sortedStrikes.reduce((prev, curr) => 
          Math.abs(curr - spot) < Math.abs(prev - spot) ? curr : prev,
          spot
        );
        
        // Find adjacent strikes around ATM
        const lowerStrike = sortedStrikes.filter(s => s < atmStrike).pop() || (atmStrike - 100);
        const upperStrike = sortedStrikes.find(s => s > atmStrike) || (atmStrike + 100);
        
        // Quotes matching these strikes
        const lowerCall = chain.quotes.find(q => q.strike === lowerStrike && q.is_call);
        const upperCall = chain.quotes.find(q => q.strike === upperStrike && q.is_call);
        const lowerPut = chain.quotes.find(q => q.strike === lowerStrike && !q.is_call);
        const upperPut = chain.quotes.find(q => q.strike === upperStrike && !q.is_call);
        const atmCall = chain.quotes.find(q => q.strike === atmStrike && q.is_call);
        const atmPut = chain.quotes.find(q => q.strike === atmStrike && !q.is_call);
        
        setStrikes({
          lower: lowerStrike,
          upper: upperStrike,
          atm: atmStrike,
        });
        
        setUserParams(prev => ({
          ...prev,
          spot: spot,
          lowerStrike: lowerStrike,
          upperStrike: upperStrike,
          straddleStrike: atmStrike,
          lowerPremium: Number(lowerCall?.price || lowerPut?.price || 350),
          upperPremium: Number(upperCall?.price || upperPut?.price || 280),
          atmCallPremium: Number(atmCall?.price || 400),
          atmPutPremium: Number(atmPut?.price || 380),
          daysToExpiry: 30,
        }));
      }
    } catch {
      // Use fallback defaults
      setUserParams({
        spot: 25000,
        lowerStrike: 24800,
        upperStrike: 25200,
        straddleStrike: 25000,
        lowerPremium: 350,
        upperPremium: 280,
        atmCallPremium: 400,
        atmPutPremium: 380,
        daysToExpiry: 30,
      });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [symbol, source]);

  // Calculate strategy payoff with robust sanitization
  const payoffData = useMemo(() => {
    const spot = Math.max(1, Number(userParams.spot) || 25000);
    const lowerStrike = Math.max(0, Number(userParams.lowerStrike) || 24800);
    const upperStrike = Math.max(0, Number(userParams.upperStrike) || 25200);
    const lowerPremium = Math.max(0, Number(userParams.lowerPremium) || 0);
    const upperPremium = Math.max(0, Number(userParams.upperPremium) || 0);
    const straddleStrike = Math.max(0, Number(userParams.straddleStrike || strikes.atm || spot));
    const atmCallPremium = Math.max(0, Number(userParams.atmCallPremium) || 0);
    const atmPutPremium = Math.max(0, Number(userParams.atmPutPremium) || 0);
    
    let payoff = [];
    if (strategyType === 'Bull Call Spread') {
      payoff = strategies['Bull Call Spread'].calculate(
        spot, lowerStrike, upperStrike, lowerPremium, upperPremium
      );
    } else if (strategyType === 'Bear Put Spread') {
      payoff = strategies['Bear Put Spread'].calculate(
        spot, upperStrike, lowerStrike, upperPremium, lowerPremium
      );
    } else if (strategyType === 'Straddle') {
      payoff = strategies['Straddle'].calculate(
        spot, straddleStrike, atmCallPremium, atmPutPremium
      );
    }
    
    return payoff || [];
  }, [strategyType, userParams, strikes]);

  // Calculate metrics
  const metrics = useMemo(() => {
    const spot = Math.max(1, Number(userParams.spot) || 25000);
    const lowerStrike = Math.max(0, Number(userParams.lowerStrike) || 24800);
    const upperStrike = Math.max(0, Number(userParams.upperStrike) || 25200);
    const lowerPremium = Math.max(0, Number(userParams.lowerPremium) || 0);
    const upperPremium = Math.max(0, Number(userParams.upperPremium) || 0);
    const straddleStrike = Math.max(0, Number(userParams.straddleStrike || strikes.atm || spot));
    const atmCallPremium = Math.max(0, Number(userParams.atmCallPremium) || 0);
    const atmPutPremium = Math.max(0, Number(userParams.atmPutPremium) || 0);
    
    let maxLoss, maxProfit, breakeven;
    
    if (strategyType === 'Bull Call Spread') {
      const netDebit = lowerPremium - upperPremium;
      maxLoss = netDebit > 0 ? netDebit : 0;
      maxProfit = Math.max(0, (upperStrike - lowerStrike) - netDebit);
      breakeven = lowerStrike + netDebit;
    } else if (strategyType === 'Bear Put Spread') {
      const netDebit = upperPremium - lowerPremium;
      maxLoss = netDebit > 0 ? netDebit : 0;
      maxProfit = Math.max(0, (upperStrike - lowerStrike) - netDebit);
      breakeven = upperStrike - netDebit;
    } else if (strategyType === 'Straddle') {
      const totalPrem = atmCallPremium + atmPutPremium;
      maxLoss = totalPrem;
      maxProfit = 'Unlimited';
      breakeven = [Math.round(straddleStrike - totalPrem), Math.round(straddleStrike + totalPrem)];
    }
    
    return { maxLoss, maxProfit, breakeven };
  }, [strategyType, userParams, strikes]);

  // Plot data
  const plotData = useMemo(() => {
    if (!payoffData.length) return [];
    
    const spot = Math.max(1, Number(userParams.spot) || 25000);

    return [
      // Payoff line
      {
        x: payoffData.map(p => p.price),
        y: payoffData.map(p => p.payoff),
        type: 'scatter',
        mode: 'lines',
        name: 'P&L at Expiry',
        line: { color: '#D97757', width: 3 },
        fill: 'tozeroy',
        fillcolor: 'rgba(217, 119, 87, 0.12)',
      },
      // Zero line (breakeven reference)
      {
        x: [payoffData[0].price, payoffData[payoffData.length - 1].price],
        y: [0, 0],
        type: 'scatter',
        mode: 'lines',
        name: 'Zero P&L',
        line: { color: '#5E5D59', width: 1.5, dash: 'dash' },
      },
      // Current spot price marker
      {
        x: [spot],
        y: [0],
        type: 'scatter',
        mode: 'markers',
        name: 'Spot Price',
        marker: { color: '#141413', size: 10, symbol: 'diamond' },
      },
    ];
  }, [payoffData, userParams.spot]);

  const handleParamChange = (field, value) => {
    setUserParams(prev => ({
      ...prev,
      [field]: value === '' ? '' : (parseFloat(value) || 0),
    }));
  };

  if (loading) return <LoadingState message="Loading option chain for strategy calculations..." />;

  const strategyInfo = strategies[strategyType];

  return (
    <div className="space-y-4">
      {/* Header */}
      <div>
        <div className="flex items-center space-x-3">
          <h1 className="font-serif text-2xl font-bold text-warm-text">
            Options Strategy Lab
          </h1>
          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-sans font-medium bg-warm-panelMuted border border-warm-border text-warm-muted">
            Payoff Analysis
          </span>
        </div>
        <p className="text-xs text-warm-muted font-sans mt-0.5">
          Interactive strategy payoff calculator and risk metrics. Edit any input to simulate custom payoffs.
        </p>
      </div>

      {/* Strategy Selector */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <div className="flex items-center space-x-2 mb-3">
          <Calculator className="w-4 h-4 text-warm-terracotta" />
          <h3 className="font-serif text-sm font-semibold text-warm-text">Select Strategy</h3>
        </div>
        
        <div className="flex flex-wrap gap-2">
          {Object.keys(strategies).map(strategy => (
            <button
              key={strategy}
              onClick={() => setStrategyType(strategy)}
              className={`px-3.5 py-2 rounded-lg text-xs font-medium transition-all ${
                strategyType === strategy
                  ? 'bg-warm-terracotta text-white border border-warm-terracotta shadow-sm'
                  : 'bg-warm-panelMuted text-warm-text border border-warm-border hover:bg-warm-border'
              }`}
            >
              {strategy}
            </button>
          ))}
        </div>
        
        <p className="text-xs text-warm-muted font-sans mt-2.5 leading-relaxed">
          {strategyInfo.description}
        </p>
      </div>

      {/* Strategy Parameters & Risk Metrics */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Input Parameters */}
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-serif text-sm font-semibold text-warm-text">Strategy Assumptions</h3>
            <button
              onClick={fetchData}
              className="px-2.5 py-1 rounded-lg bg-warm-panelMuted hover:bg-warm-border text-xs font-medium text-warm-text border border-warm-border flex items-center space-x-1 transition-colors"
            >
              <RefreshCw className="w-3 h-3 text-warm-terracotta" />
              <span>Refresh from Chain</span>
            </button>
          </div>
          
          <div className="space-y-3">
            {/* Spot Price */}
            <div>
              <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">Spot Price (₹)</label>
              <input
                type="number"
                value={userParams.spot}
                onChange={(e) => handleParamChange('spot', e.target.value)}
                className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
              />
            </div>
            
            {/* Bull Call Spread Fields */}
            {strategyType === 'Bull Call Spread' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      Long Call Strike (Lower, ₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.lowerStrike}
                      onChange={(e) => handleParamChange('lowerStrike', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      Short Call Strike (Higher, ₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.upperStrike}
                      onChange={(e) => handleParamChange('upperStrike', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                </div>
                
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      Long Call Premium (₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.lowerPremium}
                      onChange={(e) => handleParamChange('lowerPremium', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      Short Call Premium (₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.upperPremium}
                      onChange={(e) => handleParamChange('upperPremium', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                </div>
              </>
            )}

            {/* Bear Put Spread Fields */}
            {strategyType === 'Bear Put Spread' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      Long Put Strike (Higher, ₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.upperStrike}
                      onChange={(e) => handleParamChange('upperStrike', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      Short Put Strike (Lower, ₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.lowerStrike}
                      onChange={(e) => handleParamChange('lowerStrike', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                </div>
                
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      Long Put Premium (₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.upperPremium}
                      onChange={(e) => handleParamChange('upperPremium', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      Short Put Premium (₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.lowerPremium}
                      onChange={(e) => handleParamChange('lowerPremium', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                </div>
              </>
            )}

            {/* Straddle Fields */}
            {strategyType === 'Straddle' && (
              <>
                <div>
                  <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                    Straddle Strike (ATM, ₹)
                  </label>
                  <input
                    type="number"
                    value={userParams.straddleStrike || strikes.atm || userParams.spot}
                    onChange={(e) => handleParamChange('straddleStrike', e.target.value)}
                    className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                  />
                </div>
                
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      ATM Call Premium (₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.atmCallPremium}
                      onChange={(e) => handleParamChange('atmCallPremium', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">
                      ATM Put Premium (₹)
                    </label>
                    <input
                      type="number"
                      value={userParams.atmPutPremium}
                      onChange={(e) => handleParamChange('atmPutPremium', e.target.value)}
                      className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
                    />
                  </div>
                </div>
              </>
            )}
            
            {/* Days to Expiry */}
            <div>
              <label className="block text-[11px] font-mono uppercase text-warm-muted mb-1">Days to Expiry</label>
              <input
                type="number"
                value={userParams.daysToExpiry}
                onChange={(e) => handleParamChange('daysToExpiry', e.target.value)}
                className="w-full bg-warm-panelMuted border border-warm-border rounded-lg px-3 py-2 font-mono text-sm text-warm-text focus:outline-none focus:border-warm-terracotta"
              />
            </div>
          </div>
        </div>

        {/* Risk Metrics */}
        <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm flex flex-col justify-between">
          <div>
            <h3 className="font-serif text-sm font-semibold text-warm-text mb-3">Risk Metrics</h3>
            
            <div className="space-y-3">
              <div className="bg-warm-terracottaLight border border-warm-terracotta rounded-lg p-3">
                <div className="text-[10px] font-mono uppercase text-warm-terracottaDark mb-1">Maximum Loss</div>
                <div className="text-xl font-bold font-mono text-warm-terracottaDark">
                  {typeof metrics.maxLoss === 'number' ? `₹${metrics.maxLoss.toFixed(2)}` : metrics.maxLoss}
                </div>
                <div className="text-[10px] text-warm-terracotta mt-0.5">{strategyInfo.maxLoss}</div>
              </div>
              
              <div className="bg-green-50 border border-green-200 rounded-lg p-3">
                <div className="text-[10px] font-mono uppercase text-green-700 mb-1">Maximum Profit</div>
                <div className="text-xl font-bold font-mono text-green-700">
                  {typeof metrics.maxProfit === 'number' ? `₹${metrics.maxProfit.toFixed(2)}` : metrics.maxProfit}
                </div>
                <div className="text-[10px] text-green-600 mt-0.5">{strategyInfo.maxProfit}</div>
              </div>
              
              <div className="bg-warm-panelMuted border border-warm-border rounded-lg p-3">
                <div className="text-[10px] font-mono uppercase text-warm-muted mb-1">Breakeven</div>
                <div className="text-xl font-bold font-mono text-warm-text">
                  {Array.isArray(metrics.breakeven) 
                    ? `₹${metrics.breakeven[0].toLocaleString()} & ₹${metrics.breakeven[1].toLocaleString()}`
                    : `₹${Number(metrics.breakeven).toFixed(2)}`}
                </div>
                <div className="text-[10px] text-warm-muted mt-0.5">{strategyInfo.breakeven}</div>
              </div>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-warm-border text-[11px] font-mono text-warm-muted flex justify-between">
            <span>Symbol: <strong className="text-warm-text">{symbol}</strong></span>
            <span>Source: <strong className="text-warm-text">{source}</strong></span>
          </div>
        </div>
      </div>

      {/* Payoff Chart */}
      <div className="bg-warm-panel border border-warm-border rounded-xl p-4 shadow-sm">
        <h3 className="font-serif text-sm font-semibold text-warm-text mb-1">
          {strategyType} Payoff Diagram
        </h3>
        <p className="text-[11px] text-warm-muted font-sans mb-3">
          Calculated profit / loss at expiration across underlying prices. Shaded area represents payoff profile.
        </p>
        
        <Plot
          data={plotData}
          layout={{
            autosize: true,
            height: 340,
            paper_bgcolor: 'transparent',
            plot_bgcolor: 'transparent',
            margin: { l: 55, r: 25, b: 45, t: 15 },
            xaxis: {
              title: { text: 'Underlying Price at Expiry (₹)', font: { color: '#5E5D59', size: 11 } },
              color: '#141413',
              gridcolor: '#E8E6DC',
            },
            yaxis: {
              title: { text: 'Profit / Loss (₹)', font: { color: '#5E5D59', size: 11 } },
              color: '#141413',
              gridcolor: '#E8E6DC',
              zerolinecolor: '#5E5D59',
            },
            legend: { font: { color: '#141413', size: 10 }, x: 0.01, y: 0.99 },
            showlegend: true,
          }}
          config={{ responsive: true, displayModeBar: false }}
          useResizeHandler
          className="w-full"
        />
      </div>

      {/* Assumptions Note */}
      <div className="bg-warm-panelMuted border border-warm-border rounded-lg p-3 text-xs text-warm-muted font-sans">
        <Info className="w-4 h-4 inline mr-1.5 -mt-0.5 text-warm-terracotta" />
        <strong>Assumptions:</strong> Payoff calculations reflect option value at expiration. 
        Calculations assume European exercise and do not account for time decay (Theta), dividend effects, or brokerage costs. 
        For study and educational illustration only.
      </div>
    </div>
  );
}
