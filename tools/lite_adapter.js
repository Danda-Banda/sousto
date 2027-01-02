// Sousto Lite: odpovídá na /api/... přímo v telefonu (localStorage + Gemini)
(()=>{const real=window.fetch.bind(window),G="https://generativelanguage.googleapis.com/v1beta/",KEY="sousto-lite";
const DEF={meals:[],water:{},key:"",model:"",settings:{kcal:2000,protein:125,sugar:50,fat:67,water:2000,carbs:250,fiber:30,satfat:20,salt:5,glass:250,profile:null,recommended:null,custom:{},plate:null,calib:false,second:"always"}};
const BASE={...DEF.settings};
function targets(b){const g=b.goal,age=+b.age,h=+b.height,w=+b.weight,a=+b.activity,male=b.sex!=="f",R=Math.round,kcal=Math.max(male?1500:1200,(10*w+6.25*h-5*age+(male?5:-161))*a*({lose:.85,maintain:1,gain:1.1}[g]||1)),prot=w*({lose:2,maintain:1.6,gain:1.8}[g]||1.6),fat=kcal*.28/9;
return{kcal:R(kcal/10)*10,protein:R(prot),fat:R(fat),sugar:R(kcal*.1/4),water:Math.min(4000,Math.max(1500,R(w*35/250)*250)),carbs:R(Math.max(50,(kcal-prot*4-fat*9)/4)),fiber:Math.min(38,Math.max(20,R(kcal*14/1000))),satfat:R(kcal*.1/9),salt:5}}
const LIMITS={kcal:[800,8000],protein:[10,500],sugar:[0,500],fat:[10,400],water:[500,8000],carbs:[20,800],fiber:[5,100],satfat:[1,150],salt:[1,20]};   // jako GOAL_LIMITS v main.py
function goals(st){const rec=st.profile?targets(st.profile):null,own=Object.fromEntries(Object.entries(st.custom||{}).filter(([k])=>k in LIMITS));for(const k in LIMITS)st[k]=own[k]??(rec||BASE)[k];st.custom=own;st.recommended=rec;return st}
function setCustom(st,ch){const own={...st.custom};for(const[k,v]of Object.entries(ch)){if(!(k in LIMITS))continue;if(v===null||v===""||v===false)delete own[k];else own[k]=Math.round(Math.min(LIMITS[k][1],Math.max(LIMITS[k][0],+v||0)))}st.custom=own;goals(st)}
// záloha ze serveru má jen profil a vlastní cíle, Lite drží i výsledná čísla
function serverSettings(s={}){const o={};for(const k of["glass","plate","calib","second"])if(k in s)o[k]=s[k];if(s.profile||Object.keys(s.custom||{}).length)Object.assign(o,goals({profile:s.profile||null,custom:s.custom}));return o}
const waterMap=w=>Array.isArray(w)?Object.fromEntries(w.filter(x=>x&&x.day).map(x=>[x.day,+x.ml||0])):w||{};   // server: [{day,ml}], Lite: {den: ml}
let D=DEF;try{const old=JSON.parse(localStorage.getItem("lite")||"null"),now=JSON.parse(localStorage.getItem(KEY)||"null");D=Object.assign({},DEF,now||{});if(!now&&old){D.key=old.key||"";D.settings.kcal=old.goal||2000;D.meals=(old.meals||[]).map((m,i)=>({id:i+1,day:m.d,ts:"12:00",name:m.n,kcal:m.k,protein:m.b,carbs:m.s,sugar:0,fat:m.t,fiber:0,satfat:0,salt:0,thumb:null,health:null,fav:0,items:JSON.stringify([{name:m.n,grams:100,kcal_per_100g:m.k,protein_per_100g:m.b,carbs_per_100g:m.s,fat_per_100g:m.t}])}))}}catch(e){}
const H=v=>v==null?v:Math.max(0,Math.min(10,+v||0));   // zdravost 0 až 10
// jídlo ze zálohy s rozbitým číslem by se tiše načetlo jako nula kalorií
const num=v=>(typeof v==="number"||typeof v==="string"&&v.trim()!=="")&&Number.isFinite(+v),opt=(o,k)=>o[k]==null||num(o[k]);
function broken(m){if(!m||!num(m.kcal)||!["protein","carbs","sugar","fat","fiber","satfat","salt"].every(k=>opt(m,k)))return true;let it=m.items;
if(typeof it==="string")try{it=JSON.parse(it||"[]")}catch(e){return true}
return Array.isArray(it)&&it.some(i=>i&&!["grams","kcal_per_100g","protein_per_100g","carbs_per_100g","sugar_per_100g","fat_per_100g","fiber_per_100g","satfat_per_100g","salt_per_100g"].every(k=>opt(i,k)))}
const ids=list=>{const seen=new Set();let n=list.reduce((a,m)=>Number.isInteger(m.id)&&m.id>a?m.id:a,0);for(const m of list){if(!Number.isInteger(m.id)||m.id<=0||seen.has(m.id))m.id=++n;seen.add(m.id);m.health=H(m.health)}return list};   // bez vlastního ID nejde jídlo upravit ani smazat
D.meals=ids(D.meals||[]);D.water=waterMap(D.water);if(D.settings.profile||Object.keys(D.settings.custom||{}).length)goals(D.settings);
const save=()=>localStorage.setItem(KEY,JSON.stringify(D));save();
localStorage.setItem("token","lite");localStorage.setItem("svSkip","1");navigator.storage?.persist?.().catch(()=>{});
const out=(o,s=200)=>new Response(JSON.stringify(o),{status:s,headers:{"Content-Type":"application/json"}}),today=()=>new Date(Date.now()-new Date().getTimezoneOffset()*6e4).toISOString().slice(0,10);
const N=["kcal","protein","carbs","sugar","fat","fiber","satfat","salt"],JOBS={};
const meal=(b,o={})=>{const m=Object.assign({},o,b);m.day=m.day||today();m.ts=m.ts||new Date().toTimeString().slice(0,5);N.forEach(k=>m[k]=+m[k]||0);if(typeof m.items!=="string")m.items=JSON.stringify(m.items||[]);delete m.op;m.health=H(m.health);return m};
async function b64(f){const i=await createImageBitmap(f),c=document.createElement("canvas"),q=Math.min(1,1024/Math.max(i.width,i.height));c.width=i.width*q;c.height=i.height*q;c.getContext("2d").drawImage(i,0,0,c.width,c.height);const full=c.toDataURL("image/jpeg",.8),t=document.createElement("canvas");t.width=t.height=160;const s=Math.min(c.width,c.height);t.getContext("2d").drawImage(c,(c.width-s)/2,(c.height-s)/2,s,s,0,0,160,160);return{data:full.split(",")[1],thumb:t.toDataURL("image/jpeg",.7)}}
if(!D.providers){D.providers=D.key?[{id:1,name:"Google Gemini",base_url:G+"openai",api_key:D.key,model:"",timeout:35}]:[];delete D.key;delete D.model;save()}
// stejné texty chyb jako server (ERR_TEXT v main.py), rozhraní podle nich vybírá nadpis a tlačítka; "net" = nepodařilo se spojit
const ERR={auth:"Klíč AI poskytovatele nebyl přijat. Zkontroluj ho v Nastavení.",model:"Model nebo adresa API neexistuje. Zkontroluj název modelu a adresu v Nastavení.",request:"Poskytovatel AI požadavek odmítl, model možná nepodporuje fotky. Zkus jiný model.",rate:"Poskytovatel AI hlásí vyčerpaný limit nebo velké vytížení. Zkus to později.",network:"K poskytovateli AI se nepodařilo připojit. Zkontroluj internet na počítači s aplikací.",timeout:"Poskytovatel AI neodpověděl včas. Zkus to znovu.",server:"Poskytovatel AI má chybu na své straně. Zkus to později.",format:"Model odpověděl ve špatném formátu. Zkus to znovu nebo jiný model.",other:"Analýza selhala."};
const NOKEY="Nemáš nastavený žádný AI klíč. Přidej ho v Nastavení.",say=m=>m==="net"?ERR.network:m;
const late=e=>e&&(e.name==="TimeoutError"||e.name==="AbortError");
async function send(u,o){try{return await real(u,o)}catch(e){throw Error(late(e)?ERR.timeout:"net")}}
async function fail(r){const s=r.status,key=s===400&&/API_KEY_INVALID|API key not valid/i.test(await r.text().catch(()=>""));return Error(ERR[key||s===401||s===403?"auth":s===404?"model":s===400||s===422?"request":s===408||s===504?"timeout":s===429?"rate":s>=500?"server":"other"])}
const isG=p=>p.base_url.includes("generativelanguage.googleapis.com");
async function googleModels(p){const r=await send(G+"models?pageSize=200",{headers:{"x-goog-api-key":p.api_key}});if(!r.ok)throw await fail(r);return(await r.json()).models.filter(m=>m.supportedGenerationMethods?.includes("generateContent")&&/flash/.test(m.name)&&!/image|tts|audio|live|transcribe|preview|exp/.test(m.name)).map(m=>m.name.replace("models/","")).sort().reverse()}
async function call(p,model,prompt,part){const g=isG(p),sig=AbortSignal.timeout((p.timeout||35)*1000),h={"Content-Type":"application/json"};if(p.api_key)h[g?"x-goog-api-key":"Authorization"]=g?p.api_key:"Bearer "+p.api_key;
const second=part.text?{type:"text",text:part.text}:{type:"image_url",image_url:{url:"data:image/jpeg;base64,"+part.inline_data.data}};
const r=await send(g?G+"models/"+model+":generateContent":p.base_url.replace(/\/+$/,"")+"/chat/completions",{method:"POST",headers:h,signal:sig,body:JSON.stringify(g?{contents:[{parts:[{text:prompt},part]}],generationConfig:{responseMimeType:"application/json"}}:{model,messages:[{role:"user",content:[{type:"text",text:prompt},second]}]})});
if(!r.ok)throw await fail(r);try{const j=await r.json(),t=g?j.candidates[0].content.parts.map(x=>x.text||"").join(""):j.choices[0].message.content;return JSON.parse(t.slice(t.indexOf("{"),t.lastIndexOf("}")+1))}catch(e){throw Error(late(e)?ERR.timeout:ERR.format)}}
async function run(p,prompt,part){let list=p.model.split(",").map(x=>x.trim()).filter(Boolean),err;if(!list.length&&isG(p))list=(await googleModels(p)).slice(0,2);for(const m of list){try{return await call(p,m,prompt,part)}catch(e){err=e}}throw err||Error(ERR.model)}
async function ask(part,lang){const prompt='Odhadni jídlo. Vrať jen JSON {"items":[{"name":"","grams":0,"kcal_per_100g":0,"protein_per_100g":0,"carbs_per_100g":0,"sugar_per_100g":0,"fat_per_100g":0,"fiber_per_100g":0,"satfat_per_100g":0,"salt_per_100g":0}],"health":1-10,"note":""}. Názvy v jazyce "'+lang+'". Když to není jídlo, items je prázdné.';let err;for(const p of D.providers){try{const r=await run(p,prompt,part);r.health=H(r.health);r.items=Array.isArray(r.items)?r.items:[];r.estimates=[];return r}catch(e){err=e}}throw err}
const start=(run)=>{const id="j"+Date.now();JOBS[id]=run().then(r=>({v:1,done:true,result:r,error:null}),e=>({v:1,done:true,result:null,error:e.message}));return out({job:id})};
window.fetch=async(u,o={})=>{const url=new URL(String(u),"https://x/"),p=url.pathname,q=url.searchParams,M=o.method||"GET",body=typeof o.body==="string"?JSON.parse(o.body):o.body;
if(!String(u).startsWith("/"))return real(u,o);if(!p.startsWith("/api/"))return real(p.slice(1),o);let m;
if(p==="/api/version")return out({v:57,gate:false,google:"",px:900});
if(p==="/api/account")return out({name:"Lite",has_password:false,google:{configured:false,linked:false,email:null}});
if(p==="/api/providers"){if(M==="POST"){const old=D.providers.find(x=>x.id===body.id)||(!body.id&&!body.base_url&&D.providers.find(isG));const x=old||{id:Date.now(),name:"Google Gemini",base_url:G+"openai",api_key:"",model:"",timeout:35};for(const k of["name","base_url","model","timeout"])if(body[k])x[k]=body[k];if(body.api_key)x.api_key=body.api_key;if(!old)D.providers.push(x);save();return out({id:x.id,ok:true})}
return out({items:D.providers.map(x=>({id:x.id,name:x.name,base_url:x.base_url,model:x.model||"automaticky",timeout:x.timeout,enabled:1,hint:x.api_key?"…"+x.api_key.slice(-4):"bez klíče"})),shared:false})}
if(m=p.match(/^\/api\/providers\/(\d+)(\/test)?$/)){const x=D.providers.find(y=>y.id===+m[1]);if(!x)return out({detail:"Poskytovatel nenalezen"},404);if(M==="DELETE"){D.providers=D.providers.filter(y=>y!==x);save();return out({ok:true})}
try{await run(x,'Vrať jen JSON {"ok":true}',{text:"test"});return out({results:[{ok:true,model:x.model}]})}catch(e){return out({results:[{ok:false,error:say(e.message)}]})}}
if(p==="/api/settings"){if(M!=="GET"){const{custom,...rest}=body;Object.assign(D.settings,rest);if(custom)setCustom(D.settings,custom);save()}return out(D.settings)}
if(p==="/api/settings/reset"){D.settings.custom={};goals(D.settings);save();return out(D.settings)}
if(p==="/api/meals"){if(M==="POST"){const x=meal(body);x.id=Date.now();x.fav=0;D.meals.push(x);save();return out(x)}return out({day:q.get("day"),items:D.meals.filter(x=>x.day===(q.get("day")||today())).sort((a,b)=>b.ts.localeCompare(a.ts))})}
if(m=p.match(/^\/api\/meals\/(\d+)/)){const i=D.meals.findIndex(x=>x.id===+m[1]);if(i<0)return out({detail:"Jídlo nenalezeno"},404);if(M==="DELETE")D.meals.splice(i,1);else D.meals[i]=meal(body,D.meals[i]);save();return out(D.meals[i]||{ok:true})}
if(p==="/api/days"){const days={};D.meals.filter(x=>x.day>=q.get("start")&&x.day<=q.get("end")).forEach(x=>{const d=days[x.day]??={day:x.day,...Object.fromEntries(N.map(k=>[k,0]))};N.forEach(k=>d[k]+=x[k])});return out({days})}
if(p==="/api/water"){const d=body?.day||q.get("day")||today();if(M==="POST"){D.water[d]=Math.max(0,(D.water[d]||0)+(+body.ml||0));save()}return out({ml:D.water[d]||0})}
if(p==="/api/recent"){const seen=new Set();return out({items:[...D.meals].reverse().filter(x=>!seen.has(x.name)&&seen.add(x.name)).slice(0,20)})}
if(p==="/api/favorites")return out({items:D.meals.filter(x=>x.fav)});
if(/^\/api\/analyze(_text|_label)?$/.test(p)&&!D.providers.length)return out({detail:NOKEY},409);
if(p==="/api/analyze"||p==="/api/analyze_label"){const im=await b64(o.body.get("photo")),part={inline_data:{mime_type:"image/jpeg",data:im.data}},lang=o.body.get("lang")||"cs";if(p==="/api/analyze")return start(async()=>({...await ask(part,lang),thumb:im.thumb}));try{const r=await ask(part,lang);return out({item:r.items[0],thumb:im.thumb})}catch(e){return out({detail:say(e.message)},400)}}
if(p==="/api/analyze_text")return start(()=>ask({text:"Popis jídla: "+body.text},body.lang||"cs"));
if(p.startsWith("/api/job/"))return out(await JOBS[p.slice(9)]||{v:1,done:true,error:"Úloha nenalezena"});
if(p==="/api/profile"){const age=+body.age,h=+body.height,w=+body.weight,a=+body.activity;if(!(age>=18&&age<=100&&h>=120&&h<=230&&w>=30&&w<=250&&a))return out({detail:"Věk 18 až 100 let, výška 120 až 230 cm, váha 30 až 250 kg."},400);
const male=body.sex!=="f",g=body.goal;
D.settings.profile={sex:male?"m":"f",age,height:h,weight:w,activity:a,goal:g};goals(D.settings);save();   // vlastní cíle zůstávají, jako na serveru
return out(D.settings)}
if(m=p.match(/^\/api\/barcode\/(\d{6,14})$/)){const r=await real("https://world.openfoodfacts.org/api/v2/product/"+m[1]+".json?fields=product_name,brands,nutriments,serving_quantity"),x=r.ok?(await r.json()).product:null,n=x?.nutriments;if(!x||n?.["energy-kcal_100g"]==null)return out({detail:"Produkt nebyl nalezen, zapiš ho ručně."},404);const v=k=>+n[k+"_100g"]||0;return out({item:{name:x.product_name||"Produkt",brand:x.brands||"",grams:+x.serving_quantity||100,kcal_per_100g:v("energy-kcal"),protein_per_100g:v("proteins"),carbs_per_100g:v("carbohydrates"),sugar_per_100g:v("sugars"),fat_per_100g:v("fat"),fiber_per_100g:v("fiber"),satfat_per_100g:v("saturated-fat"),salt_per_100g:v("salt")},thumb:null})}
if(M==="GET")return out(p==="/api/corrections/shift"?{n:0,factor:null,on:false}:{items:[]});
return out({detail:"Tahle funkce je jen v serverové verzi."},404)};
// Profil: místo serverových karet AI klíč (stejné okno jako na serveru) a záloha
addEventListener("DOMContentLoaded",()=>{const q=i=>document.querySelector(i),ai=q("#pvAdd")?.closest(".card");if(!ai)return;
if(typeof PRE!=="undefined")PRE.splice(1,PRE.length-2);
const k=document.createElement("div");k.className="card";let h='<b>Záloha</b><div class="row" style="margin-top:12px"><span>Stáhnout zálohu</span><button class="btn ghost sm" id="lb">Stáhnout</button></div><div class="row" style="margin-top:10px"><span>Obnovit ze zálohy</span><label class="btn ghost sm">Vybrat<input type="file" accept=".json" hidden id="li"></label></div>';
if((localStorage.getItem("lang")||navigator.language).slice(0,2)!=="cs")for(const[a,b]of[["Stáhnout zálohu","Download backup"],["<b>Záloha","<b>Backup"],["Obnovit ze zálohy","Restore backup"],["Stáhnout</","Download</"],["Vybrat","Choose"]])h=h.replace(a,b);
k.innerHTML=h;ai.after(k);const sec=q("#pwBtn")?.closest(".card");if(sec)sec.style.display="none";
k.querySelector("#lb").onclick=()=>{const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([JSON.stringify({meals:D.meals,water:D.water,settings:D.settings})]));a.download="sousto-lite-"+today()+".json";a.click()};
k.querySelector("#li").onchange=async e=>{try{const j=JSON.parse(await e.target.files[0].text());if(!Array.isArray(j.meals))throw 0;if(j.meals.some(broken)){alert("Záloha je poškozená.");return}if(confirm("Nahradit současná data zálohou?")){Object.assign(D,{meals:ids(j.meals.map(x=>meal(x,{id:x.id}))),water:waterMap(j.water),settings:Object.assign(D.settings,j.app==="sousto"?serverSettings(j.settings):j.settings)});save();location.reload()}}catch(x){alert("To není záloha ze Sousto Lite.")}};
// serverové prvky skrýt podle id, ať to platí ve všech jazycích
const css=document.createElement("style");css.textContent=".r:has(#sPlate),.r:has(#sCalib),#sCalibHint,[data-second],label:has(+[data-second]),[data-second]+p,#plOpen,#wkOpen,#bSrch,[data-v=rcp],#backup,#restore,#export,#bkNote,#bkNote+p,.card.pf,.r:has(#crBtn),#demoBtn{display:none!important}";document.head.append(css)})})();
