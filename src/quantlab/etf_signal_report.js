"use strict";
globalThis.signalReport=function(run,cells,folds,matched,stability){
 const {menu,bp,valuation}=run;
 return {format:"quantlab-grid-v1",data:signalDataHash,menu,bp,valuation,
  standings:signalStandings(folds),strategyRank:"Complete windows only. Highest worst net CAGR gap vs SPY, then highest median gap.",
  ladderSettings:{targets:[.08,.10,.12,.15],reserve:["Idle","BIL"],hurdle:0,annualSessions:252,recovery:"Sessions from deepest trough, null if unrecovered",exposureSpy:"SPY matches weight outside the reserve at each fill, including signal-held BIL in a BIL reserve"},
  riskControls:{sessions:63,annualTarget:.10,annualCashReturn:0,maxInvested:1,orders:"Stored once at the selected cost. Other costs use identical targets."},
  screenSummary:signalScreenSummary(folds),
  diversification:{cap:.4,priorSessions:63,maximumCorrelation:.8,baseline:"Selected test strategy",combined:"Mapped cap, correlation, known exclusions",relief:"Baseline minus screened drawdown, fractional"},
  fixedSettings:run.settings,diagnosticUnits:"Fixed and friction edges are fractional CAGR differences. Direction and monthly gaps are wealth differences per initial unit versus SPY.",
  higherCostBp:bp<100?Math.min(bp+10,100):null,trainMonths:24,testMonths:12,
  selection:"Highest training net CAGR, then smaller drawdown, shorter lookback, fewer positions",
  ranking:"Lowest higher-cost CAGR across self and immediate neighbors, descending",
  tieTolerance:1e-12,scope:"Retrospective discovery through 2020-12-31. Cell flags cover the full run. Fold flags cover the test only.",
  metrics:{drag:"Net minus zero-cost CAGR in basis points",margin:"Winning minus second training CAGR in fractions",turnover:"Annual one-way fraction excluding entry",nav:"Ending wealth per unit invested",bp:"Basis points per side"},
  units:"Returns and drawdowns in fractions. Fees per unit of starting capital. Independent test windows.",
  cells,matched,stability,folds:folds.map(({results,...fold})=>({...fold,
   results:results?.map(({path,...metrics},i)=>({portfolio:["strategy","equal","SPY"][i],...metrics}))}))};
};
globalThis.downloadSignalReport=function(report){
 const link=document.createElement("a");
 link.download="QuantLab-grid-"+report.menu+".json";
 link.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
 link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
};
