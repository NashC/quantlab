"use strict";
globalThis.signalBlendValidation=async function(panel,menu,run,share,pause){
 const {settings:s,days}=run,tests=[];
 const months=days.filter((d,i)=>!i||days[i-1].slice(0,7)!==d.slice(0,7));
 const month=d=>Number(d.slice(0,4))*12+Number(d.slice(5,7));
 const offset=panel.days.indexOf(s.start);
 if(offset<1||days.some((d,i)=>d!==panel.days[offset+i])||
    panel.days[offset-1].slice(0,7)===s.start.slice(0,7)||
    panel.days[offset+days.length]?.slice(0,7)===s.end.slice(0,7)||
    !months.length||days[0]!==s.start||days.at(-1)!==s.end||s.end>"2020-12-31"||
    months.some((d,i)=>month(d)!==month(s.start)+i||!menu.counts[d]||menu.targets.equal[d]?.[0]!==panel.days[panel.days.indexOf(d)-1]))throw Error("Incomplete comparison calendar.");
 const prior=d=>days[days.indexOf(d)-1];
 const candidates=[0,.25,.5,.75,1];
 for(let i=0;i+36<=months.length;i+=12){
  await pause();
  const train=months[i],cut=prior(months[i+24]),test=months[i+24],last=months[i+36]?prior(months[i+36]):s.end;
  const row={train,cut,test,last};tests.push(row);
  const training=signalSleeves(panel,menu,{...s,start:train,end:cut});
  const trials=candidates.map(weight=>({weight,net:signalBlendNet(panel,training,weight,run)}));
  row.valid=trials.filter(t=>Number.isFinite(t.net.cagr)).length;
  if(row.valid!==candidates.length){row.reason="Incomplete training grid · "+(trials.find(t=>t.net.reason)?.net.reason||"Invalid return");continue;}
  const winner=trials.sort((a,b)=>b.net.cagr-a.net.cagr||a.net.drawdown-b.net.drawdown||a.weight-b.weight)[0];
  row.weight=winner.weight;row.score=winner.net.cagr;row.margin=row.score-trials[1].net.cagr;
  await pause();
  const future=signalSleeves(panel,menu,{...s,start:test,end:last});
  const [selected,equal,spy]=signalBlendNet(panel,future,winner.weight,run,true);
  const fixed=signalBlendNet(panel,future,share,run);
  row.results=[selected,equal,spy,fixed].map(v=>{if(!v)return null;const {path,...metrics}=v;return metrics;});
  if(selected.reason)row.reason=selected.reason;
 }
 return tests;
};
