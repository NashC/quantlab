"use strict";
globalThis.signalBasketControls=function(panel,menu,months,test,bp){
 if(!Number.isFinite(bp)||bp<0||bp>100)throw Error("Check trading cost.");
 return [months.filter(d=>d<test),months.filter(d=>d>=test)].map((dates,i)=>{
  const offset=panel.days.indexOf(dates[0]),end=i?panel.days.length:panel.days.indexOf(test);
  const sample={days:panel.days.slice(offset,end),columns:panel.columns,offset};
  const spy={[dates[0]]:[panel.days[offset-1],{SPY:1}]};
  const orders=Object.fromEntries(dates.map(d=>[d,menu.targets.equal[d]]));
  const gap=dates.find(d=>!Object.keys(orders[d][1]).length);
  const equal=gap?{reason:"No eligible members on "+gap}:replayTargets(sample,orders,"strict",bp);
  return {phase:i?"Evaluation":"Training",start:dates[0],end:sample.days.at(-1),equal,spy:replayTargets(sample,spy,"strict",bp)};
 });
};
