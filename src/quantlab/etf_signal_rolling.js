"use strict";
// Month-end to month-end comparisons from uninterrupted net wealth.
globalThis.signalRolling=function(days,path,reference,months){
 if(![36,60].includes(months)||path.length!==days.length||reference.length!==days.length)
  throw Error("Rolling paths must have aligned sessions.");
 const ends=new Map(),rows=[];
 const index=d=>Number(d.slice(0,4))*12+Number(d.slice(5,7));
 for(let i=0;i<days.length;i++){
  if(!Number.isFinite(path[i])||!Number.isFinite(reference[i])||path[i]<=0||reference[i]<=0||
     !Number.isFinite(Date.parse(days[i]))||i&&(days[i]<=days[i-1]||index(days[i])-index(days[i-1])>1))
   throw Error("Rolling windows need positive wealth and consecutive months.");
  if(i+1<days.length&&index(days[i+1])===index(days[i]))continue;
  const k=index(days[i]),j=ends.get(k-months);
  ends.set(k,i);
  if(j===undefined)continue;
  const power=365.25*86400000/(Date.parse(days[i])-Date.parse(days[j]));
  const cagr=(path[i]/path[j])**power-1,spy=(reference[i]/reference[j])**power-1;
  rows.push({start:days[j],end:days[i],cagr,spy,edge:cagr-spy});
 }
 const ordered=rows.slice().sort((a,b)=>a.cagr-b.cagr);
 return {months,low:ordered[0]??null,high:ordered.at(-1)??null,rows,wins:rows.filter(r=>r.edge>1e-12).length,
  worst:rows.length?Math.min(...rows.map(r=>r.cagr)):null,
  best:rows.length?Math.max(...rows.map(r=>r.cagr)):null};
};
