"use strict";
// One account per leg from the opening close through the final mark.
globalThis.continuousLeg=function(data,p,fund=null){
 const {first,last,count,rule,policy,bp}=p;
 if(data.universe&&policy!=="strict")throw Error("ETF runs require strict prices.");
 if(!Number.isInteger(first)||!Number.isInteger(last)||first<0||last<first||last>=data.quarters.length||
    !Number.isInteger(count)||count<1||count>10||!["strict","cash","gross"].includes(policy)||
    !Number.isFinite(bp)||bp<0||bp>100||!Object.hasOwn(data.quarters[first].picks,rule)||
    (fund!==null&&!Object.hasOwn(data.funds,fund)))throw Error("Check strategy, benchmark and date range.");
 const orders={},columns={},days=[],log=[],path=[],marks=[];
 let held=new Map();
 const blocked=(code,day,why)=>({reason:code+" · "+day+" · "+why});
 for(let index=first;index<=last;index++){
  const q=data.quarters[index],day=q.days[0],offset=days.length;
  if(!q.days.length||q.days.some((d,i)=>d>"2020-12-31"||(i&&d<=q.days[i-1]))||q.signal>=day||(offset&&q.signal!==days.at(-1)))throw Error("Signal calendar mismatch");
  days.push(...q.days);
  const picks=fund?[[data.funds[fund],fund]]:q.picks[rule].slice(0,count);
  if(picks.length!==(fund?1:count)||new Set(picks.map(x=>x[0])).size!==picks.length)
   throw Error("Incomplete or duplicate selection");
  // Existing positions must be valued at the fill before the new trades.
  for(const [id,code] of held){
   const previous=columns[id][offset];
   if(!Number.isFinite(previous))return blocked(code,day,"missing rebalance price");
   if(q.tape[id]&&q.tape[id][0]!==previous)throw Error("Inconsistent boundary price");
  }
  if(!fund||!offset){
   const target={},cash=[],next=new Map();
   for(const [id,code] of picks){
    if(q.tape[id][0]===null){
     if(policy==="strict"||fund)return blocked(code,day,"missing entry");
     cash.push(code);continue;
    }
    next.set(id,code);
    target[id]=1/picks.length;
   }
   if(!next.size)return blocked("Portfolio",day,"no executable entries");
   held=next;
   orders[day]=[q.signal,target];
   log.push({day,signal:q.signal,filled:[...held.values()],cash});
  }
  let failure=null;
  for(const [id,code] of held){
   const series=q.tape[id];
   const col=columns[id]??=[];
   for(let j=0;j<q.days.length;j++){
    let r=series[j];
    if(r===null&&policy==="gross"&&!fund&&j>0&&!(index===last&&j===q.days.length-1)){
     const candidate=q.cash.find(m=>m[0]===id&&m[1]===j);
     if(candidate){r=candidate[2];marks.push({day:q.days[j],code});}
    }
    if(!Number.isFinite(r)||r<=-1){
     if(!failure||j<failure.j)failure={j,code};
     break;
    }
    col[offset+j]=r;
   }
   if(index<last)col[days.length]=series[q.days.length];
  }
  if(failure)return blocked(failure.code,q.days[failure.j],"missing price or unresolved exit");
 }
 const account=replayTargets({days,columns},orders,"strict",bp,path,true);
 if(account.reason)return {reason:account.reason};
 return {...account,log,path,days,marks};
};
