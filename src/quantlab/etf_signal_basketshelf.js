"use strict";
globalThis.mountBasketShelf=function(parent,pack,field,add){
 const prefix="quantlab.basket.v1."+signalDataHash+".";
 const save=add("button","Save basket locally",parent),note=add("p","",parent),list=add("div","",parent);
 save.type="button";
 function refresh(){
  list.replaceChildren();
  try{
   for(const k of Object.keys(localStorage).filter(k=>k.startsWith(prefix)).sort()){
    const text=k.slice(prefix.length);
    const row=add("div","",list);
    const use=add("button","Load basket · "+text,row),remove=add("button","Delete basket",row);
    use.type=remove.type="button";
    use.onclick=()=>{
     try{
      if(signalBasketKey(text)!=="list:"+text)throw Error("Invalid basket.");
      if(localStorage.getItem(k)!=="1"){refresh();throw Error("Basket changed or removed. Check the refreshed list.");}
      signalSubset(pack.menus.broad,text);
      field.value=text;field.dispatchEvent(new Event("input"));note.textContent="Basket loaded.";
     }catch(e){note.textContent=e.message;}
    };
    remove.onclick=()=>{
     try{localStorage.removeItem(k);refresh();note.textContent="Basket removed.";}
     catch{note.textContent="Could not remove basket.";}
    };
   }
  }catch{note.textContent="Local storage unavailable.";}
 }
 save.onclick=()=>{
  try{
   const key=signalBasketKey(field.value);
   signalSubset(pack.menus.broad,key.slice(5));
   localStorage.setItem(prefix+key.slice(5),"1");refresh();note.textContent="Ticker list saved in this browser.";
  }catch(e){note.textContent=e.message;}
 };
 refresh();
 return ()=>{note.textContent="";};
};
