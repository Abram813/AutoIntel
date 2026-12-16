"""Conservative search enrichment for seller-written model labels.

Keep the original label for the trained estimator. Model aliases are scoped by
manufacturer, longest-first; trims are explicit words in the remaining text,
not inferred from price, year, engine, or drivetrain. Unrecognized text stays
available for keyword search and is never presented as a verified trim.
"""
from __future__ import annotations
from functools import lru_cache
import re

UNKNOWN_MODEL = "unclassified"
UNKNOWN_TRIM = "unknown"

# A | separates model families; = introduces comma-separated spelling aliases.
# Families with a modifier in the actual model name are recognized before the
# shorter family (e.g. Rogue Sport, Bronco Sport, Outlander Sport, Santa Fe Sport).
MODELS = {
    "acura":"mdx|rdx|tlx|tl|tsx|ilx|integra|rlx|rl|nsx|zdx|rsx|cl",
    "alfa-romeo":"giulia=romeo giulia|stelvio=romeo stelvio|tonale=romeo tonale|spider=romeo spider|4c=romeo 4c|164|gtv",
    "aston-martin":"vantage=martin vantage,martin v8 vantage,v8 vantage|dbx=martin dbx|db9=martin db9|db11=martin db11|db7=martin db7|db12=martin db12|rapide=martin rapide|vanquish=martin vanquish|dbs=martin dbs",
    "audi":"a3|a4|a5|a6|a7|a8|s3|s4|s5|s6|s7|s8|rs3=rs 3|rs4=rs 4|rs5=rs 5|rs6=rs 6|rs7=rs 7|q3|q4|q5|q7|q8|sq5|sq7|sq8|tt|tts|tt rs|r8|e-tron=etron|allroad|a4 allroad|a6 allroad",
    "bmw":"1 series=1-series|2 series=2-series|3 series=3-series|4 series=4-series|5 series=5-series|6 series=6-series|7 series=7-series|8 series=8-series|x1|x2|x3|x4|x5|x6|x7|z3|z4|m2|m3|m4|m5|m6|m8|i3|i4|i5|i7|i8|ix|ix3|128i|135i|228i|230i|320i|323i|325i|328i|330i|335i|340i|428i|430i|435i|440i|525i|528i|530i|535i|540i|545i|550i|645ci|650i|740i|750i|760li|m340i|m440i|m550i",
    "buick":"encore gx|encore|enclave|envision|lacrosse=la crosse|verano|regal|lucerne|lesabre=le sabre|park avenue|century|rendezvous|rainier|electra|riviera|cascada|envista",
    "cadillac":"escalade esv|escalade ext|escalade|cts|ct4|ct5|ct6|srx|xt4|xt5|xt6|deville=de ville|xts|dts|ats|eldorado|seville|fleetwood|xtr|lyriq",
    "chevrolet":"silverado 1500=silverado 1500 ltd|silverado 2500hd=silverado 2500 hd,silverado 2500|silverado 3500hd=silverado 3500 hd,silverado 3500|silverado|equinox|tahoe|corvette|malibu|traverse|cruze|colorado|impala|camaro|suburban|trailblazer=trail blazer|blazer|trax|sonic|spark|volt|bolt euv|bolt ev|bolt|avalanche|express 1500|express 2500|express 3500|express|s10=s-10|c10=c-10|k10=k-10|c/k 1500|astro|cobalt|hhr|uplander|captiva|caprice|monte carlo|cavalier|lumina",
    "chrysler":"pacifica|300|200|town & country=town and country,town country|pt cruiser|voyager|sebring|crossfire|aspen|concorde|lhs|new yorker|lebaron",
    "datsun":"280zx=280 zx|280z=280 z|260z|240z|720|510",
    "dodge":"grand caravan|caravan|charger|durango|challenger|journey|dakota|ram 1500=ram1500|ram 2500=ram2500|ram 3500=ram3500|ram|caliber|avenger|dart|nitro|magnum|neon|viper|stratus|intrepid|stealth|sprinter|hornet",
    "ferrari":"california t|california|roma|308=308gts,308 gts|328|360|456|458|488|612|f430|f8|portofino|ff|gtc4lusso|812",
    "fiat":"500x=500 x|500l=500 l|500e=500 e|500c=500 c|500|124 spider|124",
    "ford":"f-150=f150,f 150|f-250=f250,f 250|f-350=f350,f 350|f-450=f450,f 450|f-550=f550,f 550|escape|explorer|mustang mach-e=mustang mach e,mach e|mustang|fusion|edge|ranger|focus|expedition max|expedition|bronco sport|bronco|maverick|transit connect|transit 150|transit 250|transit 350|transit|e-150=e150|e-250=e250|e-350=e350|e-450=e450|econoline|taurus|fiesta|flex|freestyle|freestar|c-max=c max|contour|crown victoria|thunderbird|excursion|windstar|aerostar|probe|escort|tempo|f-100=f100|f-150 lightning=lightning",
    "gmc":"sierra 1500|sierra 2500hd=sierra 2500 hd,sierra 2500|sierra 3500hd=sierra 3500 hd,sierra 3500|sierra|acadia|terrain|yukon xl|yukon|canyon|savana 1500|savana 2500|savana 3500|savana|envoy|jimmy|sonoma|c/k|hummer ev|hummer",
    "harley-davidson":"street glide|road glide|road king=roadking|sportster|tri glide=tri-glide|v-rod=vrod|softail|dyna|fat boy|electra glide|heritage|low rider",
    "honda":"accord|civic|cr-v=crv,cr v|odyssey|pilot|fit|hr-v=hrv,hr v|ridgeline|passport|element|insight|cr-z=crz|s2000|prelude|del sol|crosstour|clarity|prologue|integra",
    "hyundai":"sonata|elantra gt|elantra|tucson|santa fe sport|santa fe xl|santa fe|accent|veloster|palisade|kona|ioniq 5=ioniq5|ioniq 6=ioniq6|ioniq|genesis coupe|genesis|equus|azera|venue|santa cruz|tiburon|veracruz|entourage",
    "infiniti":"qx60|qx80|qx50|qx56|qx30|qx70|qx4|q50|q60|q70|q45|g37|g35|g25|fx35|fx37|fx45|fx50|jx35|m35|m37|m45|m56|ex35|ex37|i30|i35",
    "jaguar":"f-pace=f pace,fpace|e-pace=e pace,epace|i-pace=i pace,ipace|f-type=f type|xf|xe|xj8|xj|xk8|xkr|xk|xjs|x-type=x type|s-type=s type",
    "jeep":"wrangler unlimited|wrangler|grand cherokee l|grand cherokee|cherokee|compass|renegade|patriot|liberty|gladiator|commander|wagoneer|grand wagoneer|cj7=cj-7|cj5=cj-5",
    "kia":"soul|sorento|forte|optima|sportage|rio|telluride|sedona|carnival|k5=k 5|k4=k 4|stinger|seltos|niro|ev6=ev 6|ev9=ev 9|cadenza|k900|amanti|spectra|borrego|rondo",
    "land rover":"range rover sport=sport,ranger sport|range rover evoque=evoque|range rover velar=velar|range rover=rangerover|discovery sport|discovery|defender|lr2|lr3|lr4|freelander",
    "rover":"range rover sport=sport,ranger sport|range rover evoque=evoque|range rover velar=velar|range rover=rangerover|discovery sport|discovery|defender 110|defender 90|defender|lr2|lr3|lr4|freelander",
    "lexus":"rx 350=rx350|rx 350h=rx350h|rx 330=rx330|rx 300=rx300|rx 400h=rx400h|rx 450h=rx450h|rx 500h=rx500h|rx|es 250=es250|es 300h=es300h|es 300=es300|es 330=es330|es 350=es350|es|is 250=is250|is 300=is300|is 350=is350|is 500=is500|is|gx 460=gx460|gx 470=gx470|gx 550=gx550|gx|ls 400=ls400|ls 430=ls430|ls 460=ls460|ls 500=ls500|ls|gs 300=gs300|gs 350=gs350|gs 450h=gs450h|gs|lx 470=lx470|lx 570=lx570|lx 600=lx600|lx|nx 200t=nx200t|nx 300=nx300|nx 350=nx350|nx|ux 250h=ux250h|ux|ct 200h=ct200h|ct|rc 350=rc350|rc|lc 500=lc500|lc|sc 430=sc430|sc",
    "lincoln":"mkz|mks|mkx|mkc|mkt|navigator l|navigator|town car|nautilus|aviator|continental|corsair|blackwood|mark lt|mark viii",
    "mazda":"mazda3=3,mazda 3|mazda6=6,mazda 6|mazda2=2,mazda 2|mazda5=5,mazda 5|cx-3=cx3|cx-30=cx30|cx-5=cx5|cx-50=cx50|cx-7=cx7|cx-9=cx9|cx-70=cx70|cx-90=cx90|mx-5 miata=mx5 miata,mx-5,miata,mx5|rx-7=rx7|rx-8=rx8|protege|b-series|tribute|mpv|millenia",
    "mercedes-benz":"c-class=c class|e-class=e class|s-class=s class|a-class=a class|b-class=b class|cla-class=cla class,cla|cls-class=cls class,cls|gl-class=gl class,gl|gla-class=gla class,gla|glb-class=glb class,glb|glc-class=glc class,glc|gle-class=gle class,gle|gls-class=gls class,gls|glk-class=glk class,glk|g-class=g class|m-class=m class|sl-class=sl class,sl|slk-class=slk class,slk|slc-class=slc class,slc|clk-class=clk class,clk|sprinter 1500|sprinter 2500|sprinter 3500|sprinter|metris|eqs|eqe|eqb|c300|c250|c230|c320|c350|e350|e300|e320|e400|e450|s550|s500|s580|ml350|ml320|ml500|gl450|gl550|gle350|glc300|gla250|cla250",
    "mercury":"grand marquis|mountaineer|mariner|sable|milan|cougar|montego|monterey|villager",
    "mini":"cooper countryman=countryman,countryman cooper|cooper clubman=clubman|cooper convertible|cooper hardtop=hardtop|cooper|paceman|roadster|coupe",
    "mitsubishi":"outlander sport|outlander phev|outlander|lancer evolution|lancer|mirage g4|mirage|eclipse cross|eclipse|galant|endeavor|montero sport|montero|raider|3000gt|diamante",
    "morgan":"+8",
    "nissan":"altima|rogue sport|rogue|sentra|pathfinder|frontier|murano|versa note|versa|maxima|titan xd|titan|armada|leaf|kicks|juke|quest|xterra|350z|370z|z|gt-r=gtr|ariya|nv200|nv1500|nv2500|nv3500|nv|cube|pickup",
    "pontiac":"g6|g5|g8|vibe|firebird|grand prix|solstice|gto|bonneville|torrent|grand am|montana|sunfire|aztek|trans am",
    "porsche":"cayenne|macan|911|boxster|panamera|cayman|taycan|718 boxster|718 cayman|944|928|968",
    "ram":"1500 classic|1500|2500|3500|4500|5500|promaster city|promaster 1500|promaster 2500|promaster 3500|promaster|dakota|c/v",
    "saturn":"vue|ion|sky|outlook|aura|sl1|sl2|sc1|sc2|sw1|sw2|l200|l300|relay|astra",
    "subaru":"outback|forester|impreza|xv crosstrek=crosstrek xv|crosstrek|legacy|wrx sti|wrx|ascent|brz|baja|tribeca|solterra",
    "tesla":"model 3=3|model y=y|model s=s|model x=x|cybertruck|roadster",
    "toyota":"camry|corolla cross|corolla hatchback|corolla|tacoma|rav4=rav 4|prius prime|prius v|prius c|prius|sienna|highlander|grand highlander|4runner=4 runner|tundra|avalon|venza|sequoia|land cruiser=landcruiser|fj cruiser|c-hr=chr|yaris|matrix|celica|supra|mr2|solara|echo|tercel|pickup|crown|bZ4x=bz4x",
    "volkswagen":"jetta|tiguan|passat|beetle|atlas cross sport|atlas|golf gti=gti|golf r|golf sportwagen|golf alltrack|golf|touareg|taos|id.4=id4,id 4|e-golf=egolf|rabbit|eos|cc|arteon|polo|routan|eurovan",
    "volvo":"xc90=xc 90|xc60=xc 60|xc70=xc 70|xc40=xc 40|s60|s80|s90|s40|v70|v60|v90|v50|c30|c70|ex30|ex90|240|740|850|940|960",
}

