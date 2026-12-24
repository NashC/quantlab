"use strict";
// Retrospective sector grouping of fund mandates from economic_groups.FAMILIES.
globalThis.signalSector=(()=>{
 const groups={
  Materials:"XME MNM XLB UYM VAW GDX NUGT DUST GDXJ JNUG JDST GDXX GDXS GDXU GOAU RING SGDM SGDJ GOEX AUMI SIL SILJ SLVP",
  Technology:"XLK VGT IYW ROM TECL TECS REW FTEC IGM SOXL SOXS SOXX SMH XSD USD PSI SSG",
  Financials:"XLF FAS FAZ UYG FINU SKF IYG VFH KRE DPST KBE KBWB IAT QABA",
  Health:"XLV CURE IYH RXL VHT FHLC IBB BIB BIS XBI LABU LABD PBE FBT BBH BBC BBP SBIO XPH PJP IHE PPH",
  Energy:"FTXN ERX ERY XLE IYE VDE FENY DIG DUG JHME PXI FXN XOP GUSH DRIP IEO OILU PXE OIH IEZ XES PXJ",
  Industrials:"XLI DUSL UXI VIS ITA DFEN XAR PPA",Utilities:"XLU IDU VPU UTSL UPW FUTY FXU PUI",
  Discretionary:"XLY WANT VCR IYC FDIS SCC RETL XRT RTH PMR",Staples:"XLP VDC IYK SZK",
  Property:"VNQ IYR DRN DRV URE REK SRS SCHH USRT XLRE FREL RWR ICF FRI REZ"
 };
 const lookup=new Map();
 for(const [name,codes] of Object.entries(groups))for(const code of codes.split(" "))lookup.set(code,name);
 return code=>lookup.get(code);
})();
globalThis.signalSectors=function(weights){
 const allocation={};let unknown=0;
 for(const [code,w] of Object.entries(weights)){
  const sector=signalSector(code);
  if(sector)allocation[sector]=(allocation[sector]||0)+w;
  else unknown+=w;
 }
 const [top,weight]=Object.entries(allocation).sort((a,b)=>b[1]-a[1])[0]||[null,null];
 return {allocation,top,leaders:Object.keys(allocation).filter(k=>Math.abs(allocation[k]-weight)<1e-12),weight,unknown};
};
