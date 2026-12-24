"use strict";
// Zero daily hurdle. Entry fees count as a first-period return from unit wealth.
globalThis.signalRatios=function(path,cagr){
 if(!Number.isFinite(cagr)||path.length<2||!path.every(v=>Number.isFinite(v)&&v>0))throw Error("Invalid wealth path.");
 let prior=1,peak=1,peakAt=-1,trough=-1,depth=0,high=-1,mean=0,m2=0,down=0;
 for(const [i,v] of path.entries()){
  const r=v/prior-1,delta=r-mean;
  mean+=delta/(i+1);m2+=delta*(r-mean);
  down+=Math.min(0,r)**2;
  if(v>=peak){peak=v;peakAt=i;}
  const loss=1-v/peak;
  if(loss>depth){depth=loss;high=peakAt;trough=i;}
  prior=v;
 }
 const sd=Math.sqrt(m2/(path.length-1)),shortfall=Math.sqrt(down/path.length);
 const recovered=trough<0?-1:path.findIndex((v,i)=>i>trough&&v>=(high<0?1:path[high]));
 const underwater=trough<0?0:(recovered<0?path.length-1:recovered)-high;
 return {underwater,sharpe:sd>1e-12?mean*Math.sqrt(252)/sd:null,
  sortino:shortfall>1e-12?mean*Math.sqrt(252)/shortfall:null,
  calmar:depth>1e-12?cagr/depth:null,
  recovery:trough<0?0:recovered<0?null:recovered-trough,
  elapsed:trough<0?0:(recovered<0?path.length-1:recovered)-trough};
};