# Trim labels are not inferred from engine, body type or drive configuration.
# Longer phrases take precedence over a component of the same phrase.
COMMON = "base|sport special edition|sport touring|touring|limited edition|limited|premium plus|premium luxury|premium|platinum|signature|select|preferred|performance|luxury|sport|special edition|edition one"
MAKE_TRIMS = {
    "honda":"ex-l=exl,ex l|ex-t=ext,ex t|lx-p=lxp,lx p|lx-s=lxs,lx s|sport-l=sport l|sport special edition=sport se|sport touring|sport|touring|special edition|base|type r|black edition|elite|trailsport=trail sport|rtl-e=rt le,rtle|rtl-t=rt lt,rtlt|rtl|rt|se|ex|lx|dx|vp|si",
    "toyota":"trd pro|trd off-road premium=trd off road premium|trd off-road=trd off road|trd sport|trd|nightshade|woodland edition|capstone|1794 edition=1794|limited platinum|venture|trail edition|sr5 premium|sr5|sr|xse|xle premium|xle|le eco|le|se nightshade|se|l|xl|ce|s|xrs|gr|trd prerunner",
    "ford":"king ranch|titanium|lariat|xlt|xl|st-line=st line|st|rs|raptor r|raptor|shelby gt500|shelby gt350|mach 1|gt premium|gt|ecoboost premium|ecoboost|sel|se|ses|s|limited|active|outer banks|badlands|black diamond|big bend|wildtrak|tremor|timberline",
    "chevrolet":"high country|rst|lt trail boss|custom trail boss|trail boss|custom|ltz|lt1|lt|ls|z71|z06|zr1|zr2|2ss|1ss|ss|rs|2lt|1lt|work truck=wt|premier|redline|activ",
    "gmc":"denali ultimate|denali|at4x|at4|elevation|slt|sle|sl|pro",
    "nissan":"platinum reserve|pro-4x=pro 4x,pro4x|pro-x=pro x|midnight edition|nismo|sl|sv|sr|s|xe|se|le|platinum",
    "subaru":"wilderness|limited xt|touring xt|onyx edition xt|onyx edition|premium|limited|touring|sport|base|sti",
    "hyundai":"calligraphy|ultimate|limited|sel convenience|sel|se|gls|gle|gl|value edition|n line=n-line|n|blue|eco|xrt|night",
    "kia":"sx prestige x-pro=sx prestige x pro|sx prestige|sx|ex premium|ex|lx|lxs|s|gt-line=gt line|gt|x-line=x line|x-pro=x pro|sxl|wind|land|light|wave",
    "jeep":"rubicon x|rubicon|sahara|sport s|willys|freedom edition|trailhawk|trackhawk|summit reserve|summit|overland|laredo|latitude plus|latitude|limited|altitude|high altitude|mojave x|mojave|renegade",
    "dodge":"r/t=r t,rt|srt hellcat redeye|srt hellcat|srt 392|srt|scat pack|sxt plus|sxt|se|gt plus|gt|crew|citadel|crossroad|express|big horn|laramie|st",
    "ram":"limited longhorn|longhorn|laramie longhorn|laramie|big horn=big-horn,bighorn|lone star|tradesman|express|rebel|trx|warlock|night edition|slt|st|power wagon|sport",
    "chrysler":"touring l plus|touring l|touring|limited|pinnacle|select|lx|s|c|sport|anniversary edition",
    "mazda":"grand touring reserve|grand touring|touring|sport|signature|carbon edition|carbon turbo|turbo premium plus|turbo premium|preferred plus|preferred|premium plus|premium|select|i touring|s touring|club|club edition",
    "acura":"a-spec=a spec|type s|type r|technology package=tech package,w/tech,w tech,tech pkg,technology,tech|advance package=advance,adv pkg|entertainment package|premium|base",
    "lexus":"f sport performance|f sport handling|f sport|ultra luxury|luxury|premium plus|premium|executive|crafted line|black line",
    "bmw":"m sport=m-sport|sport line|luxury line|shadowline|xline|competition|alpina|m performance|m50i|m40i",
    "mercedes-benz":"amg line|amg|avantgarde|exclusive|sport|luxury|premium|night edition",
    "audi":"premium plus|prestige|premium|s line=s-line|technik|progressiv",
    "volkswagen":"r-line=r line|sel premium|sel|se|s|wolfsburg edition|autobahn|sportwagen|sport|launch edition|gli",
    "volvo":"ultimate|plus|core|inscription expression|inscription|momentum|r-design=r design|polestar engineered|ocean race|platinum|premier|dynamic",
    "tesla":"long range|standard range plus|standard range|performance|plaid",
    "mini":"john cooper works=jcw|cooper s=s|classic|signature|iconic",
    "buick":"avenir|essence|preferred|envision sport touring|sport touring|leather|convenience|premium|cxl|cxs|cx|gs",
    "cadillac":"premium luxury|sport platinum|luxury platinum|premium|luxury|sport|v-series=v series|v|platinum",
    "lincoln":"black label|reserve|select|premiere|standard|signature limited|signature|ultimate",
    "infiniti":"sensory|autograph|luxe|pure|essential|sport|red sport 400|journey|base",
    "porsche":"turbo s|turbo|gts|carrera 4 gts|carrera 4s|carrera 4|carrera s|carrera|s e-hybrid|e-hybrid=e hybrid|4s|gt3 rs|gt3|gt2 rs|s|4|t",
    "rover":"hse luxury|hse dynamic|hse|se|autobiography|first edition|svr|dynamic|supercharged",
    "land rover":"hse luxury|hse dynamic|hse|se|autobiography|first edition|svr|dynamic|supercharged",
    "mitsubishi":"sel touring|sel|se|es|gt|le|ralliart|black edition",
    "saturn":"red line|xe|xr|green line|ion 2|ion 3",
    "pontiac":"gxp|gtp|gt|se|formula|trans am",
    "mercury":"premier|luxury|ls|gs|xr7",
    "fiat":"abarth|lounge|pop|trekking|easy|sport|turbo",
}

