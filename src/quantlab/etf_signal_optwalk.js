"use strict";
globalThis.signalOptWalk=function(ctx){
 const {panel,menu,from,to,frequency,bp}=ctx;
 const codes=["SPY","AGG","GLD","EFA"],days=panel.days.slice(from,to+1);
 const dates=days.filter((d,j)=>(!j||days[j-1].slice(0,7)!==d.slice(0,7))&&
  (frequency==="monthly"||Number(d.slice(5,7))%3===1));
 if(!["monthly","quarterly"].includes(frequency)||from<1||to<=from||to>=panel.days.length||
    days.at(-1)>"2020-12-31"||dates[0]!==days[0]||panel.days[from-1].slice(0,7)===days[0].slice(0,7))
  throw Error("Invalid optimization window or frequency.");
 const cases=[],cache=new Map();
 for(const method of ["Minimum variance","Maximum Sharpe","Risk parity"]){
  let reference;
  for(const [sessions,shrink] of [[252,.2],[126,.2],[504,.2],[252,0],[252,.5]]){
   const row={method,sessions,shrink};
   cases.push(row);
   try{
    const orders={};
    for(const fill of dates){
     const i=panel.days.indexOf(fill),signal=panel.days[i-1],item=menu.targets.equal[fill];
     if(item?.[0]!==signal||codes.some(k=>!(item[1][k]>0)))throw Error("Four-asset universe unavailable on "+fill);
     const key=[fill,sessions,shrink].join("/");
     if(!cache.has(key))cache.set(key,signalEstimate(panel,codes,i,sessions,shrink));
     const {cov,means}=cache.get(key);
     const weights=signalSolve(cov,means,method);
     orders[fill]=[signal,Object.fromEntries(codes.map((k,j)=>[k,weights[j]]).filter(([,v])=>v>0))];
    }
    const path=[];
    const net=replayTargets({days,columns:panel.columns,offset:from},orders,"strict",bp,path);
    if(net.reason)throw Error(net.reason);
    if(sessions===252&&shrink===.2)reference=orders;
    row.net={...net,...signalRatios(path,net.cagr)};
    row.orders=orders;row.shift=reference?signalAllocationShift(reference,orders):null;
    row.concentrated=Object.values(orders).filter(([,w])=>Math.max(...Object.values(w))>.8+1e-12).length;
    row.peak=Math.max(...Object.values(orders).map(([,w])=>Math.max(...Object.values(w))));
   }catch(e){row.reason=e.message;}
  }
 }
 return {codes,cases};
};
