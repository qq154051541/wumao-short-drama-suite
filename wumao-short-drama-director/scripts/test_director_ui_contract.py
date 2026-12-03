"""/board 前端契约回归：执行页面脚本，验证关键交互而不启动浏览器。"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import unittest


HERE = Path(__file__).resolve().parent
UI = HERE / "director_ui.html"
SOURCE = UI.read_text(encoding="utf-8")
SCRIPT = re.search(r"<script>\n(.*?)\n</script>", SOURCE, re.S).group(1)
BOOTSTRAP = re.search(r"refresh\(\)\.then\(\(\)=>\{.*?\n\}\)\.catch\(e=>\{.*?\n\}\);", SCRIPT, re.S)
assert BOOTSTRAP is not None, "找不到初始化自举代码，需同步契约夹具"

NODE = r"""
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync(process.env.UI_TEST_SOURCE,'utf8').replace(/\r\n/g,'\n').match(/<script>\n([\s\S]*?)\n<\/script>/)[1]
  .replace(/refresh\(\)\.then\(\(\)=>\{[\s\S]*?\n\}\)\.catch\(e=>\{[\s\S]*?\n\}\);/,'');
const config=JSON.parse(fs.readFileSync(process.env.UI_TEST_CONFIG,'utf8'));
const caseSource=fs.readFileSync(process.env.UI_TEST_CASE,'utf8');
const nodes=new Map(),listeners={},windowListeners={},requests=[],toasts=[];
let fetchImpl=async(path,opt={})=>{requests.push({path,opt});return {ok:true,status:200,json:async()=>({ok:true})};};
let activeElement=null;
function matches(el,selector){
  selector=selector.trim();
  if(selector==='.tab.on')return el.classList.contains('tab')&&el.classList.contains('on');
  if(selector.startsWith('.'))return el.classList.contains(selector.slice(1));
  if(selector.startsWith('#'))return el.id===selector.slice(1);
  return el.tagName===selector;
}
class El{
  constructor(id,tag='div'){
    this.id=id;this.tagName=tag;this.value='';this.textContent='';this.innerHTML='';this.hidden=false;
    this.disabled=false;this.tabIndex=0;this.dataset={};this.style={};this.attrs={};this.children=[];
    this.offsetParent={};this.isConnected=true;this.selectionStart=0;this.selectionEnd=0;this._listeners={};this.inert=false;
    const classes=new Set();
    this.classList={add(...x){x.forEach(v=>classes.add(v));},remove(...x){x.forEach(v=>classes.delete(v));},
      contains(v){return classes.has(v);},toggle(v,on){if(on===undefined)on=!classes.has(v);if(on)classes.add(v);else classes.delete(v);return on;}};
  }
  setAttribute(k,v){this.attrs[k]=String(v);if(k==='tabindex')this.tabIndex=Number(v);if(k==='aria-hidden')this.ariaHidden=String(v);}
  getAttribute(k){return Object.hasOwn(this.attrs,k)?this.attrs[k]:null;}
  hasAttribute(k){return Object.hasOwn(this.attrs,k);}
  removeAttribute(k){delete this.attrs[k];if(k==='tabindex')this.tabIndex=0;}
  addEventListener(k,f){(this._listeners[k]||(this._listeners[k]=[])).push(f);}
  dispatch(k,e={}){for(const f of this._listeners[k]||[])f({preventDefault(){this.defaultPrevented=true;},...e});}
  appendChild(x){x.parent=this;this.children.push(x);return x;}
  prepend(x){x.parent=this;this.children.unshift(x);}
  contains(x){for(let p=x;p;p=p.parent)if(p===this)return true;return false;}
  querySelector(s){return this.querySelectorAll(s)[0]||null;}
  querySelectorAll(s){const out=[];const walk=x=>{for(const c of x.children){if(s.split(',').some(k=>matches(c,k)))out.push(c);walk(c);}};walk(this);return out;}
  closest(s){for(let p=this;p;p=p.parent)if(matches(p,s))return p;return null;}
  focus(){activeElement=this;}
  setPointerCapture(){}
  pause(){}
  load(){}
  play(){return Promise.resolve();}
}
function node(id,tag){if(!nodes.has(id))nodes.set(id,new El(id,tag));return nodes.get(id);}
const tabs=['script','board','staging','prompt','refs','media','review','preview'].map(name=>{const x=node('tab-'+name,'button');x.dataset.t=name;return x;});
const panes=['script','board','staging','prompt','refs','media','review','preview'].map(name=>node('pane-'+name));
const skip=node('skip'),app=node('app'),sidebar=node('sidebar'),sidebarToggle=node('sidebarToggle'),main=node('main-content');
const document={
  activeElement:null,hidden:false,
  getElementById:node,
  querySelector(s){if(s==='.app')return app;if(s==='.skip-link')return skip;if(s==='.tab.on')return tabs.find(x=>x.classList.contains('on'))||null;if(s==='#sidebar .sidebar-close')return sidebar.querySelector('.sidebar-close');return null;},
  querySelectorAll(s){
    if(s==='.tab'||s==='#tabs .tab')return tabs;
    if(s==='.pane')return panes;
    if(s==='#pane-review button')return node('pane-review').querySelectorAll('button');
    return [];
  },
  createElement(tag){return node('created-'+nodes.size,tag);},body:{prepend(){},appendChild(){}},addEventListener(k,f){listeners[k]=f;}
};
Object.defineProperty(document,'activeElement',{get(){return activeElement;}});
const localStorage=(()=>{const store={};return {
  getItem(k){return Object.hasOwn(store,k)?store[k]:null;},
  setItem(k,v){store[k]=String(v);},
  removeItem(k){delete store[k];},
  __store:store};})();
