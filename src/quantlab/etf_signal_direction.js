"use strict";
// Exclude initial costs from the classification of market direction.
globalThis.signalDirection=function(a,spy){
 if(!a?.path?.length||a.path.length!==spy?.path?.length||
    !a.path.every(Number.isFinite)||!spy.path.every(Number.isFinite))return null;
 const entry=a.path[0]-spy.path[0],parts={entry,up:0,down:0,flat:0};
 for(let i=1;i<a.path.length;i++){
  const change=spy.path[i]-spy.path[i-1];
  const key=change>0?"up":change<0?"down":"flat";
  parts[key]+=a.path[i]-a.path[i-1]-change;
 }
 return parts;
};
