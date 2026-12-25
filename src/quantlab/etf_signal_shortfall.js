"use strict";
globalThis.signalFirstShortfall=function(panel,menu,rows){
 const found=[];
 for(const row of rows){
  if(!row.first)continue;
  const i=panel.days.indexOf(row.first);
  if(i<row.lookback||!menu.targets.equal[row.first])throw Error("Invalid shortfall date.");
  const members=menu.targets.equal[row.first][1];
  const absent=[],missing=[];
  for(const code of menu.requested){
   if(!Object.hasOwn(members,code)){absent.push(code);continue;}
   for(let j=i-row.lookback;j<i;j++){
    const value=panel.columns[code]?.[j];
    if(!Number.isFinite(value)||value<=-1){missing.push(code+" · "+panel.days[j]);break;}
   }
  }
  const valid=menu.requested.length-absent.length-missing.length;
  if(valid>=row.count)throw Error("Signal coverage differs from the preview.");
  found.push({date:row.first,through:panel.days[i-1],lookback:row.lookback,count:row.count,valid,absent,missing});
 }
 return found;
};
