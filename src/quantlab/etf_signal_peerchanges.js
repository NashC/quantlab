"use strict";
globalThis.signalPeerChanges=function(menu){
 let previous=new Set();
 const changes=[];
 for(const day of Object.keys(menu.targets.equal).sort()){
  const weights=menu.targets.equal[day][1];
  const active=new Set(Object.keys(weights).filter(k=>weights[k]>0));
  const entered=[...active].filter(k=>!previous.has(k)).sort();
  const left=[...previous].filter(k=>!active.has(k)).sort();
  if(!changes.length||entered.length||left.length)changes.push({day,count:active.size,entered,left});
  previous=active;
 }
 return changes;
};
