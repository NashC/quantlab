"use strict";
globalThis.signalPeerMonth=function(index,menu,prefix,date){
 const members=date?menu.targets.equal[date]?.[1]:null;
 if(date&&!members)throw Error("Unknown eligibility date.");
 return index.filter(r=>r.code.startsWith(prefix)&&(!date||(Object.hasOwn(members,r.code)&&members[r.code]>0)));
};
