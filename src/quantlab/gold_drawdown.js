function episode(x){
 let peak=1,at=-1,worst=0,start=-1,low=-1,level=1;
 x.path.forEach((v,i)=>{
  if(v>=peak){peak=v;at=i}
  if(1-v/peak>worst){worst=1-v/peak;start=at;low=i;level=peak}
 });
 if(low<0)return ["No decline","—","—","0"];
 const end=x.path.findIndex((v,i)=>i>low&&v>=level);
 return [start<0?"Before entry":x.days[start],x.days[low],end<0?"Still underwater":x.days[end],
  String((end<0?x.days.length:end)-start-1)];
}
function recovery(a,b,f){
 const box=add(root,"details","");
 add(box,"summary","Worst drawdown and recovery");
 table(box,[["Account","Peak","Trough","Recovered","Sessions below peak"],["Strategy",...episode(a)],[f,...episode(b)]]);
 add(box,"p","The latest equal peak starts the decline. The first recovery close ends it. Counts closing marks below the prior peak, including the trough. Unrecovered declines stop at the end of the test.");
}
