// Ukázka (docs/demo.html): vymyšlená data, nic se neukládá a žádný server ani AI
(()=>{try{localStorage.setItem("__t","1");localStorage.removeItem("__t")}catch(e){const m={};try{Object.defineProperty(window,"localStorage",{configurable:true,value:{getItem:k=>Object.prototype.hasOwnProperty.call(m,k)?m[k]:null,setItem:(k,v)=>{m[k]=String(v)},removeItem:k=>{delete m[k]}}})}catch(x){}}
localStorage.setItem("token","demo");localStorage.setItem("svSkip","1");localStorage.setItem("lang",new URLSearchParams(location.search).get("lang")||"cs");
const day=new Date(Date.now()-new Date().getTimezoneOffset()*6e4).toISOString().slice(0,10),N=["kcal","protein","carbs","sugar","fat","fiber","satfat","salt"];
const meal=(id,name,grams,v)=>{const m={id,day,ts:"08:49",name,thumb:null,health:null,fav:0};N.forEach(k=>m[k]=v[k]||0);
m.items=JSON.stringify([{name,grams,...Object.fromEntries(N.map(k=>[k+"_per_100g",m[k]*100/grams]))}]);return m};
const meals=[meal(2,"Kuřecí salát",350,{kcal:343,protein:45,carbs:12,sugar:6,fat:15,fiber:4,satfat:3,salt:1.4}),meal(1,"Ovesná kaše",300,{kcal:298,protein:12,carbs:45,sugar:14,fat:6,fiber:6,satfat:2,salt:.2})];
const total={day};N.forEach(k=>total[k]=meals.reduce((a,m)=>a+m[k],0));
const R={"/api/version":{v:__VERSION__,gate:false,google:"",px:900},
"/api/settings":{kcal:2000,protein:125,sugar:50,fat:67,water:2000,carbs:250,fiber:30,satfat:20,salt:5,glass:250,profile:null,recommended:null,custom:{},plate:null,calib:false,second:"always"},
"/api/water":{ml:0},"/api/days":{days:{[day]:total}},"/api/providers":{items:[],shared:false},"/api/corrections/shift":{n:0,factor:null,on:false},
"/api/backup/status":{last:null,count:0},"/api/2fa":{on:false,recovery:0},"/api/account":{name:"ukazka",has_password:true,google:{configured:false,linked:false,email:null}}};
const real=window.fetch.bind(window),H={"Content-Type":"application/json"},out=(o,status=200)=>new Response(JSON.stringify(o),{status,headers:H});
window.fetch=async(u,o={})=>{const url=new URL(String(u),"https://x/"),k=url.pathname;
if(!String(u).startsWith("/"))return real(u,o);if(!k.startsWith("/api/"))return real("lite"+k,o);
if(o.method&&o.method!=="GET")return out({detail:"Toto je jen ukázka, nic se neukládá."},400);
if(k==="/api/meals"){const d=url.searchParams.get("day")||day;return out({day:d,items:d===day?meals:[]})}
return k in R?out(R[k]):out({},404)}})();
