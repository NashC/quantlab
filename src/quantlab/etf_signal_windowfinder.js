"use strict";
globalThis.signalFindWindow=async function(pack,text,looks,sizes,frequency,bp,pause,fixed){
 // Prefer the most recent end date among equal-length candidates.
 let tried=0;
 const failed={warmup:0,membership:0,signals:0,benchmarks:0};
 for(let span=10;span>=5;span--){
  for(let end=2020;end>=2010+span;end--){
   const start=end-span+1;
   await pause(++tried);
   let review;
   try{review=signalBasketReview(pack,text,looks,sizes,frequency,start,end,bp,fixed);}
   catch(e){if(e.code==="SHORT_WINDOW"){failed.warmup++;continue;}throw e;}
   if(review.empty){failed.membership++;continue;}
   if(review.rows.some(r=>r.blocked)){failed.signals++;continue;}
   if(review.controls.some(c=>c.spy.reason||c.equal.reason)){failed.benchmarks++;continue;}
   return {start,end,tried};
  }
 }
 return {tried,failed};
};
