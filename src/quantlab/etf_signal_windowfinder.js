"use strict";
globalThis.signalFindWindow=async function(pack,text,looks,sizes,frequency,bp,pause){
 // Prefer the most recent end date among equal-length candidates.
 let tried=0;
 for(let span=10;span>=5;span--){
  for(let end=2020;end>=2010+span;end--){
   const start=end-span+1;
   await pause(++tried);
   let review;
   try{review=signalBasketReview(pack,text,looks,sizes,frequency,start,end,bp);}
   catch(e){if(e.message==="At least four complete years required.")continue;throw e;}
   if(review.empty||review.rows.some(r=>r.blocked))continue;
   if(review.controls.some(c=>c.spy.reason||c.equal.reason))continue;
   return {start,end,tried};
  }
 }
 return {tried};
};
