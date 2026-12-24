"use strict";
// Retrospective family coverage from economic_groups.FAMILIES. Unmapped names stay eligible.
globalThis.signalFamily=(()=>{
 const groups=new Map();
 for(const line of `
TSLA TSLL TSLT TSLR TSL TSLP TSLY TSLS TSLQ TSDD
NVDA NVDL NVDU NVDX NVDY NVDD NVDQ
META FBL METU METD FBY
COIN CONL CONY CONI
AMZN AMZU AMZD AMZY AMZZ
AVGO AVGX AVL
GOOGL GGLL GOOX GGLS GOOL
AAPL AAPB AAPU AAPD APLY
PLTR PTIR PLTY PLTU
MSFT MSFU MSFD MSFO
NFLX NFLY NFLP
MSTR MSTY MSTU MSTX
BABA BABX
bitcoin BTC BITO BITC BITU BITX BTCL ARKA XBTF DEFI MAXI GBTC IBIT FBTC HODL EZBC ARKB BRRR BITB BTCO BTCW BITI
ether ETH ETHE ETHA FETH ETHU
crypto_equity WGMI BKCH FDIG BITQ SATO CRPT DAPP IBLC BLOK STCE
sp500 SPY IVV VOO SPLG SPYM SSO SH SDS SPXL UPRO SPXU SPXS SPDN SPYU
nasdaq100 QQQ QQQM QLD TQQQ PSQ QID SQQQ
dow DIA UDOW DDM DOG SDOW DXD
small_us SAA IWM UWM TNA TZA TWM URTY SRTY RWM
mid_us MDY IJH MVV UMDD MIDU MZZ
technology XLK VGT IYW ROM TECL TECS REW FTEC IGM
semis SOXL SOXS SOXX SMH XSD USD PSI SSG
financials XLF FAS FAZ UYG FINU SKF IYG VFH
banks KRE DPST KBE KBWB IAT QABA
industrial XLI DUSL UXI VIS
health XLV CURE IYH RXL VHT FHLC
biotech IBB BIB BIS XBI LABU LABD PBE FBT BBH BBC BBP SBIO
pharma XPH PJP IHE PPH
housing NAIL ITB XHB PKB
retail RETL XRT RTH PMR
discretionary XLY WANT VCR IYC FDIS SCC
staples XLP VDC IYK SZK
utilities XLU IDU VPU UTSL UPW FUTY FXU PUI
us_real_estate VNQ IYR DRN DRV URE REK SRS SCHH USRT XLRE FREL RWR ICF FRI REZ
mortgage_reit REML MORL MORT REM
energy_equity FTXN ERX ERY XLE IYE VDE FENY DIG DUG JHME PXI FXN
exploration XOP GUSH DRIP IEO OILU PXE
oil_services OIH IEZ XES PXJ
crude USO UCO SCO BNO DBO USL OILK
gas UNG UNL BOIL KOLD DGAZ UGAZ
gold IAU GLD GLDM DGP UGL GLL DZZ SGOL IAUM BAR AAAU DGL
silver SLV AGQ ZSL SIVR DBS
gold_miners GDX NUGT DUST GDXJ JNUG JDST GDXX GDXS GDXU GOAU RING SGDM SGDJ GOEX AUMI
silver_miners SIL SILJ SLVP
uranium URA URNM URNJ URAA
broad_commodities DBC PDBC COMT GSG GSP
materials XLB UYM VAW
clean_energy ICLN QCLN PBW PBD ACES CNRG
aerospace ITA DFEN XAR PPA
innovation ARKK TARK SARK
internet FDN WEBL WEBS PNQI
megacap_tech BULZ BERZ FNGO FNGS FNGD FNGG FNGU
vol_short_term SVXY VIXY UVXY TVIX SVIX VXX
vol_mid_term ZIV VXZ VIXM
long_treasury TLT TMF TMV TTT TBF TBT UBT VGLT EDV ZROZ
intermediate_treasury IEF TYD TYO UST PST VGIT SCHR
tips TIP SCHP LTPZ
high_yield HYG JNK SJB
us_aggregate AGG BND
emerging EEM EDC EDZ EUM EEV EET VWO
developed EFA DZK EFU EFZ
europe EURL EPV IEUR VGK
china FXI MCHI GXC YINN YANG XPP FXP YXI
china_a ASHR CHAU ASHS CNXT
china_internet KWEB CWEB CQQQ
brazil EWZ BRZU UBR BZQ EWZS BRF
india INDA INDL EPI INDY INP GLIN
korea EWY KORU
mexico EWW MEXX
russia RSX RUSL ERUS RSXJ
japan EWJ EWV EZJ DXJ HEWJ DBJP
latin_america ILF LBJ
yen FXY YCS
cannabis MJ MSOS MSOX YOLO
travel FLYU OOTO
medical_devices IHI XHE
health_services IHF XHS
industry_metals XME MNM
software IGV XSW
cloud WCLD SKYY CLOU CLDL
online_retail IBUY ONLN
defense_tech SHLD
transport IYT XTN TPOR
cyber HACK CIBR
municipal HYD HYMB
robotics ROBO BOTZ UBOT
natural_gas_equity FCG
solar TAN
palladium PALL
lithium LIT
euro EUO FXE
global_energy IXC
global_tech IXN
clean_metals REMX
genomics ARKG
ark_internet ARKW
fintech ARKF
autonomous ARKQ
turkey TUR
thailand THD
italy EWI
spain EWP
argentina ARGT
gasoline UGA
precious_mix CEF GLTR DBP
long_bond BLV VCLT
low_volatility SPLV USMV
china_financial CHIX
china_health CHIH
high_beta HIBL SPHB
tech_equal QTEC
small_health PSCH
health_momentum PTH
`.trim().split("\n")){
  const [name,...codes]=line.trim().split(/\s+/);
  for(const code of codes)groups.set(code,name);
 }
 return code=>groups.get(code);
})();
globalThis.signalWithinCap=function(code,selected,count){
 for(const classify of [signalSector,signalFamily]){
  const group=classify(code);
  if(group&&(1+selected.filter(k=>classify(k)===group).length)*5>2*count)return false;
 }
 return true;
};
