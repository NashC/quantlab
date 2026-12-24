"use strict";
// Dated daily targets from etf_dated.py and mandate_history.py. No backward extrapolation.
globalThis.signalGearing=function(day,weights,evidence){
 const known=new Map();
 if(day>="2018-02-28"){known.set("SVXY",-.5);known.set("UVXY",1.5);}
 if(day>="2020-04-01"){
  for(const k of ["BRZU","RUSL","NUGT","JNUG","ERX","GUSH"])known.set(k,2);
  for(const k of ["DUST","JDST","ERY","DRIP"])known.set(k,-2);
 }
 if(day>="2020-09-17"){known.set("UCO",2);known.set("SCO",-2);}
 if(day>="2020-10-01")known.set("SQQQ",-3);
 const conflicts=[];
 const flags=[];let inverse=0,leveraged=0,unknown=0;
 for(const [code,w] of Object.entries(weights)){
  const supplied=evidence.get(code)?.multiple,multiple=supplied??known.get(code);
  if(supplied!=null&&known.has(code)&&known.get(code)!==supplied){
   conflicts.push({code,archive:known.get(code),supplied});unknown+=w;continue;
  }
  if(multiple==null){unknown+=w;continue;}
  if(multiple<0)inverse+=w;
  if(Math.abs(multiple)>1)leveraged+=w;
  if(multiple<0||Math.abs(multiple)>1)flags.push({code,multiple,source:supplied==null?"Archive":evidence.get(code).source});
 }
 return {flags,conflicts,inverse,leveraged,unknown};
};
