"use strict";
globalThis.signalBreakdown=function(panel,carry,valuation){
 const account=carry.accounts[0];
 const months=signalContributions(panel,carry.plan,account,valuation);
 const sums=new Map();
 for(const m of months)for(const [code,amount] of Object.entries(m.byFund))
  sums.set(code,(sums.get(code)||0)+amount);
 const funds=[...sums].sort((a,b)=>b[1]-a[1]);
 const gross=funds.reduce((s,[,v])=>s+v,0),net=account.nav-1;
 if(Math.abs(gross-account.fees-net)>1e-9)throw Error("Net attribution differs from continuous wealth.");
 const monthly=months.map(m=>({month:m.month,fees:m.fees,net:m.closing-m.opening}));
 if(!Number.isFinite(net)||Math.abs(monthly.reduce((s,m)=>s+m.net,0)-net)>1e-9)
  throw Error("Monthly net changes do not reconcile.");
 return {funds,gross,fees:account.fees,net,monthly};
};
