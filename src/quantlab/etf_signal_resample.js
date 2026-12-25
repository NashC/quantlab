"use strict";
// Circular paired block bootstrap. Preserve entry costs once per path.
globalThis.signalResample=async function(run,block,pause){
 const [a,b]=signalPairedPaths(run),n=a.length-1;
 if(!Number.isInteger(block)||block<2||block>126||n<4*block)throw Error("Choose a block of 2–126 sessions with at least four blocks of history.");
 const ratios=a.slice(1).map((v,i)=>[v/a[i],b[i+1]/b[i]]);
 const years=(Date.parse(run.days.at(-1))-Date.parse(run.days[0]))/31557600000;
 let seed=73129;
 const random=()=>{seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed/4294967296;};
 const growth=[],loss=[],difference=[];
 for(let trial=0;trial<500;trial++){
  if(trial%50===0)await pause();
  let x=a[0],y=b[0],peak=Math.max(1,x),dd=1-x/peak;
  for(let pos=0;pos<n;pos+=block){
   const first=Math.floor(random()*n);
   for(let k=0;k<Math.min(n-pos,block);k++){
    const [rx,ry]=ratios[(first+k)%n];
    x*=rx;y*=ry;peak=Math.max(peak,x);dd=Math.max(dd,1-x/peak);
   }
  }
  const rate=x**(1/years)-1;
  const edge=rate-(y**(1/years)-1);
  if(!(x>0&&y>0)||![rate,dd,edge].every(Number.isFinite))throw Error("Simulated wealth is outside the numeric range.");
  growth.push(rate);loss.push(dd);difference.push(edge);
 }
 const quantiles=values=>{
  values.sort((x,y)=>x-y);
  return [.05,.5,.95].map(q=>{
   const i=(values.length-1)*q,j=Math.floor(i);
   return values[j]+(i-j)*(values[j+1]-values[j]);
  });
 };
 return {trials:growth.length,block,seed:73129,losses:growth.filter(v=>v< -1e-12).length,ties:difference.filter(v=>Math.abs(v)<=1e-12).length,beat:difference.filter(v=>v>1e-12).length,
  growth:quantiles(growth),drawdown:quantiles(loss),edge:quantiles(difference)};
};
