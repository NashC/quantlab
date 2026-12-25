"use strict";
globalThis.signalScorecard=function(panel,menu,plan,fold,valuation,bp){
 const sample={days:panel.days.slice(plan.from,plan.to+1),columns:panel.columns,offset:plan.from};
 const [selected,equal,spy]=fold.results;
 const compact=(id,name,result)=>{
  const {path,...metrics}=result;
  return result.reason?{id,name,reason:result.reason}:{id,name,net:metrics};
 };
 const rows=[compact("SPY","SPY buy and hold",spy),compact("Equal","Equal universe",equal),
  compact("Selected",fold.winner.rule==="momentum"?"Relative momentum":"Selected low volatility",selected)];
 function add(id,item){
  const {name,orders,reason}=item;
  if(reason){rows.push({id,name,reason});return;}
  try{
   const net=replayTargets(sample,orders,valuation,bp);
   rows.push({...compact(id,name,net),orders,switches:item.switches,fills:item.fills});
  }catch(e){rows.push({id,name,reason:e.message});}
 }
 for(const item of [...signalPassive(panel,menu,plan),...signalAlternatives(panel,menu,plan,fold.winner)])add(item.name,item);
 const screen=fold.variants.find(x=>x.name==="Correlation");
 const sized=signalControlOrders(panel,plan,fold).find(x=>x.name==="Combined");
 const target=fold.ladder.find(x=>x.name==="Combined"&&x.target===.10&&x.reserve==="Idle");
 rows.push({id:"Screened",name:"Correlation screen",net:screen?.net,reason:screen?.reason});
 add("Sized",{...sized,name:"Screen + inverse volatility"});
 rows.push({id:"Targeted",name:"Screen + sizing + 10% target",net:target?.net,reason:target?.reason});
 return {rows,bridge:signalBridge(rows)};
};
globalThis.signalStandings=function(folds){
 const windows=folds.map(f=>f.scorecard?.rows||[]);
 const names=new Map(windows.flat().map(x=>[x.id,x.name]));
 function median(v){
  v.sort((a,b)=>a-b);
  return v.length?(v[Math.floor(v.length/2)]+v[Math.floor((v.length-1)/2)])/2:null;
 }
 const summary=Array.from(names,([id,name])=>{
  const valid=windows.map(w=>w.find(x=>x.id===id)?.net).filter(Boolean);
  const edges=windows.flatMap(w=>{
   const a=w.find(x=>x.id===id)?.net,b=w.find(x=>x.id==="SPY")?.net;
   return Number.isFinite(a?.cagr)&&Number.isFinite(b?.cagr)?[a.cagr-b.cagr]:[];
  });
  return {id,name,n:valid.length,matched:edges.length,wins:edges.filter(v=>v>1e-12).length,
   cagr:median(valid.map(x=>x.cagr)),vol:median(valid.map(x=>x.volatility)),fees:median(valid.map(x=>x.fees)),
   drawdown:valid.length?Math.max(...valid.map(x=>x.drawdown)):null,edge:median(edges),
   worst:edges.length?Math.min(...edges):null};
 });
 const rounded=v=>Math.round(v*1e12);
 const complete=summary.filter(r=>r.matched===folds.length).sort((a,b)=>rounded(b.worst)-rounded(a.worst)||rounded(b.edge)-rounded(a.edge));
 let rank=0;
 for(const [i,r] of complete.entries()){
  const p=complete[i-1];
  if(!p||rounded(p.worst)!==rounded(r.worst)||rounded(p.edge)!==rounded(r.edge))rank=i+1;
  r.rank=rank;
 }
 return [...complete,...summary.filter(r=>!r.rank)];
};
