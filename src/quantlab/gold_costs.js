function sensitivity(p,f){
 const box=add(root,"details","");
 add(box,"summary","Trading cost sensitivity");
 box.ontoggle=()=>{
  if(!box.open||box.querySelector("table"))return;
  const rates=[...new Set([0,5,10,25,p.bp])].sort((a,b)=>a-b);
  let gross;
  const rows=rates.map(bp=>{
   const q={...p,bp},s=continuousLeg(data,q),b=continuousLeg(data,q,f);
   if(s.reason||b.reason)return [bp,"Blocked","—","—","—"];
   if(bp===0)gross=s.nav;
   return [bp+(bp===p.bp?" · selected":""),percent(s.nav-1),percent(b.nav-1),((s.nav-b.nav)*100).toFixed(2),usd((gross-s.nav)*10000)];
  });
  add(box,"p","Both portfolios are recalculated at each cost. Drag is the strategy’s ending value lost to costs on $10,000, including compounding.");
  table(box,[["bp per side","Strategy",f,"Gap (pp)","Drag vs zero"],...rows]);
 };
}
