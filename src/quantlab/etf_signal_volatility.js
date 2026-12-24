"use strict";
// Sample standard deviation over prior closes. An adjusted fallback cannot form a signal.
globalThis.signalVolatility=function(series,fill,lookback){
 if(lookback<2||fill<lookback)throw Error("Insufficient volatility history.");
 let mean=0,squares=0,n=0;
 for(let i=fill-lookback;i<fill;i++){
  const r=series[i];
  if(!Number.isFinite(r)||r<=-1)return null;
  const delta=r-mean;mean+=delta/++n;
  squares+=delta*(r-mean);
 }
 return Math.sqrt(252*Math.max(0,squares)/(n-1));
};
