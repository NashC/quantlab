"use strict";
// Descriptive analytics only. Each window ends at a close and needs N prior intervals.
function rollingSeries(path, years, breaks=[]) {
  const n=252*years;
  const empty=()=>Array(path.length).fill(null);
  const result={growth:empty(),volatility:empty(),sharpe:empty(),sortino:empty()};
  const returns=path.slice(1).map((v,i)=>v/path[i]-1);
  let nextBreak=0;
  for(let end=n;end<path.length;end++){
    const start=end-n;
    while(nextBreak<breaks.length && breaks[nextBreak]<=start) nextBreak++;
    if(nextBreak<breaks.length && breaks[nextBreak]<=end) continue;
    // Two passes avoid subtracting nearly equal moments on low-volatility paths.
    let sum=0, downside=0;
    for(let j=start;j<end;j++){
      const r=returns[j];
      sum+=r;
      if(r<0) downside+=r*r;
    }
    const mean=sum/n;
    let squares=0;
    for(let j=start;j<end;j++) squares+=(returns[j]-mean)**2;
    const sd=Math.sqrt(squares/(n-1));
    result.growth[end]=(path[end]/path[start])**(1/years)-1;
    result.volatility[end]=sd*Math.sqrt(252);
    if(sd>1e-14) result.sharpe[end]=mean/sd*Math.sqrt(252);
    if(downside>0) result.sortino[end]=mean/Math.sqrt(downside/n)*Math.sqrt(252);
  }
  return result;
}

// Dividing independently rounded balances can put equal returns a few ULPs apart.
// Use a scale-aware tolerance only for dashboard comparisons, never for the saved screen.
function rollingGap(a,b) {
  if(a==null || b==null) return null;
  const noise=8*Number.EPSILON*Math.max(1,Math.abs(a),Math.abs(b));
  return Math.abs(a-b)<=noise ? 0 : a-b;
}

function windowStats(strategy, benchmark, start, end) {
  const gaps=[];
  let worst, best, wins=0, ties=0;
  for(let i=start;i<=end;i++){
    const gap=rollingGap(strategy[i],benchmark[i]);
    if(gap===null) continue;
    if(gap===0) ties++;
    if(!worst || gap<worst.gap) worst={i,gap};
    if(!best || gap>best.gap) best={i,gap};
    gaps.push(gap);
    if(gap>0) wins++;
  }
  if(!gaps.length) return null;
  gaps.sort((a,b)=>a-b);
  const mid=Math.floor(gaps.length/2);
  const median=gaps.length%2 ? gaps[mid] : (gaps[mid-1]+gaps[mid])/2;
  return {count:gaps.length,wins,ties,median,worst,best};
}
