const {test,expect}=require('@playwright/test');
const {spawn}=require('node:child_process');
const readline=require('node:readline');
const fs=require('node:fs');

let bridge,pending,rl;
test.beforeAll(async()=>{
 if(!fs.existsSync('data/processed/market.sqlite'))throw Error('Run real historical snapshot pipeline before E2E.');
 bridge=spawn(process.env.AUTOINTEL_PYTHON||'python3',['-u','-m','scripts.asgi_bridge'],{cwd:process.cwd(),env:{...process.env,OMP_NUM_THREADS:'2',OPENBLAS_NUM_THREADS:'2',VECLIB_MAXIMUM_THREADS:'2'},stdio:['pipe','pipe','inherit']});
 pending=[];
 rl=readline.createInterface({input:bridge.stdout});
 rl.on('line',line=>{const next=pending.shift();if(next){const res=JSON.parse(line);res.error?next.reject(new Error(res.error)):next.resolve(res)}});
 bridge.on('error',e=>{pending.splice(0).forEach(p=>p.reject(e))});
 bridge.on('exit',code=>{pending.splice(0).forEach(p=>p.reject(new Error('ASGI bridge exited '+code)))});
});
test.afterAll(()=>{rl?.close();bridge?.kill();});
async function routeActualApp(page){
 await page.route('http://autointel.test/**',async route=>{
   const req=route.request();
   const response=await new Promise((resolve,reject)=>{
     pending.push({resolve,reject});
     bridge.stdin.write(JSON.stringify({method:req.method(),url:req.url(),headers:req.headers(),body:req.postDataBuffer()?.toString('base64')||''})+'\n');
   });
   await route.fulfill({status:response.status,headers:response.headers,body:Buffer.from(response.body,'base64')});
 });
 await page.goto('http://autointel.test/');
 await expect(page.getByRole('heading',{name:'Find your next car.'})).toBeVisible();
 await expect(page.locator('.vehicle-card').first()).toBeVisible({timeout:30000});
}
test('marketplace, save, compare, modal, valuation, analytics and recommendations on the real snapshot',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await routeActualApp(page);
 await expect(page.getByText('Historical listings',{exact:true})).toBeVisible();
 await page.screenshot({path:'test-results/market-desktop.png'});
 await page.getByRole('combobox',{name:'Manufacturer',exact:true}).selectOption('honda');
 await page.getByLabel('Max price ($)').fill('20000');
 await expect(page.locator('.vehicle-card').first().locator('.vehicle-name')).toContainText('Honda',{timeout:30000});
 await page.locator('.vehicle-card').nth(0).getByRole('button',{name:'Save vehicle'}).click();
 await page.locator('.vehicle-card').nth(0).getByRole('button',{name:'+ Compare',exact:true}).click();
 await page.locator('.vehicle-card').nth(1).getByRole('button',{name:'+ Compare',exact:true}).click();
 await page.getByRole('button',{name:'Compare now'}).click();
 await expect(page.locator('.compare-table')).toBeVisible();
 await expect(page.locator('.compare-table thead th')).toHaveCount(3);
 await page.screenshot({path:'test-results/compare-desktop.png'});
 await page.getByRole('button',{name:/♥ Saved/}).click();
 await expect(page.getByRole('button',{name:'Saved (1)'})).toHaveClass('active');
 await expect(page.locator('.vehicle-card')).toHaveCount(1);
 await page.locator('.vehicle-card').getByRole('button',{name:'Details →'}).click();
 await expect(page.getByRole('dialog')).toBeVisible();
 await page.getByRole('button',{name:'Estimate these specifications'}).click();
 await page.getByRole('button',{name:'Calculate estimated value'}).click();
 await expect(page.locator('.hero-price')).toBeVisible({timeout:30000});
 await expect(page.locator('.range-track')).toBeVisible();
 await page.screenshot({path:'test-results/estimator-desktop.png'});
 await page.getByRole('button',{name:'Market analytics',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Mileage vs asking price'})).toBeVisible({timeout:30000});
 await page.screenshot({path:'test-results/analytics-desktop.png'});
 await page.getByRole('button',{name:'Vehicle discovery',exact:true}).click();
 await page.getByRole('button',{name:'Find matching vehicles'}).click();
 await expect(page.locator('.recommendation').first()).toBeVisible({timeout:30000});
 await page.getByRole('button',{name:'Data & methodology',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Prediction uncertainty by estimated price'})).toBeVisible();
 // Reuse the tested context: single-process Chromium may exit between contexts on restricted Macs.

 await page.setViewportSize({width:390,height:844});
 await page.goto('http://autointel.test/#market');
 await page.reload();
 await expect(page.getByRole('heading',{name:'Find your next car.'})).toBeVisible();
 await expect(page.getByRole('button',{name:'Show filters'})).toBeVisible();
 await expect(page.locator('.vehicle-card').first()).toBeVisible();
 const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth+1);
 expect(overflow).toBe(false);
 await page.screenshot({path:'test-results/market-mobile.png',fullPage:false});
 expect(errors).toEqual([]);
});
