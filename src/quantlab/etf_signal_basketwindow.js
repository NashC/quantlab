"use strict";
globalThis.signalWindowKey=function(text,start,end){
 const list=signalBasketKey(text);
 if(!Number.isInteger(start)||!Number.isInteger(end)||start<2011||end>2020||end-start<4)
  throw Error("Select at least five calendar years from 2011 through 2020, including warm-up.");
 return start===2011&&end===2020?list:"years:"+start+":"+end+":"+list;
};
globalThis.signalWindowSpec=function(key){
 const match=/^years:(\d{4}):(\d{4}):(list:.+)$/.exec(key);
 if(!match)return {start:2011,end:2020,key};
 const [,a,b,list]=match;
 if(signalWindowKey(list.slice(5),+a,+b)!==key)throw Error("Invalid study years.");
 return {start:+a,end:+b,key:list};
};
globalThis.signalWindowData=function(pack,key){
 const {start,end}=signalWindowSpec(key),source=pack.menus.broad,full=pack.panels[source.period];
 const {menu}=signalSubset(source,signalBasketList(key));
 const from=full.days.findIndex(d=>d.startsWith(start+"-")),to=full.days.findLastIndex(d=>d.startsWith(end+"-"))+1;
 if(from<0||to<=from)throw Error("No sessions for those study years.");
 const dates=Object.keys(source.counts).filter(d=>d>=full.days[from]&&d<=full.days[to-1]);
 const pick=obj=>Object.fromEntries(dates.map(d=>[d,obj[d]]));
 const columns=Object.fromEntries([...new Set([...menu.requested,"SPY"])].map(k=>[k,full.columns[k].slice(from,to)]));
 const counts=pick(source.counts);
 return {panel:{days:full.days.slice(from,to),columns},base:{...source,counts},
  menu:{...menu,counts,targets:{equal:pick(menu.targets.equal)}}};
};