def key(value:str)->str:
    return " ".join(re.sub(r"[^a-z0-9]+"," ",value.lower()).split())

def entries(spec:str)->list[tuple[str,str]]:
    result=[]
    for entry in spec.split("|"):
        canonical,_,aliases=entry.partition("=")
        canonical=canonical.lower().strip()
        for spelling in [canonical,*aliases.split(",")]:
            if k:=key(spelling):
                result.append((k,canonical))
    return sorted(result,key=lambda pair:(-len(pair[0]),pair[0]))

@lru_cache(maxsize=128)
def model_entries(make):
    return entries(MODELS.get(make,""))

@lru_cache(maxsize=128)
def trim_entries(make):
    scoped=entries(MAKE_TRIMS.get(make,""))
    # Prefer manufacturer-specific labels where common aliases overlap.
    if make=="honda":
        return scoped
    existing={k for k,_ in scoped}
    return sorted(scoped+[(k,v) for k,v in entries(COMMON) if k not in existing],key=lambda pair:(-len(pair[0]),pair[0]))

@lru_cache(maxsize=50000)
def classify(make:str, raw_model:str)->tuple[str,str]:
    text=key(raw_model)
    prefix=key(make)
    if text.startswith(prefix+" "):
        text=text[len(prefix)+1:]
    # Source labels for Mercedes sometimes include just "benz".
    if make=="mercedes-benz" and text.startswith("benz "):text=text[5:]
    for alias,canonical in model_entries(make):
        if text==alias or text.startswith(alias+" "):
            rest=text[len(alias):].strip()
            # A longer real model family matched first; search for explicit known
            # trim labels within the remainder, allowing engine and cab tokens.
            # Most specific matching phrase wins. No suffix => unknown, not base.
            for trim_alias,trim in trim_entries(make):
                if re.search(r"(?<!\w)"+re.escape(trim_alias)+r"(?!\w)",rest):
                    return canonical,trim
            return canonical,UNKNOWN_TRIM
    return UNKNOWN_MODEL,UNKNOWN_TRIM
