"use strict";
// This comparator uses the displayed setup and has no role in training.
globalThis.signalFixed=function(p,m,settings,fold,valuation,bp){
 const s={...settings,start:fold.test,end:fold.last};
 const {net}=signalTrial(p,m,s,valuation,bp);
 if(net.reason)return {reason:net.reason};
 const a=fold.results?.[0];
 return {sameSetting:fold.winner?fold.winner.count===s.count&&fold.winner.lookback===s.lookback:null,cagr:net.cagr,edge:Number.isFinite(a?.cagr)?a.cagr-net.cagr:null};
};
