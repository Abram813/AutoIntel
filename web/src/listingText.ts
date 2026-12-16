import {get,Options} from './api';

/** Parse user-supplied text locally, using the historical catalog only for known title prefixes. */
export async function pastedFields(text:string):Promise<Record<string,string>>{
 const fields:Record<string,string>={}; const lines=text.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
 const keys:Record<string,string>={make:'make',manufacturer:'make',model:'model',trim:'trim',year:'year','model year':'year',vin:'vin',transmission:'transmission',drivetrain:'drive','body style':'body',fuel:'fuel','fuel type':'fuel',state:'state','title status':'title_status',condition:'condition',mileage:'mileage',odometer:'mileage',price:'asking_price','asking price':'asking_price'};
 function wholeNumber(s:string,min:number,max:number){const v=s.replace(/[$,]/g,'').trim().match(/^\d+(?:\.00)?$/);if(!v)return '';const n=Number(v[0]);return n>=min&&n<=max?String(n):'';}
 for(const line of lines){const match=line.match(/^([a-z ]+):\s*(.+)$/i);if(!match)continue;const key=keys[match[1].toLowerCase().trim()];if(!key)continue;let value=match[2].trim();if(key==='year')value=wholeNumber(value,1980,2100);if(key==='asking_price')value=wholeNumber(value,500,500000);if(key==='mileage')value=wholeNumber(value.replace(/\s*(mi|miles)$/i,''),0,500000);if(key==='vin')value=/^[A-HJ-NPR-Z0-9]{17}$/i.test(value)?value.toUpperCase():'';if(key==='state')value=/^[a-z]{2}$/i.test(value)?value:'';if(key==='title_status'){value=value.toLowerCase().replace(/\s+title$/,'');if(!['clean','salvage','rebuilt','lien','missing','parts only'].includes(value))value='';}if(key==='condition'){value=value.toLowerCase();if(!['excellent','good','fair','poor','like new','salvage'].includes(value))value='';}if(value&&value.length<=(['make','model','trim'].includes(key)?100:40))fields[key]=value;}
 const title=lines.slice(0,15).map(line=>line.match(/^(?:used\s+)?((?:19|20)\d{2})\s+([^$|]{2,100})$/i)).find(Boolean);
 if(title){if(!fields.year)fields.year=wholeNumber(title[1],1980,2100);try{
  const normalize=(s:string)=>s.toLowerCase().replace(/[-_·•]+/g," ").replace(/\s+/g,' ').trim();const prefix=(s:string,v:string)=>s===v||s.startsWith(v+' ');
  const makes=await get<Options>('facets');const tail=normalize(title[2]);const make=(makes.make||[]).map(x=>x.value).sort((a,b)=>b.length-a.length).find(x=>prefix(tail,normalize(x)));
  if(make&&(!fields.make||normalize(fields.make)===normalize(make))){fields.make ||=make;const rest=tail.slice(normalize(make).length).trim();const models=await get<Options>('facets',{make});const model=(models.model||[]).map(x=>x.value).filter(x=>x!=='unclassified').sort((a,b)=>b.length-a.length).find(x=>prefix(rest,normalize(x)));
   if(model&&(!fields.model||normalize(fields.model)===normalize(model))){fields.model ||=model;const trimText=rest.slice(normalize(model).length).trim().replace(/\s+(?:sedan|coupe|hatchback|wagon|suv|convertible|crew cab|regular cab|extended cab)(?:\s+\d[dD])?$/, '').trim();if(trimText&&!fields.trim){const options=await get<Options>('facets',{make,model});const trim=(options.trim||[]).map(x=>x.value).find(x=>normalize(x)===trimText&&x!=='unknown');if(trim)fields.trim=trim;}}
  }
 }catch{/* The explicit labeled fields remain useful without catalog access. */}}
 const single=(values:string[])=>[...new Set(values.filter(Boolean))].length===1?values.find(Boolean)||'':'';
 if(!fields.asking_price){const found=single([...text.matchAll(/\$\s*([\d,]+(?:\.00)?)(?![\d,.])/g)].map(m=>wholeNumber(m[1],500,500000)));if(found)fields.asking_price=found;}
 if(!fields.mileage){const found=single([...text.matchAll(/\b([\d,]+)\s*(?:mi\b|miles\b)/gi)].map(m=>wholeNumber(m[1],0,500000)));if(found)fields.mileage=found;}
 if(!fields.transmission){const found=single(lines.map(l=>l.match(/^(automatic|manual) transmission$/i)?.[1].toLowerCase()||''));if(found)fields.transmission=found;}
 if(!fields.title_status){const found=single(lines.map(l=>l.match(/^(clean|salvage|rebuilt) title$/i)?.[1].toLowerCase()||''));if(found)fields.title_status=found;}
 if(!fields.vin){const found=single([...text.toUpperCase().matchAll(/\b[A-HJ-NPR-Z0-9]{13}\d{4}\b/g)].map(m=>m[0]));if(found)fields.vin=found;}
 return fields;
}

/** Public URL text is not a downloaded seller record. Use only recognizable catalog titles. */
export async function urlTitleFields(url:string):Promise<Record<string,string>>{
 try{const segments=new URL(url).pathname.split('/').map(x=>decodeURIComponent(x).replace(/\.(?:html?|aspx)$/i,'').replace(/[-_]+/g,' '));
 for(const segment of segments){const title=segment.match(/(?:^|\s)((?:19|20)\d{2})\s+([a-zA-Z0-9][^$|]{1,97})/);if(!title)continue;
 const fields=await pastedFields(title[1]+' '+title[2]);if(fields.make&&fields.model&&fields.year){const result:Record<string,string>={make:fields.make,model:fields.model,year:fields.year};if(fields.trim)result.trim=fields.trim;return result;}}
 }catch{/* Unsupported, malformed, or unknown URL title. */}return {};
}
