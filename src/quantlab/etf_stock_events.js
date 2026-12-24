"use strict";
globalThis.stockStudies??={};
stockStudies.events={
 "file": "RANK_EVENTS",
 "hash": "4c47b4905deca8b6fd5969f1cfcf35a9adf7ae52e27cb00220200739bbad80b7",
 "title": "Exit terms and unresolved evidence",
 "note": "100-case ranking snapshot. Later reviews may supersede these classifications. Gross estimates can include assumed elections or successor prices. Unresolved terms are withheld. Filing checks are research leads and cannot confirm ownership or cash receipt.",
 "labels": [
  "Ticker",
  "Last trade",
  "Exposure (bp)",
  "Status",
  "Effective",
  "Cash ($)",
  "Stock leg",
  "Review",
  "Filing checks",
  "Source"
 ],
 render(data,{choose,put,search,num}){
 const status=choose("Status","status",["Unresolved","All","estimated","review","basis","mark"]);
 const query=search();
 const rows=data.filter(r=>r.code.includes(query)).filter(r=>status==="All"||(status==="Unresolved"?r.status!=="estimated":r.status===status)).sort((a,b)=>b.mean_bp-a.mean_bp);
 for(const r of rows){
  const ok=r.status==="estimated";
  put(r.code,r.last_trade,num(r.mean_bp),r.status,ok?r.effective:"—",ok&&r.cash?r.cash:"—",ok&&r.successor?r.units+" × "+r.successor:"—",r.review||"—",r.checks,r.source);
 }
 return rows.length+" of "+data.length+" cases · "+rows.filter(r=>r.status!=="estimated").length+" unresolved. Copy the filing URL to check the source.";
 }
};
