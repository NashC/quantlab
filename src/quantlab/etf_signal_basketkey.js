"use strict";
globalThis.signalBasketKey=function(text){
 if(typeof text!=="string")throw Error("Enter ETF tickers.");
 const names=text.trim().toUpperCase().split(/[\s,]+/).sort();
 if(!text.trim()||text.length>1200||names.join(' ').length>1200||names.length>100||names.some(k=>!k)||new Set(names).size!==names.length)
  throw Error("Choose 1–100 distinct ETF tickers.");
 return "list:"+names.join(" ");
};
globalThis.signalBasketList=function(key){
 if(key.startsWith("years:"))key=signalWindowSpec(key).key;
 if(!key.startsWith("list:"))return null;
 if(signalBasketKey(key.slice(5))!==key)throw Error("Invalid saved basket.");
 return key.slice(5);
};
