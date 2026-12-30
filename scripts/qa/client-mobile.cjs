// Run after next build and next start on loopback with an isolated QA backend.
const {chromium,webkit}=require("playwright");
const useWebkit=process.env.QA_BROWSER==="webkit";
const assert=require("node:assert/strict");
const baseURL="http://127.0.0.1:3180",api="http://127.0.0.1:8139";
const widths=[320,375,390,430,768,1440];
const testListing={id:"sample",title:"React frontend developer",source:"We Work Remotely",company:"Example",budget:2000,currency:"USD",description:"Remote role. "+"Example".repeat(55),tags:["React","Figma"],url:"https://weworkremotely.com/test",matchScore:90,postedAt:new Date().toISOString()};
(async()=>{
 const browser=useWebkit?await webkit.launch({headless:true}):await chromium.launch({channel:"chrome",headless:true});
 try{
 const context=await browser.newContext({baseURL,isMobile:useWebkit,hasTouch:useWebkit,viewport:{width:390,height:844},reducedMotion:"reduce"});
 const page=await context.newPage();
 page.setDefaultTimeout(9000);
 const errors=[], orders=[];
 let failSave=true;
 let scenario="",sendRequests=0;
 let confirmOrder=false;
 page.on("pageerror",err=>errors.push(err.message));
 await context.route("**/*",async route=>{
 const req=route.request(),u=new URL(req.url());
 if(u.origin!==baseURL)return route.abort();
 if(!u.pathname.startsWith("/api/"))return route.continue();
 if(scenario && u.pathname.startsWith("/api/radar/jobs/")){
 const upwork=scenario==="manual";
 return route.fulfill({json:{job:{...testListing,kind:"gig",id:upwork?"uw-555":"flx-555",source:upwork?"Upwork":"Freelancer.com",url:upwork?"https://www.upwork.com/jobs/sample":"https://www.freelancer.com/projects/555",rateType:"fixed"},similar:[]}});
 }
 if(scenario && u.pathname==="/api/freelancer/bid/capability")
 return route.fulfill({json:{allowed:scenario!=="disconnected",note:"Connect an authorized account first."}});
 if(scenario && u.pathname==="/api/bids" && req.method()==="POST")
 return route.fulfill({json:{id:"fixture",submission:{automatic:{via:"freelancer_api",live:true}}}});
 if(scenario && u.pathname==="/api/freelancer/bid/place"){
 sendRequests++;
 assert.equal(req.postDataJSON().approved,true);
 await new Promise(done=>setTimeout(done,250));
 if(scenario==="pending")return route.fulfill({status:502,json:{detail:"No confirmation"}});
 return route.fulfill({json:{ok:true,live:true,bid:{externalBidId:"fixture-confirmed"}}});
 }
 if(u.pathname==="/api/bids" && req.method()==="POST" && failSave){failSave=false;return route.fulfill({status:503,json:{detail:"Simulated outage"}})}
 if(u.pathname==="/api/billing/checkout-config"){
 const response=await route.fetch({url:api+u.pathname,maxRedirects:0});
 return route.fulfill({json:{...await response.json(),live:true}});
 }
 if(u.pathname==="/api/billing/checkout"){
 orders.push(req.postDataJSON());
 return route.fulfill({json:{sessionId:"cs_test_fixture",expiresAt:Math.floor(Date.now()/1000)+1860,url:"https://checkout.stripe.com/c/pay/test_fixture"}});
 }
 if(u.pathname==="/api/billing/checkout-status")return route.fulfill({json:{fulfilled:confirmOrder}});
 if(u.pathname==="/api/banking/statements"){
 const month=u.searchParams.get("month");
 return route.fulfill({json:{month,openingCents:{usd:0,usdc:0},closingCents:{usd:200,usdc:500},inCents:700,outCents:0,
 rows:[{seq:1,at:month+"-01T23:59:59Z",memo:"First deposit",kind:"credit",usdCents:200,usdcCents:0},
 {seq:2,at:month+"-04T00:00:00Z",memo:"Later deposit",kind:"credit",usdCents:0,usdcCents:500}]}});
 }
 if(u.pathname==="/api/radar/jobs/sample")return route.fulfill({json:{job:{...testListing,kind:"gig"},similar:[]}});
 if(u.pathname==="/api/radar/jobs")return route.fulfill({json:{jobs:[testListing],sources:[testListing.source]}});
 try{const response=await route.fetch({url:api+u.pathname+u.search,maxRedirects:0});
 if(response.status()>=400) console.log(req.method(),u.pathname,response.status(),(await response.text()).slice(0,120));
 if(response.status()>=500)errors.push(u.pathname+" "+response.status());
 await route.fulfill({response})}catch{await route.abort()}
 });
 const out=process.env.QA_OUT;
 const snap=async name=>{if(out)await page.screenshot({path:out+"/"+(useWebkit?"webkit-":"")+name+".png"})};
 await page.goto("/");
 await page.getByRole("button",{name:"Shopify",exact:true}).click();
 await page.getByRole("button",{name:/Shopify.*(Gig|Job)/i}).first().click();
 await page.getByRole("textbox",{name:/example proposal/i}).fill("Sample proposal");
 page.once("dialog", dialog => dialog.accept());
 await page.getByText("Back to matches").click();
 await snap("landing");
 await page.getByRole("link",{name:"See how it works",exact:true}).first().click();
 await page.waitForURL("**/#how-it-works");
 await page.getByRole("link",{name:/Start free/i}).first().click();
 await page.waitForURL("**/signup");
 const email="qa"+Date.now()+"@example.test";
 const response=await context.request.post(api+"/api/auth/signup",{data:{email,password:"TestOnlylocal123!",role:"freelancer",name:"Test Freelancer"}});
 assert.equal(response.status(),200);
 const session=await response.json();
 await context.addCookies([{name:"autopilot_csrf",value:"localtest",url:baseURL}]);
 await context.setExtraHTTPHeaders({Authorization:"Bearer "+session.token});
 const routes=["agents","agents/approvals","agents/templates","agents/guardrails","agents/runs","job-radar","job-radar/sample","gig-radar","gig-radar/sample/apply","contracts","connected-accounts","billing","earnings","profile","settings","your-data","insurance","banking","/dashboard/banking/statements","/dashboard/banking/cards","/dashboard/banking/financing","/dashboard/banking/transactions","/checkout?plan=pro","/checkout?pack=bids","/"];
 for(const section of process.env.QA_BIDS_ONLY?[]:routes){
 const path=section.startsWith("/")?section:"/freelancer/"+section;
 await page.goto(path,{waitUntil:"domcontentloaded"});
 await page.waitForTimeout(670);
 if(section==="agents")await page.getByRole("heading",{name:"Agent Fleet",exact:true}).waitFor();
 const title=await page.locator("h1").first().textContent({timeout:2500}).catch(()=>"");
 console.log(section,title, page.url().replace(baseURL,""));
 if(!title || /access|sign in|invitation|coming soon/i.test(title))errors.push(section+": "+title);
 if(section==="job-radar"){await page.getByRole("button",{name:"Filters",exact:true}).click();await page.getByText("Filter roles").waitFor();await page.getByRole("button",{name:"Reset",exact:true}).click();await page.getByRole("button",{name:/Show .*roles/}).click()}
 if(section==="earnings"||section==="your-data")await page.getByRole("button",{name:"Toggle theme"}).click();
 if(section==="profile"){
 await page.locator("#pf-country").fill("Canada");
 await page.getByTestId("profile-save").click();
 await page.getByText("Profile saved.").waitFor();
 await page.reload();
 await page.locator('#pf-country').waitFor();
 await page.waitForFunction(()=>document.getElementById("pf-country")?.value==="Canada");
 }
 if(section.startsWith("/checkout")){
 await page.getByRole("button",{name:"Pay by QR code"}).click();
 await page.getByText(/Awaiting confirmation/).waitFor();
 assert.equal(orders.at(-1)[section.includes("pack")?"pack":"plan"],section.includes("pack")?"bids":"pro");
 await snap(section.includes("pack")?"credits-qr":"pro-qr");
 }
 if(section==="billing")assert.equal(await page.getByRole("tab",{name:"Plans"}).getAttribute("aria-selected"),"true");
 if(section==="contracts"){
 assert.equal(await page.locator("nav").getByText("Open Specs",{exact:true}).count(),0);
 await page.getByRole("button",{name:"Browse opportunities"}).first().click();
 await page.waitForURL("**/contracts?tab=specs");
 await page.getByRole("button",{name:"My Bids",exact:true}).click();
 await page.waitForURL("**/contracts?tab=bids");
 }
 if(section==="gig-radar/sample/apply"){
 await page.getByText("Bid summary",{exact:true}).waitFor();
 assert(!/on Upwork/.test(await page.locator("main").innerText()));
 await page.getByRole("textbox",{name:"Proposal",exact:true}).fill("I would first review the React code. What matters most?");
 await page.getByRole("button",{name:"Save draft"}).click();
 await page.getByText("Draft not saved",{exact:true}).first().waitFor();
 const draft=page.getByRole("textbox",{name:"Proposal",exact:true});
 assert((await draft.inputValue()).includes("review the React code"));
 await page.getByRole("button",{name:"Save draft"}).click();
 await page.getByText("Draft saved",{exact:true}).first().waitFor();
 await page.reload();
 await page.waitForFunction(()=>Array.from(document.querySelectorAll("textarea")).some(t=>t.value.includes("review the React code")));
 await page.getByText("Preview proposal").click();
 }
 if(section==="agents"){
 await page.getByRole("button",{name:"Resume all",exact:true}).first().click();
 await page.getByRole("button",{name:"Pause all",exact:true}).first().waitFor();
 await page.waitForTimeout(750);
 await page.reload();
 await page.getByRole("button",{name:"Pause all",exact:true}).first().click();
 await page.getByRole("button",{name:"Resume all",exact:true}).first().waitFor();

 await page.getByRole("button",{name:"Map",exact:true}).click();
 await page.getByRole("button",{name:"Full screen"}).click();
 await page.getByRole("button",{name:"Close",exact:true}).first().click();
 await page.getByRole("button",{name:"Overview",exact:true}).click();
 }
 if(section.endsWith("statements")){
 const dates=page.locator('button[aria-label^="20"]');
 await dates.nth(0).click();await dates.nth(2).click();
 const download=page.waitForEvent("download");
 await page.getByRole("button",{name:"CSV"}).click();
 const csv=require("node:fs").readFileSync(await (await download).path(),"utf8");
 assert(csv.includes("First deposit") && !csv.includes("Later deposit") && !csv.includes("Closing balance"));
 await page.getByText("Reset dates").click();
 await page.getByText("Later deposit").waitFor();
 }
 if(section==="settings"){
 await page.locator('header [aria-label="Open AutoBot help"]').first().click();
 await page.getByRole("dialog",{name:"AutoBot AI Assistant"}).waitFor();
 await page.getByRole("button",{name:"Close assistant"}).click();
 }
 for(const width of [...widths,844]){
 await page.setViewportSize({width,height:width===844?390:width>1000?900:844});
 await page.waitForTimeout(65);
 const problem=await page.evaluate(()=>[document.documentElement,...document.querySelectorAll("main")].filter(el=>el.clientWidth>0&&el.scrollWidth>el.clientWidth+2).map(el=>el.scrollWidth-el.clientWidth));
 if(problem.length)errors.push(section+" "+width+"px: overflow "+problem);
 if(width===390||width===1440&&["agents","/"].includes(section))await snap(section.replaceAll("/","-").split("?")[0]+"-"+width);
 }
 if(section==="/checkout?pack=bids"){
 confirmOrder=true;
 await page.waitForURL("**/freelancer/billing");
 assert.equal(orders.length,2);
 }
 await page.setViewportSize({width:390,height:844});
 }
 page.on("dialog",dialog=>dialog.accept());
 for(scenario of ["manual","disconnected","pending","confirmed"]){
 await page.goto("/freelancer/gig-radar/"+(scenario==="manual"?"uw-555":"flx-555")+"/apply");
 await page.getByText("Bid summary",{exact:true}).waitFor();
 const send=page.getByRole("button",{name:"Send",exact:true});
 if(scenario==="manual"){
 await page.getByText("You submit this one yourself").waitFor();
 assert.equal(await send.count(),0);continue;
 }
 if(scenario==="disconnected"){
 await page.getByText(/Connect an authorized account first/).waitFor();
 assert.equal(await send.count(),0);continue;
 }
 await page.getByRole("textbox",{name:"Proposal",exact:true}).fill("I would first review the React code. What matters most?");
 await send.waitFor();
 await send.evaluate(b=>{b.click();b.click()});
 if(scenario==="pending"){
 await page.getByText(/Provider confirmation pending/).waitFor();
 assert(await send.isDisabled());
 assert.equal(sendRequests,1);
 }else{
 await page.waitForURL("**/freelancer/gig-radar/bids");
 assert.equal(sendRequests,2);
 }
 }
 console.log("QA findings",JSON.stringify([...new Set(errors)]));
 assert.equal(errors.length,0);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
