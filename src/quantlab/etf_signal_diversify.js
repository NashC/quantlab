"use strict";
// Freeze the original training winner. Each alternative maintains its own incumbents.
globalThis.signalDiversify=function(panel,plan,ranking,fold,evidence,valuation,bp){
 const base=fold.results[0],{count,buffer}=fold.winner;
 if(base.reason)return [];
 const variants=["Mapped cap","Correlation","Known exclusions","Verified only","Combined"].map(name=>({name,orders:{},changes:0,unknown:0,unmapped:0}));
 for(const [fill,[signal,original]] of Object.entries(plan.targets)){
  const scores=ranking.get(fill),index=panel.days.indexOf(fill);
  const product=signalProductFilter(fill,evidence.get(signal)||new Map());
  const decorrelated=signalCorrelationFilter(panel,index);
  for(const v of variants){
   if(v.reason)continue;
   const all=v.name==="Combined",strict=v.name==="Verified only";
   if(count<3&&(all||v.name==="Mapped cap")){
    v.reason="40% cap needs at least three positions";continue;
   }
   const keep=scores.slice(0,count+buffer).filter(x=>v.last?.has(x.code));
   const picked=[];
   for(const {code} of [...keep,...scores]){
    if(picked.includes(code))continue;
    if((all||v.name==="Mapped cap")&&!signalWithinCap(code,picked,count))continue;
    if((all||v.name==="Correlation")&&!decorrelated(code,picked))continue;
    if(all||strict||v.name==="Known exclusions"){
     const state=product(code);
     if(state!=="allowed"&&(strict||state!=="unknown"))continue;
    }
    picked.push(code);
    if(picked.length===count)break;
   }
   if(picked.length<count){
    v.reason=fill+" · only "+picked.length+" of "+count+" eligible";continue;
   }
   v.last=new Set(picked);
   if(picked.some(k=>!Object.hasOwn(original,k)))v.changes++;
   v.unknown+=picked.filter(k=>product(k)==="unknown").length;
   v.unmapped+=picked.filter(k=>!signalSector(k)&&!signalFamily(k)).length;
   v.orders[fill]=[signal,Object.fromEntries(picked.map(k=>[k,1/count]))];
  }
 }
 const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
 return variants.map(({name,orders,changes,reason,unknown,unmapped})=>{
  if(reason)return {name,reason};
  const net=replayTargets(sample,orders,valuation,bp);
  if(net.reason)return {name,reason:net.reason};
  const slots=Object.keys(orders).length*count;
  return {name,orders,changes,unknown:unknown/slots,unmapped:unmapped/slots,net,edge:net.cagr-base.cagr,
   relief:base.drawdown-net.drawdown};
 });
};
