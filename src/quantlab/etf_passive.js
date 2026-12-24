"use strict";
// Keep the snapshot sleeve fixed. Only replace the candidate sleeve.
globalThis.passiveComparison=function(item){
 const {weight,paths,funded,passive,benchmark}=item;
 const years=(Date.parse(paths.days.at(-1))-Date.parse(item.start))/31557600000;
 const rows=[];
 for(const [key,label] of [["reset","Rebalanced equal weight"],["hold","Buy and hold"],["benchmark",benchmark]]){
  const path=passive?.[key];
  if(!path||!label)continue;
  const offset=path.length-paths.days.length;
  if(paths.baseline.length!==paths.days.length||!Number.isInteger(offset)||offset<0||
     offset!==item.entry||!(years>0)||path.slice(0,offset).some(v=>v!==10000)||
     !paths.baseline.every(v=>Number.isFinite(v)&&v>0)||!path.every(v=>Number.isFinite(v)&&v>0))
   throw Error("Passive returns do not match the experiment.");
  let peak=10000,loss=0,end=10000;
  for(let i=0;i<paths.days.length;i++){
   end=paths.baseline[i]+weight/100*(path[offset+i]-paths.baseline[i]);
   peak=Math.max(peak,end);loss=Math.max(loss,1-end/peak);
  }
  const growth=(end/10000)**(1/years)-1;
  rows.push({label,growth,loss,cagr:funded.cagr-growth,drawdown:loss-funded.drawdown});
 }
 return rows;
};
