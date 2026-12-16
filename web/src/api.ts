export type Filters = Record<string,string>;
export type Vehicle={id:string;make:string;model:string;trim:string;model_text:string;year:number;mileage:number;price:number;transmission:string;drive:string;body:string;state:string;region:string;fuel:string;condition:string;title_status:string;posted_at:string;estimate:number|null;low:number|null;high:number|null;deal_score:number|null;deal_category:string|null;difference:number|null;recommendation?:string};
export type Listings={items:Vehicle[];total:number};
export type Options=Record<string,{value:string;n:number}[]>;
export type Metric={mae:number;rmse:number;r2:number;n:number;fit_seconds?:number};
export type ModelReport={selected_model:string;target:string;selection_metric:string;validation:Record<string,Metric>;test:Metric;interval:{nominal_coverage:number;radius_usd:number;observed_test_coverage:number;method?:string;global_test_coverage_reference?:number;bands?:Record<string,{n:number;radius_usd:number;global_fallback:boolean;test_rows:number;test_coverage:number|null}>};splits:Record<string,{rows:number;first:string;last:string}>;train_used:number;error_slices:Record<string,{group:string;mae:number;n:number;coverage?:number}[]>};
export type Quality={raw_rows:number;clean_rows:number;first_posted:string;last_posted:string;scored_holdout_rows:number;currency:string;unknown_after:Record<string,number>;invalid_rows_removed:number};
export type Meta={ready:boolean;model_ready:boolean;mode:string;source:{name:string;url:string;license:string};quality?:Quality;model?:ModelReport};
export type Group={label:string|number;n:number;avg_price:number;avg_mileage:number};
export type Analytics={summary:{n:number;avg_price:number|null;avg_mileage:number|null;avg_year:number|null;first:string|null;last:string|null};make:Group[];model:Group[];state:Group[];body:Group[];year:Group[];month:Group[];price_distribution:Group[];mileage_price:Group[];scatter:{mileage:number;price:number;year:number;make:string}[]};
export type Estimate={estimate:number;low:number;high:number;model:string;factors:{feature:string;reference:string|number;difference:number}[];warnings:string[];deal_score?:number|null;deal_category?:string;difference?:number;interval_band?:string;interval_radius?:number};
export const usd=(v:number|null|undefined)=>v==null?"—":new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0}).format(v);
export const num=(v:number|null|undefined)=>v==null?"—":new Intl.NumberFormat('en-US',{maximumFractionDigits:0}).format(v);
export const pretty=(s:string)=>s==="unknown"?"Not reported":s==="unclassified"?"Other / unclassified":s.replace(/\b(?:bmw|gmc|suv|awd|fwd|rwd|4wd|ev|mx|mdx|cr-v|hr-v|cx-5|cx-9|x5|x3|ex-l|ex-t|lx-p|lx-s|rtl-e|rtl-t|lx|ex|se|si|dx|vp|rtl|rt|xle|xse|le|trd|sr5|sr|xlt|xl|ltz|lt|ls|sel|slt|sle|sv|sl|sx|gt|gts|sti|st|rs|srt|sxt|hse|at4|z71|z06|lxs)\b/gi,m=>m.toUpperCase()).replace(/\b\w/g,m=>m.toUpperCase());
export const vehicleName=(v:Vehicle)=>pretty(v.make)+" "+(v.model==="unclassified"?pretty(v.model_text):pretty(v.model)+(v.trim!=="unknown"?" "+pretty(v.trim):""));
export const updateDependent=(f:Filters,k:string,v:string):Filters=>({...f,[k]:v,...(k==="make"?{model:"",trim:""}:k==="model"?{trim:""}:{})});
export const compact=(v:number)=>v>=1000?(v/1000).toFixed(v%1000?1:0)+"k":String(v);
export const day=(v:string|undefined|null)=>v?v.slice(0,10):"—";
export async function get<T>(path:string,params?:Filters,signal?:AbortSignal):Promise<T>{
 const query=new URLSearchParams(Object.entries(params||{}).filter(([,v])=>v!==''));const res=await fetch('/api/'+path+(query.size?'?'+query:''),{signal});return parse<T>(res);
}
export async function post<T>(path:string,body:unknown):Promise<T>{return parse<T>(await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}));}
async function parse<T>(res:Response):Promise<T>{const data=await res.json();if(!res.ok)throw Error(data.details?.map((d:{field:string;message:string})=>d.field+': '+d.message).join('; ')||data.error||'Request failed');return data as T;}
