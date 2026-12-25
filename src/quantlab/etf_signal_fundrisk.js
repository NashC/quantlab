"use strict";
globalThis.signalFundRisk=function(panel,plan,share,account){
 const orders=signalFundOrders(plan.targets,panel.days[plan.from],share);
 const positions=new Map(),stats=new Map();
 let prior=1,index=0,sum=0,squares=0;
 const n=plan.to-plan.from+1;
 for(let i=plan.from;i<=plan.to;i++){
  const day=panel.days[i],changes=new Map();
  for(const [k,value] of positions){
   const pnl=value*panel.columns[k][i];
   changes.set(k,pnl);positions.set(k,value+pnl);
  }
  if(orders[day]){
   const tx=account.ledger[index++],weights=orders[day][1];
   if(tx?.date!==day||tx.signal!==orders[day][0]||!Number.isFinite(tx.nav)||tx.nav<=0)throw Error("Risk calculation needs matching trade dates.");
   for(const k of new Set([...positions.keys(),...Object.keys(weights)])){
    const next=(weights[k]||0)*tx.nav;
    const fee=Math.abs(next-(positions.get(k)||0))*account.fee_bp/10000;
    changes.set(k,(changes.get(k)||0)-fee);
    if(next)positions.set(k,next);else positions.delete(k);
   }
  }
  const nav=[...positions.values()].reduce((a,b)=>a+b,0),daily=nav/prior-1;
  const componentSum=[...changes.values()].reduce((a,b)=>a+b,0)/prior;
  if(!Number.isFinite(componentSum)||Math.abs(componentSum-daily)>1e-9)
   throw Error("Daily risk contributions do not reconcile on "+day);
  sum+=daily;squares+=daily*daily;
  for(const [code,dollars] of changes){
   const s=stats.get(code)||{total:0,cross:0};
   s.total+=dollars/prior;s.cross+=dollars/prior*daily;
   stats.set(code,s);
  }
  prior=nav;
 }
 const variance=Math.max(0,(squares-sum*sum/n)*252/(n-1)),vol=Math.sqrt(variance);
 if(index!==account.ledger.length||![vol,account.nav,account.volatility].every(Number.isFinite)||Math.abs(vol-account.volatility)>1e-9||Math.abs(prior-account.nav)>1e-9)
  throw Error("Realized risk does not match the portfolio.");
 if(vol<1e-10)return [];
 const rows=[...stats].map(([code,s])=>{
  const cov=(s.cross-s.total*sum/n)*252/(n-1);
  return {code,contribution:cov/vol,fraction:cov/variance};
 });
 if(Math.abs(rows.reduce((a,v)=>a+v.fraction,0)-1)>1e-7)throw Error("Risk shares do not reconcile.");
 return rows.sort((a,b)=>b.contribution-a.contribution);
};