const sandbox={console,document,localStorage,__fixtures:{nodes,node,tabs,panes,requests,toasts,store:localStorage.__store,listeners,windowListeners,setFetch(f){fetchImpl=f;},key(e){listeners.keydown?.(e);},unload(e){windowListeners.beforeunload?.(e);}},
  fetch:(...a)=>fetchImpl(...a),location:{search:'',pathname:'/board'},history:{replaceState(){}},URLSearchParams,URL,Blob,structuredClone,
  setTimeout(){return 0;},clearTimeout(){},setInterval(){return 1;},clearInterval(){},requestAnimationFrame(){return 1;},
  confirm:()=>true,navigator:{clipboard:{writeText:async()=>{}}},window:{addEventListener(k,f){windowListeners[k]=f;}}};
vm.createContext(sandbox);
vm.runInContext(source,sandbox);
const __fixtures=sandbox.__fixtures;
const run=code=>vm.runInContext(code,sandbox);
const tests={
  test_dirty_domains_are_independent:async()=>{
    run(`DIRTY=true;SHOT_DIRTY=false;CT.dirty=false;ASSET_DIRTY=false;clearShotDirty();`);
    assert.equal(run('DIRTY'),true);assert.equal(run('SHOT_DIRTY'),false);
    run(`markShotDirty();clearPromptDirty();`);
    assert.equal(run('SHOT_DIRTY'),true);assert.equal(run('DIRTY'),false);
    run(`DIRTY=true;CT.dirty=true;ASSET_DIRTY=true;REVIEW_DRAFTS['S02:1']='意见';`);
    assert.equal(run('hasUnsavedChanges()'),true);
    sandbox.confirm=()=>false;assert.equal(run('confirmDiscardChanges()'),false);
  },
  test_prompt_save_lock_and_later_edit:async()=>{
    run(`CUR='S02';CURTYPE='seg';REVIEW_SEG=null;__fixtures.node('editor').value='服务器版本';markDirty();`);
    __fixtures.setFetch(async(path,opt={})=>{requests.push({path,opt});await new Promise(r=>{globalThis.release=r;});return {ok:true,status:200,json:async()=>({ok:true})};});
    __fixtures.node('editor').value='提交版本';
    const pending=run(`savePrompt('S02')`);await new Promise(r=>setImmediate(r));
    assert.equal(run('SAVE_PROMPT_BUSY'),true);assert.equal(__fixtures.node('pane-prompt').querySelectorAll('button').length,0);
    await run(`savePrompt('S02')`);assert.equal(requests.length,1);
    __fixtures.node('editor').value='后来编辑';run(`markDirty()`);release();await pending;
    assert.equal(__fixtures.node('editor').value,'后来编辑');assert.equal(run('DIRTY'),true);assert.equal(run('SAVE_PROMPT_BUSY'),false);
  },
  test_shot_save_does_not_clear_prompt_dirty:async()=>{
    run(`CUR='S02';CURTYPE='seg';REVIEW_SEG=null;DIRTY=true;PROMPT_REVISION=1;__fixtures.node('editor').value='未保存提示词';markShotDirty();`);
    __fixtures.node('shotEditor').querySelectorAll=()=>[];
    __fixtures.setFetch(async(path)=>{requests.push({path});return {ok:true,status:200,json:async()=>({ok:true})};});
    await run(`saveShots('S02')`);
    assert.equal(run('DIRTY'),true);assert.equal(run('SHOT_DIRTY'),false);assert.equal(__fixtures.node('editor').value,'未保存提示词');
  },
  test_tabs_and_active_pane_shortcut:async()=>{
    run(`CUR='S02';CURTYPE='seg';savePrompt=()=>{globalThis.saved='prompt';};saveShots=()=>{globalThis.saved='shots';};ctSave=()=>{globalThis.saved='staging';};tab('board');`);
    assert.equal(__fixtures.node('pane-board').hidden,false);assert.equal(__fixtures.node('pane-script').hidden,true);
    assert.equal(__fixtures.tabs[1].tabIndex,0);assert.equal(__fixtures.tabs[0].tabIndex,-1);
    __fixtures.tabs[1].focus();__fixtures.node('tabs').dispatch('keydown',{key:'ArrowRight'});
    assert.equal(run('activeTabName()'),'staging');assert.equal(document.activeElement,__fixtures.tabs[2]);
    __fixtures.key({key:'s',ctrlKey:true,preventDefault(){}});assert.equal(run('globalThis.saved'),'staging');
  },
  test_modal_focus_trap_escape_and_restore:async()=>{
    const modal=__fixtures.node('lb'),first=__fixtures.node('lbFirst','button'),last=__fixtures.node('lbLast','button'),trigger=__fixtures.node('trigger','button');
    modal.children=[first,last];first.parent=last.parent=modal;modal.querySelectorAll=()=>[first,last];modal.querySelector=()=>first;
    trigger.focus();run(`showModal('lb')`);assert.equal(app.inert,true);assert.equal(document.activeElement,first);
    document.activeElement=last;__fixtures.key({key:'Tab',shiftKey:false,preventDefault(){}});assert.equal(document.activeElement,first);
    __fixtures.key({key:'Escape',preventDefault(){}});assert.equal(modal.style.display,'none');assert.equal(app.inert,false);assert.equal(document.activeElement,trigger);
  },
  test_sidebar_focus_trap_and_restore:async()=>{
    const first=__fixtures.node('sideFirst','button'),last=__fixtures.node('sideLast','button');
    sidebar.children=[first,last];first.parent=last.parent=sidebar;sidebar.querySelectorAll=()=>[first,last];sidebar.querySelector=()=>first;
    run(`openSidebar()`);assert.equal(main.inert,true);assert.equal(skip.inert,true);assert.equal(document.activeElement,first);
    document.activeElement=last;__fixtures.key({key:'Tab',shiftKey:false,preventDefault(){}});assert.equal(document.activeElement,first);
    __fixtures.key({key:'Escape',preventDefault(){}});assert.equal(main.inert,false);assert.equal(sidebarToggle.getAttribute('aria-expanded'),'false');assert.equal(document.activeElement,sidebarToggle);
  },
  test_review_draft_blocks_signoff_and_silent_refresh:async()=>{
    run(`CUR='S02';CURTYPE='seg';REVIEW_SEG='S02';REVIEW_CUR={fingerprint:'f'};REVIEW_DRAFTS['S02:1']='未提交';DIRTY=true;renderTree=()=>{globalThis.treeRenders=(globalThis.treeRenders||0)+1;};renderJobs=()=>{};`);
    __fixtures.setFetch(async(path)=>{requests.push({path});return {ok:true,status:200,json:async()=>({episodes:[],jobs:[]})};});
    await run(`submitReviewAction('approve','S02','f')`);assert.equal(requests.length,0);
    await run(`refresh(true)`);assert.equal(run('globalThis.treeRenders||0'),0);assert.equal(run('REVIEW_DRAFTS["S02:1"]'),'未提交');
  },
  test_production_detail_opens_review_tab:async()=>{
    run(`showView=v=>{globalThis.views=(globalThis.views||[]).concat(v);};selectSeg=(s,t)=>{globalThis.opened=[s,t];};`);
    run(`openProductionSegment('S02')`);assert.deepEqual(JSON.parse(JSON.stringify(run('globalThis.views'))),['tree']);assert.deepEqual(JSON.parse(JSON.stringify(run('globalThis.opened'))),['S02','review']);
  },
  test_poll_error_throttle_and_edit_protection:async()=>{
    run(`CUR='S02';CURTYPE='seg';DIRTY=true;POLL=1;selectSeg=()=>{globalThis.reloaded=true;};toast=(m)=>__fixtures.toasts.push(m);`);
    __fixtures.setFetch(async()=>({ok:true,status:200,json:async()=>({episodes:[],jobs:[]})}));
    await run(`pollJobs()`);assert.equal(run('globalThis.reloaded'),undefined);assert.equal(run('POLL'),null);
    __fixtures.setFetch(async()=>{throw Error('offline');});await run(`pollJobs()`);await run(`pollJobs()`);
    assert.equal(__fixtures.toasts.filter(x=>String(x).includes('offline')).length,1);
  },
  test_asset_close_guard_and_viewer_does_not_clear_dirty:async()=>{
    run(`ASSET_DIRTY=true;showModal('lb');`);sandbox.confirm=()=>false;run(`closeLb()`);
    assert.equal(run('ASSET_DIRTY'),true);assert.equal(__fixtures.node('lb').style.display,'flex');
    run(`openLb('/file/a.png','预览','image')`);assert.equal(run('ASSET_DIRTY'),true);
    sandbox.confirm=()=>true;run(`closeLb()`);assert.equal(run('ASSET_DIRTY'),false);assert.equal(__fixtures.node('lb').style.display,'none');
  },
  test_current_segment_click_preserves_draft:async()=>{
    run(`CUR='S02';CURTYPE='seg';DIRTY=true;__fixtures.node('editor').value='草稿';`);
    __fixtures.setFetch(async(path)=>{requests.push(path);throw Error('不应重载');});
    await run(`selectSeg('S02','prompt')`);assert.equal(requests.length,0);assert.equal(__fixtures.node('editor').value,'草稿');assert.equal(run('DIRTY'),true);
  },
  test_beforeunload_uses_all_dirty_domains:async()=>{
    run(`CUR='S02';DIRTY=false;SHOT_DIRTY=false;CT.dirty=false;ASSET_DIRTY=false;REVIEW_DRAFTS['S02:1']='意见';`);
    const event={prevented:false,preventDefault(){this.prevented=true;}};__fixtures.unload(event);assert.equal(event.prevented,true);
  },
  // ★2026-11-29 新增：树形剧本页「数据不展示」的回归覆盖。
  test_tree_labels_use_backend_titles:async()=>{
    assert.equal(run(`epLabel({title:'E01 · 无限面包和水，判我赢了？！'})`),'无限面包和水，判我赢了？！');
    assert.equal(run(`epLabel({title:'E09｜第九集标题'})`),'第九集标题');
    assert.equal(run(`epLabel({title:''})`),'（无标题）');
    // 场景名里带「·」（内·商超一层·日）不能被当编号前缀剥掉
    assert.equal(run(`epLabel({title:'内·商超一层·日'})`),'内·商超一层·日');
    assert.equal(run(`segLabel({title:'00:00–00:05｜林澈推门进入'})`),'林澈推门进入');
    assert.equal(run(`segLabel({title:'无限水和面包，每天一百点'})`),'无限水和面包，每天一百点');
  },
  test_script_block_renders_backend_payload:async()=>{
    const block=run(`scriptBlockHtml({kind:'block',text:'## SEG-11｜01:00–01:06｜内·商超地下车库·日\\n\\n林澈握紧撬棍。'})`);
    assert.ok(block.includes('剧本段落'),'block 形态缺少卡片标题');
    assert.ok(block.includes('<h2>'),'block 形态未把 markdown 标题渲染成 HTML');
    const table=run(`scriptBlockHtml({kind:'table',header:['段号','时间','叙事任务'],rows:[['SEG-01','00:00–00:05','醒来'],['SEG-02','00:05–00:11','换物资']],current:1,note:'第 2 段'})`);
    assert.ok(table.includes('<th>段号</th>'),'table 形态未渲染表头');
    assert.ok(table.includes('<tr class="cur"><td>SEG-02</td>'),'table 形态未高亮当前节拍行');
    assert.ok(table.includes('共 2 个节拍'),'table 形态未给出节拍总数');
    assert.ok(table.includes('第 2 段'),'table 形态未渲染后端 note');
    const none=run(`scriptBlockHtml({kind:'none',note:'剧本中未找到该段'})`);
    assert.ok(none.includes('empty'),'none 形态未走空状态');
    assert.ok(none.includes('剧本中未找到该段'),'none 形态未显示后端原因');
  },
  test_shot_wall_timing_uses_real_h3_timecodes:async()=>{
    // H3 线真实时间码是 `0-5.875s`（后端归一化输出），旧 parseTC 只认 mm:ss → 全为 0
    const r=run(`(()=>{const t=shotWallTiming([{time:'0-5.875s'},{time:'5.875-11.75s'}],5.875);return {total:t.totalDur,pcts:t.items.map(x=>x.pct),tc:t.items.map(x=>x.tcText)};})()`);
    assert.equal(r.total,11.75);
    assert.deepEqual(JSON.parse(JSON.stringify(r.pcts)),[50,50]);
    assert.ok(r.tc[0].includes('5.875s'),'未显示真实镜长');
    const t2=run(`shotWallTiming([{time:'00:00–00:05'},{time:'00:05–00:11'}],11)`);
    assert.equal(t2.totalDur,11);
    assert.deepEqual(JSON.parse(JSON.stringify(t2.items.map(x=>x.span))),[5,6]);
    // 总时长不得回退到写死的 10.125
    assert.notEqual(run(`shotWallTiming([{time:'0-5.875s'}],5.875).total`),10.125);
  },
  test_restore_validates_against_manifest:async()=>{
    run(`MANIFEST={episodes:[{id:'E01',segs:[{id:'E01-S01'},{id:'E01-S02'}]},{id:'E02',segs:[{id:'E02-S01'}]}]};`);
    run(`showView=v=>{globalThis.view=v;};selectSeg=(s,t)=>{globalThis.seg=[s,t];};selectEp=e=>{globalThis.ep=e;};toggleSeg=s=>{globalThis.toggled=s;};`);
    // ?view=tree&tab=script 没带对象 → 必须自动落到第一个真实段（否则页面停在占位符）
    run(`location.search='?view=tree&tab=script';restoreFromUrlOrStorage();`);
    assert.deepEqual(JSON.parse(JSON.stringify(run('globalThis.seg'))),['E01-S01','script']);
    // URL 里的段号已不存在 → 丢弃，回落到第一个真实段
    run(`location.search='?view=tree&seg=E99-S99&tab=prompt';restoreFromUrlOrStorage();`);
    assert.deepEqual(JSON.parse(JSON.stringify(run('globalThis.seg'))),['E01-S01','prompt']);
    // URL 里的段号有效 → 精确打开
    run(`location.search='?view=tree&seg=E02-S01&tab=prompt';restoreFromUrlOrStorage();`);
    assert.deepEqual(JSON.parse(JSON.stringify(run('globalThis.seg'))),['E02-S01','prompt']);
    // localStorage 恢复：失效 cur 丢弃
    __fixtures.store['director_ui_state']=JSON.stringify({view:'tree',curtype:'seg',cur:'E99-S99',tab:'script'});
    run(`location.search='';restoreFromUrlOrStorage();`);
    assert.deepEqual(JSON.parse(JSON.stringify(run('globalThis.seg'))),['E01-S01','script']);
    // localStorage 恢复：有效 cur 精确打开
    __fixtures.store['director_ui_state']=JSON.stringify({view:'tree',curtype:'seg',cur:'E02-S01',tab:'prompt'});
    run(`restoreFromUrlOrStorage();`);
    assert.deepEqual(JSON.parse(JSON.stringify(run('globalThis.seg'))),['E02-S01','prompt']);
  },
  test_char_card_falls_back_to_image_slot:async()=>{
    // 未登记的自动发现角色锚点 slot 是 image，旧写法只挑 full→face → 主图全空
    const html=run(`charCard({name:'路人甲',rank:'群演',anchors:[{slot:'image',path:'/file/a.png',exists:true,role:'角色形象图',segments:[]}]})`);
    assert.ok(html.includes('角色形象图'),'image 槽位未给出形态名');
    assert.ok(html.includes('/file/a.png'),'image 槽位未作为主图使用');
  },
  // ★2026-11-29 新增：全集连播改为逐集串联播放（不再依赖合并出来的全集文件）。
  test_full_playlist_chains_episodes_without_merged_file:async()=>{
    run(`MANIFEST={fullfilm:'',episodes:[
      {id:'E01',title:'E01 · 第一集',duration:64.625,film:'06_delivery/episodes/E01/E01.mp4'},
      {id:'E02',title:'E02 · 第二集',duration:64.625,film:'06_delivery/episodes/E02/E02.mp4'},
      {id:'E03',title:'E03 · 未成片',duration:0,film:''}]};`);
    const list=run(`fullPlaylist()`);
    assert.equal(list.length,2,'未成片的集必须从连播列表剔除');
    assert.equal(list[0].ep,'E01');
    assert.equal(list[0].src,'/file/06_delivery/episodes/E01/E01.mp4');
    assert.equal(list[1].start,64.625,'第二集起点必须是第一集时长');
    assert.equal(run(`fullPlaylist().reduce((a,x)=>a+x.dur,0)`),129.25);
    // 打开播放器：第一集自动起播，播放头指向 E01
    run(`openFull()`);
    assert.equal(run('FULL_CUR'),0);
    assert.equal(run('FULL_TOTAL'),129.25);
    assert.equal(__fixtures.node('fullvideo').src,'/file/06_delivery/episodes/E01/E01.mp4');
    // 一集播完 → 自动接下一集（核心诉求：连起来看，不用一集一集点）
    run(`__fixtures.node('fullvideo').onended()`);
    assert.equal(run('FULL_CUR'),1,'播完一集没有自动接下一集');
    assert.equal(__fixtures.node('fullvideo').src,'/file/06_delivery/episodes/E02/E02.mp4');
    // 末集播完不再越界
    run(`__fixtures.node('fullvideo').onended()`);
    assert.equal(run('FULL_CUR'),1);
    // 手动上下集
    run(`fullStep(-1)`);assert.equal(run('FULL_CUR'),0);
    run(`fullStep(1)`);assert.equal(run('FULL_CUR'),1);
    // 自动连播开关
    run(`fullToggleAuto()`);assert.equal(run('FULL_AUTO'),false);
    run(`fullToggleAuto()`);assert.equal(run('FULL_AUTO'),true);
  }
};
(async()=>{await tests[config.test]();console.log('PASS '+config.test);})().catch(e=>{console.error(e);process.exitCode=1;});
"""


def run_node(test):
    if shutil.which("node") is None:
        raise RuntimeError("需要 Node.js 才能运行 /board 脚本契约回归")
    config = Path(__file__).with_name(".director_ui_node_config.json")
    payload = Path(__file__).with_name(".director_ui_node_payload.js")
    try:
        config.write_text(json.dumps({"test": test}), encoding="utf-8")
        payload.write_text("", encoding="utf-8")
        env = os.environ.copy()
        env["UI_TEST_SOURCE"] = str(UI)
        env["UI_TEST_CONFIG"] = str(config)
        env["UI_TEST_CASE"] = str(payload)
        return subprocess.run(
            ["node", "-e", NODE], text=True, encoding="utf-8", errors="replace",
            capture_output=True, cwd=HERE, timeout=30, env=env,
        )
    finally:
        config.unlink(missing_ok=True)
        payload.unlink(missing_ok=True)


class DirectorUIContractTests(unittest.TestCase):
    def check_node(self, test):
        result = run_node(test)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS " + test, result.stdout)

    def test_static_keyboard_contract(self):
        self.assertNotRegex(SOURCE, r"<button\b(?![^>]*\btype=)[^>]*>", re.I)
        self.assertIn('role="tablist"', SOURCE)
        self.assertIn('aria-live="polite"', SOURCE)
        self.assertIn("visibility:hidden;pointer-events:none", SOURCE)
        self.assertIn(".side.open{transform:none;visibility:visible;pointer-events:auto}", SOURCE)
        self.assertNotIn("127.0.0.1:8770", SOURCE)

    def test_dirty_domains_are_independent(self):
        self.check_node("test_dirty_domains_are_independent")

    def test_prompt_save_lock_and_later_edit(self):
        self.check_node("test_prompt_save_lock_and_later_edit")

    def test_shot_save_does_not_clear_prompt_dirty(self):
        self.check_node("test_shot_save_does_not_clear_prompt_dirty")

    def test_tabs_and_active_pane_shortcut(self):
        self.check_node("test_tabs_and_active_pane_shortcut")

    def test_modal_focus_trap_escape_and_restore(self):
        self.check_node("test_modal_focus_trap_escape_and_restore")

    def test_sidebar_focus_trap_and_restore(self):
        self.check_node("test_sidebar_focus_trap_and_restore")

    def test_review_draft_blocks_signoff_and_silent_refresh(self):
        self.check_node("test_review_draft_blocks_signoff_and_silent_refresh")

    def test_production_detail_opens_review_tab(self):
        self.check_node("test_production_detail_opens_review_tab")

    def test_poll_error_throttle_and_edit_protection(self):
        self.check_node("test_poll_error_throttle_and_edit_protection")

    def test_asset_close_guard_and_viewer_does_not_clear_dirty(self):
        self.check_node("test_asset_close_guard_and_viewer_does_not_clear_dirty")

    def test_current_segment_click_preserves_draft(self):
        self.check_node("test_current_segment_click_preserves_draft")

    def test_beforeunload_uses_all_dirty_domains(self):
        self.check_node("test_beforeunload_uses_all_dirty_domains")

    def test_tree_labels_use_backend_titles(self):
        self.check_node("test_tree_labels_use_backend_titles")

    def test_script_block_renders_backend_payload(self):
        self.check_node("test_script_block_renders_backend_payload")

    def test_shot_wall_timing_uses_real_h3_timecodes(self):
        self.check_node("test_shot_wall_timing_uses_real_h3_timecodes")

    def test_restore_validates_against_manifest(self):
        self.check_node("test_restore_validates_against_manifest")

    def test_char_card_falls_back_to_image_slot(self):
        self.check_node("test_char_card_falls_back_to_image_slot")

    def test_full_playlist_chains_episodes_without_merged_file(self):
        # 连播不得再依赖「合并出来的全集文件」——没有该文件时旧实现直接罢工
        code_only = re.sub(r"/\*[\s\S]*?\*/", "", SOURCE)
        code_only = re.sub(r"(?m)//.*$", "", code_only)
        self.assertNotIn("MANIFEST.fullfilm", code_only)
        self.assertIn("fullLoad(FULL_CUR+1", code_only)
        self.check_node("test_full_playlist_chains_episodes_without_merged_file")

    def test_video_players_are_bounded_to_viewport(self):
        # 竖屏成片（9:16）若按宽度撑高会把高度算到容器宽的 1.78 倍，
        # 直接顶出窗口。Node 夹具没有排版引擎，这里只做样式源静态断言：
        # ① 每条作用在 video 上的规则都必须有高度上限；
        # ② 不得出现「width:100% 且不限高」的写法；
        # ③ 本段成片 / 本集成片 两个播放器必须等比缩放不裁切。
        blocks = re.findall(r"<style[^>]*>([\s\S]*?)</style>", SOURCE)
        self.assertTrue(blocks, "找不到内联样式表")
        css = re.sub(r"/\*[\s\S]*?\*/", "", "\n".join(blocks))
        rules = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        video_rules = [
            (sel.strip(), body)
            for sel, body in rules
            if re.search(r"\bvideo\b|\.media\b|\.seg-video\b", sel)
        ]
        self.assertGreaterEqual(
            len(video_rules), 5, "video 相关样式规则数量异常，可能漏掉新的播放器"
        )
        for sel, body in video_rules:
            flat = body.replace(" ", "")
            self.assertIn("max-height", flat, f"视频样式缺少高度上限，会顶出窗口：{sel}")
            if "width:100%" in flat:
                self.assertIn(
                    "max-height", flat, f"视频样式按宽度撑满且不限高：{sel}"
                )
        for sel, body in video_rules:
            if sel.startswith(".media") or sel.startswith(".seg-video"):
                flat = body.replace(" ", "")
                self.assertIn("object-fit:contain", flat, f"竖屏片会被拉伸变形：{sel}")
                self.assertIn("height:auto", flat, f"竖屏片需按固有比例缩放：{sel}")


if __name__ == "__main__":
    unittest.main()
