"use strict";
globalThis.signalFundYears=function(days,path){
 if(!days.length||days.length!==path.length)throw Error("Expected matching session dates.");
 const rows=[];
 let start=1;
 for(let i=0;i<days.length;i++){
  if(i+1<days.length&&days[i].slice(0,4)===days[i+1].slice(0,4))continue;
  rows.push({year:days[i].slice(0,4),change:path[i]/start-1});
  start=path[i];
 }
 return rows;
};
