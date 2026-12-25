"use strict";
globalThis.signalFundYears=function(days,path){
 if(!days.length||days.length!==path.length)throw Error("Expected matching session dates.");
 const rows=[];
 let start=1,first=0;
 for(let i=0;i<days.length;i++){
  if(!Number.isFinite(path[i])||path[i]<=0||!/^\d{4}-\d{2}-\d{2}$/.test(days[i])||
     !Number.isFinite(Date.parse(days[i]))||new Date(days[i]).toISOString().slice(0,10)!==days[i]||
     days[i]>"2020-12-31"||(i&&days[i]<=days[i-1]))throw Error("Invalid annual series.");
  if(i+1<days.length&&days[i].slice(0,4)===days[i+1].slice(0,4))continue;
  rows.push({first:days[first],last:days[i],year:days[i].slice(0,4),change:path[i]/start-1});
  start=path[i];first=i+1;
 }
 return rows;
};
