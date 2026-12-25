"use strict";
globalThis.signalFundDaily=function(panel,plan,share,bp){
 const paths=[],accounts=signalFundControl(panel,plan,share,bp,paths);
 if(accounts[0].reason)throw Error(accounts[0].reason);
 const days=panel.days.slice(plan.from,plan.to+1),orders=signalFundOrders(plan.targets,days[0],share);
 let positions=new Map(),target,lastFill,paid=0;
 const sessions=days.map((day,i)=>{
  const flows=new Map();
  for(const [code,value] of positions){
   const gain=value*panel.columns[code][plan.from+i];
   flows.set(code,{gain,fee:0});positions.set(code,value+gain);
  }
  const pre=positions,nav=paths[0][i];
  if(orders[day]){
   lastFill=day;target=orders[day][1];positions=new Map();
   for(const code of new Set([...pre.keys(),...Object.keys(target)])){
    const end=nav*(target[code]||0),fee=Math.abs(end-(pre.get(code)||0))*bp/10000;
    paid+=fee;flows.set(code,{gain:flows.get(code)?.gain??0,fee});
    if(end)positions.set(code,end);
   }
  }
  const holdings=[...positions].map(([code,value])=>({code,value,weight:value/nav,target:target[code]}));
  const delta=[...flows.values()].reduce((s,f)=>s+f.gain-f.fee,0);
  if(!Number.isFinite(nav)||nav<=0||!Number.isFinite(delta)||Math.abs(nav-(i?paths[0][i-1]:1)-delta)>1e-9||
     Math.abs(holdings.reduce((s,h)=>s+h.weight,0)-1)>1e-9)throw Error("Holdings do not reconcile on "+day);
  return {day,lastFill,nav,holdings,flows};
 });
 if(!Number.isFinite(paid)||Math.abs(paid-accounts[0].fees)>1e-9)throw Error("Daily fees do not reconcile.");
 return {sessions,paths,accounts,days};
};
