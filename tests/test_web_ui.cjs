// Dependency-free regression test for the actual UI JS using a small DOM fake.
// Run from any directory: node tests/test_web_ui.cjs
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../web/index.html'),'utf8');
const js=html.split('<script>')[1].split('</script>')[0];
const elements=new Map();
let focused=null;
class Element {
  constructor(tag='div',id=''){this.tagName=tag;this.id=id;this.children=[];this.attrs={};this.style={};this.dataset={};this.disabled=false;this.hidden=false;this.value='';this.isConnected=true;this._classes=new Set();this.classList={add:c=>this._classes.add(c),remove:c=>this._classes.delete(c),toggle:(c,v)=>v?this._classes.add(c):this._classes.delete(c),contains:c=>this._classes.has(c)}}
  append(...nodes){this.children.push(...nodes);for(const child of nodes)if(child.id)elements.set(child.id,child)}
  replaceChildren(...nodes){this.children=[...nodes];this._text='';this._html=''}
  set textContent(t){this.replaceChildren();this._text=String(t)}
  get textContent(){return(this._text||'')+this.children.map(c=>c.textContent).join('')}
  set innerHTML(t){this.replaceChildren();this._html=t;for(const m of t.matchAll(/<(\w+)[^<>]*?\bid="([^"]+)"/g)){const child=new Element(m[1],m[2]);elements.set(m[2],child);this.append(child)}}
  get innerHTML(){return this._html||''}
  setAttribute(k,v){this.attrs[k]=String(v)}
  getAttribute(k){return this.attrs[k]}
  removeAttribute(k){delete this.attrs[k]}
  querySelector(q){return q==='svg'?(this.children.find(c=>c.tagName==='svg')||null):null}
  insertAdjacentHTML(_,t){const child=new Element('svg');child.remove=()=>this.children.splice(this.children.indexOf(child),1);child.innerHTML=t;this.children.unshift(child)}
  contains(e){return this===e||this.children.some(c=>c.contains(e))}
  focus(){focused=this}
}
function $(sel){return elements.get(sel.slice(1))||null}
function add(tag,id){const el=new Element(tag,id);elements.set(id,el);return el}
function modal(title,body){elements.clear();for(const m of body.matchAll(/<(\w+)[^<>]*?\bid="([^"]+)"/g))add(m[1],m[2]);}
const apps=[{name:'VS Code',icon:'code',type:'app',id:'vscode'}],custom=[{name:'Screenshot',icon:'camera',type:'hotkey',keys:'WIN+SHIFT+S'}];
const rows=[{id:'vscode',name:'VS Code'},{id:'epic',name:'Epic Games',source:'Start menu'},{id:'weird',name:'<img src=x>',source:'Start menu'}];
let saves=[],notices=[],actions=[],playing=true;
const ctx={
  $, $$:()=>[],setTimeout:fn=>{fn();return 1},document:{createElement:t=>new Element(t),addEventListener:()=>{},get activeElement(){return focused}},
  activePicker:null,clone:value=>JSON.parse(JSON.stringify(value)),iconRetry:new Map(),customIconCache:new Map(),showProfiles:()=>{},showBackups:()=>{},showAmbient:()=>{},updateExtras:()=>{},icons:['home','code','keyboard','camera','music'],icon:n=>'<svg><use href="#'+n+'"/></svg>',
  modal,closeModal:()=>{ctx.activePicker?.close()},render:()=>{},persist:k=>saves.push(k),toast:t=>notices.push(t),
  apps,custom,latest:{apps:rows},connected:true,settings:{},haptic:()=>{},
  api:async(p,b)=>{actions.push({path:p,body:b});if(b.type==='refresh_apps')return {apps:rows};if(b.id==='play')playing=!playing;return {media_method:'session_confirmed'}},
  renderDiscordState:()=>{},setConnected:()=>{},fmt:String,graph:()=>{},durationFmt:String,seekBusy:false,renderMixer:()=>{},save:()=>{}
};
vm.createContext(ctx);
const snippet=(a,b)=>js.slice(js.indexOf(a),js.indexOf(b,js.indexOf(a)));
vm.runInContext(snippet('function createPicker(', 'function discordSettings(')+snippet('function openTile(', 'async function applyWake()'),ctx);
const click=el=>{assert.ok(el,'Missing clickable element');return el.onclick({currentTarget:el})};
const options=id=>$(id).children.find(c=>c.className==='picker-options');
const labelButton=(id,label)=>options(id).children.find(c=>c.tagName==='button'&&c.textContent.includes(label));
const trigger=id=>$(id).children.find(c=>c.className==='picker-trigger');
const press=(id,label)=>click(labelButton(id,label));
(async()=>{
  ctx.openTile('app',0);
  assert.ok($('#keyField').classList.contains('hidden'));
  assert.match(trigger('#tileApp').getAttribute('aria-label'),/VS Code/);
  click(trigger('#tileApp'));assert.equal(options('#tileApp').hidden,false);
  $('#appSearch').value='epic';$('#appSearch').oninput();
  assert.equal(options('#tileApp').children.length,1);
  press('#tileApp','Epic Games');
  assert.equal($('#tileName').value,'Epic Games');assert.equal(options('#tileApp').hidden,true);
  click($('#saveTile'));assert.equal(apps[0].id,'epic');assert.equal(apps[0].name,'Epic Games');assert.equal(apps[0].type,'app');
  ctx.openTile('app',0);press('#tileType','Keyboard shortcut');assert.ok($('#appField').classList.contains('hidden'));assert.equal($('#keyField').classList.contains('hidden'),false);
  $('#tileKeys').value='ctrl+shift+s';$('#tileName').value='Shortcut';click($('#saveTile'));assert.equal(apps[0].type,'hotkey');assert.equal(apps[0].keys,'CTRL+SHIFT+S');
  ctx.openTile('app',0);press('#tileType','Launch PC app');$('#appSearch').value='absent';$('#appSearch').oninput();assert.match(options('#tileApp').textContent,/No matching options/);
  $('#appSearch').value='';$('#appSearch').oninput();assert.ok(labelButton('#tileApp','<img src=x>')); // displayed literally, never interpolated into HTML
  await click($('#refreshApps'));assert.equal(actions[0].body.type,'refresh_apps');assert.equal(options('#tileApp').hidden,false);
  press('#tileApp','VS Code');assert.equal($('#tileName').value,'VS Code');click($('#saveTile'));assert.equal(apps[0].id,'vscode');
  ctx.openTile('custom',0);press('#tileWide','Wide');click($('#saveTile'));assert.equal(custom[0].wide,true);assert.equal(custom[0].keys,'WIN+SHIFT+S');assert.equal(custom[0].icon,'camera');
  assert.deepEqual(saves,['app','app','app','custom']);
  ctx.openTile('custom',-1);press('#tileType','Multi-action');
  $('#tileName').value='Gaming sequence';
  press('#stepType0','Delay');
  assert.ok($('#stepValue0').children.length);
  const wait=$('#stepValue0').children[0];wait.value='1000';wait.oninput();
  click($('#addMacroStep'));press('#stepType1','Launch PC app');press('#macroApp1','Epic Games');
  click($('#saveTile'));assert.equal(custom[1].type,'macro');assert.deepEqual(JSON.parse(JSON.stringify(custom[1].steps)),[{type:'wait',ms:1000},{type:'app',id:'epic'}]);
  console.log('PASS: macro editor creates an ordered delay and app step.');

  console.log('PASS: custom picker: search, select, no matches, refresh, app/hotkey switch, saving, width, literal labels.');
  ctx.openTile('app',-1);
  assert.equal($('#appField').classList.contains('hidden'),false);
  const baseAPI=ctx.api,registered={id:'custom_example',name:'Portable Tool',source:'Custom location'};
  ctx.api=async(path,body)=>{
    actions.push({path,body});
    if(body.type==='custom_app_begin')return {job:'local-picker',status:'pending'};
    if(body.type==='custom_app_status')return {job:'local-picker',status:'added',app:registered};
    throw Error('Unexpected API request');
  };
  await click($('#browseCustomApp'));
  assert.equal($('#tileName').value,'Portable Tool');
  assert.match(trigger('#tileApp').getAttribute('aria-label'),/Portable Tool/);
  assert.match($('#customAppStatus').textContent,/added/);
  assert.deepEqual(actions.slice(-2).map(x=>JSON.parse(JSON.stringify(x.body))),[{type:'custom_app_begin'},{type:'custom_app_status',job:'local-picker'}]);
  click($('#saveTile'));assert.equal(apps.at(-1).id,'custom_example');assert.equal(apps.at(-1).type,'app');assert.equal(apps.at(-1).iconMode,'auto');
  ctx.openTile('app',-1);ctx.api=async()=>({job:'cancelled-picker',status:'cancelled'});
  await click($('#browseCustomApp'));assert.match($('#customAppStatus').textContent,/No app was added/);
  ctx.api=baseAPI;
  console.log('PASS: custom executable registration selects the returned app ID, with no file path sent from the phone; cancellation leaves the editor unchanged.');
  // The settings use the same custom picker, while keeping original API payloads.
  ctx.latest={media_input:'auto',discord_input:'scan',media:{backend:'mock'}};
  ctx.discordDefaults={Microphone:'CTRL+ALT+SHIFT+F9'};
  ctx.settings={wallpaper:'plain',ambient:0};ctx.colors=[];ctx.theme=()=>{};ctx.poll=()=>{};
  ctx.action=async(body)=>{actions.push({path:'/api/action',body});return true};
  vm.runInContext(snippet('function discordSettings()', "$('#discordSettings').onclick")+snippet('function showSettings()', "$('#mediaSettings').onclick"),ctx);
  ctx.showMediaSettings();click(trigger('#mediaMode'));await press('#mediaMode','Legacy media keys');assert.equal(ctx.latest.media_input,'legacy');
  assert.equal(actions.at(-1).body.name,'media_input');
  ctx.action=async()=>false;click(trigger('#mediaMode'));await press('#mediaMode','Automatic');assert.match(trigger('#mediaMode').getAttribute('aria-label'),/Legacy media keys/);
  ctx.action=async(body)=>{actions.push({path:'/api/action',body});return true};
  ctx.discordSettings();click(trigger('#discordMode'));await press('#discordMode','Discord UI');assert.equal(ctx.latest.discord_input,'direct');
  assert.equal(actions.at(-1).body.name,'discord_input');
  ctx.showSettings();click(trigger('#wallpaper'));press('#wallpaper','Violet');assert.equal(ctx.settings.wallpaper,'purple');
  console.log('PASS: themed Media/Discord/Wallpaper choices, original preference payloads, and failed preference rollback.');
  actions.length=0;
  // Evaluate real auto-profile selection logic with fake application status.
  ctx.profiles=[{id:'default',rules:[]},{id:'edit',rules:['blender.exe']}];ctx.manualId='default';ctx.activeProfile=ctx.profiles[0];ctx.autoHold=null;ctx.foregroundName=null;ctx.settings.autoProfiles=true;ctx.editApps=false;ctx.editCustom=false;add('div','overlay');
  ctx.activateProfile=id=>ctx.activeProfile=ctx.profiles.find(p=>p.id===id);
  vm.runInContext(snippet('function syncProfile(data)', 'let editApps=false'),ctx);
  ctx.syncProfile({performance:{foreground:'blender.exe'}});assert.equal(ctx.activeProfile.id,'edit');
  ctx.syncProfile({performance:{foreground:'explorer.exe'}});assert.equal(ctx.activeProfile.id,'default');
  ctx.editApps=true;ctx.syncProfile({performance:{foreground:'blender.exe'}});assert.equal(ctx.activeProfile.id,'default');
  console.log('PASS: automatic profile switching and edit-mode guard.');
  // Run the actual v1.0.4 media handlers as a regression.
  elements.clear();
  for(const m of html.split('<script>')[0].matchAll(/<(\w+)[^<>]*?\bid="([^"]+)"/g))add(m[1],m[2]);
  const data=()=>({media:{playing,title:'Brave',artist:'Brave',duration:180,position:20,seek:true},audio:[],discord:[],auto_open:true});
  ctx.poll=async()=>ctx.update(data());
  vm.runInContext(snippet('function update(data)', 'async function poll()')+snippet('async function mediaControl(id','$(\'#progress\').onpointerdown'),ctx);
  ctx.update(data());const play=$('#mediaPlay');assert.equal(play.getAttribute('aria-label'),'Pause');
  await click(play);assert.equal(play.getAttribute('aria-label'),'Play');assert.match(play.innerHTML,/#play/);
  await click(play);assert.equal(play.getAttribute('aria-label'),'Pause');await click($('#mediaPrev'));await click($('#mediaNext'));
  assert.deepEqual(actions.map(x=>x.body.id),['play','play','prev','next']);assert.equal($('#play').innerHTML,'');
  console.log('PASS: media handlers still send Play/Pause, Previous, Next; icon tracks playback state.');
  const mic=add('button','micControl'),deaf=add('button','deafControl');
  ctx.$=q=>q.includes('Microphone')?mic:q.includes('Deafen')?deaf:$(q);
  vm.runInContext('let discordVoiceRevision=-1,discordVoice=null;'+snippet('function renderDiscordState(', 'function update(data)'),ctx);
  ctx.renderDiscordState({muted:true,deafened:false,revision:20});
  assert.match(mic.innerHTML,/#mic-off/);assert.equal(mic.getAttribute('aria-pressed'),'true');assert.match(deaf.innerHTML,/#headphones"/);
  ctx.renderDiscordState({muted:false,deafened:true,revision:19});assert.match(mic.innerHTML,/#mic-off/);
  ctx.renderDiscordState({muted:false,deafened:true,revision:21});assert.match(deaf.innerHTML,/#headphones-off/);assert.match(mic.innerHTML,/#mic"/);
  ctx.renderDiscordState(null,true);assert.equal(mic.dataset.state,'unknown');assert.equal(deaf.getAttribute('aria-pressed'),undefined);
  vm.runInContext(snippet('function gridRows(','function fitWidgets()')+snippet('function appPages(','function renderAppPage('),ctx);
  const plan=ctx.widgetGridPlan(Array.from({length:9},()=>({wide:true})),330,210);
  assert.equal(plan.rows,3);assert.equal(plan.cols,3);assert.equal(plan.small,true);
  const pages=ctx.appPages([{wide:true},{wide:false},{wide:false},{wide:true}],2);
  assert.deepEqual(Array.from(pages,p=>p.length),[3,1]);
  console.log('PASS: confirmed Discord mute/deafen icons, stale response protection, widget packing and launcher pagination.');

})().catch(e=>{console.error(e);process.exitCode=1});
