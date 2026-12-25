"use strict";
// Assemble return columns only at the pinned prior-close boundary, without rebasing.
globalThis.signalSectorHistory=function(pack){
 const symbols="XLB XLE XLF XLI XLK XLP XLU XLV XLY".split(" ");
 const days=[],columns=Object.fromEntries([...symbols,"SPY"].map(k=>[k,[]]));
 const counts={},equal={};
 for(const [key,start,end] of [["earlier","2001-01-02","2010-12-31"],["sectors","2011-01-03","2020-12-31"]]){
  const m=pack.menus[key],p=pack.panels[m.period];
  if(p.days[0]!==start||p.days.at(-1)!==end)throw Error("Unexpected sector panel endpoints.");
  if(p.days.length!==(key==="earlier"?2515:2517))throw Error("Wrong sector session count.");
  for(const k of Object.keys(columns)){
   const x=p.columns[k];
   if(x?.length!==p.days.length||!x.every(v=>Number.isFinite(v)&&v> -1))throw Error("Incomplete sector return history for "+k);
   columns[k].push(...x);
  }
  for(const day of p.days){
   const prev=days.at(-1)||"2000-12-29";
   if(!/^\d{4}-\d{2}-\d{2}$/.test(day)||!Number.isFinite(Date.parse(day))||new Date(day).toISOString().slice(0,10)!==day||day<=prev)throw Error("Overlapping or unordered sector sessions.");
   if(day.slice(0,7)!==prev.slice(0,7)){
    const item=m.targets.equal[day];
    if(!m.counts[day]||item?.[0]!==prev||Object.keys(item[1]).length!==9||
       symbols.some(k=>!Number.isFinite(item[1][k])||Math.abs(item[1][k]-1/9)>1e-10))
     throw Error("Sector membership or previous close differs on "+day);
    counts[day]=m.counts[day];equal[day]=item;
   }
   days.push(day);
  }
 }
 if(days.length!==5032||Object.keys(counts).length!==240)throw Error("Missing sector sessions or months.");
 return {panel:{days,columns},menu:{counts,targets:{equal}}};
};
