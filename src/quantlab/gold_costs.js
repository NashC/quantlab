function sensitivity(p,f){
 const box=add(root,"details","");
 add(box,"summary","Trading cost sensitivity");
 box.ontoggle=()=>{
  if(!box.open||box.querySelector("table"))return;
  const rates=[...new Set([0,5,10,25,p.bp])].sort((a,b)=>a-b);
  const rows=rates.map(bp=>{
   const q={...p,bp},s=continuousLeg(data,q),b=continuousLeg(data,q,f);
   if(s.reason||b.reason)return [bp,"Blocked","—","—"];
   return [bp+(bp===p.bp?" · selected":""),percent(s.nav-1),percent(b.nav-1),((s.nav-b.nav)*100).toFixed(2)];
  });
  add(box,"p","Both portfolios are recalculated at each cost. All other assumptions stay fixed.");
  table(box,[["bp per side","Strategy",f,"Gap (pp)"],...rows]);
 };
}
