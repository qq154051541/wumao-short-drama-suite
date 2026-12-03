"""/studio 前端契约回归：用 Node 运行页面脚本，不启动浏览器或生成器。"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import unittest


HERE = Path(__file__).resolve().parent
STUDIO = HERE / "director_studio.html"
SOURCE = STUDIO.read_text(encoding="utf-8")
SCRIPT = re.search(r"<script>\n(.*?)\n</script>", SOURCE, re.S).group(1)
BOOTSTRAP = """const qs=new URLSearchParams(location.search);
if(qs.get('seg'))SEG=qs.get('seg').toUpperCase();
reloadAll().then(()=>{if(qs.get('selftest')==='1')runSelfTest();});"""
assert SCRIPT.count(BOOTSTRAP) == 1, "自举代码变化后需同步契约夹具"

NODE = r"""
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync(process.env.STUDIO_TEST_SOURCE,'utf8').match(/<script>\n([\s\S]*?)\n<\/script>/)[1];
const config=JSON.parse(fs.readFileSync(process.env.STUDIO_TEST_CONFIG,'utf8'));
const caseSource=fs.readFileSync(process.env.STUDIO_TEST_CASE,'utf8');
const requests=[],storage=new Map(),nodes=new Map(),listeners={};
const baseLedger={schema:'wumao-continuity/1.0',segment:'S02',scene:'场景',objects:[{id:'table',name:'桌',x:40,y:40}],characters:[{id:'lin',name:'林',subject:'Subject 1',opening:{x:20,y:20,presence:true,posture:'standing',facing:'N'}}],shots:[{id:'shot-1',start:0,end:2,lead_subject:'lin',dialogue:[]}]};
const report={status:'pass',errors:[],warnings:[],reference_errors:[],evidence:{text_only:true,film_verified:false,dialogue_text_verified:true,speaker_binding_verified:true}};
const manifest={root:'fixture',title:'测试剧目',episodes:[{id:'E01',title:'第一集',segs:[{id:'S01'},{id:'S02'}]}]};
const detail={id:'S02',title:'场景',duration:2,prompt_txt:'服务器提示词',shots:[],pictures:[]};
function node(id){
  if(!nodes.has(id))nodes.set(id,{id,value:'',textContent:'',innerHTML:'',hidden:false,disabled:false,dataset:{},style:{},classList:{_s:new Set(),add(...x){x.forEach(v=>this._s.add(v));},remove(...x){x.forEach(v=>this._s.delete(v));},toggle(v,on){if(on===undefined)on=!this._s.has(v);if(on)this._s.add(v);else this._s.delete(v);return on;},contains(v){return this._s.has(v);}},closest(){return null;},querySelectorAll(){return [];},querySelector(){return null;},setPointerCapture(){},addEventListener(){}});
  return nodes.get(id);
}
const document={
  getElementById:node,
  querySelector(){return null;},querySelectorAll(){return [];},
  createElement(){return node('created-'+nodes.size);},body:{prepend(){},appendChild(){}}
};
const localStorage={getItem:k=>storage.has(k)?storage.get(k):null,setItem:(k,v)=>storage.set(k,String(v)),removeItem:k=>storage.delete(k)};
let fetchImpl=async(path,opt={})=>{
  requests.push({path,opt});
  if(path==='/api/manifest')return {ok:true,status:200,json:async()=>manifest};
  if(path==='/api/episode/E01')return {ok:true,status:200,json:async()=>({markdown:'剧本'})};
  if(path.startsWith('/api/segment/')&&path.endsWith('/save'))return {ok:true,status:200,json:async()=>({ok:true})};
  if(path.startsWith('/api/segment/'))return {ok:true,status:200,json:async()=>detail};
  if(path.startsWith('/api/continuity/')&&opt.method==='POST')return {ok:true,status:200,json:async()=>({ok:true,ledger:structuredClone(baseLedger),report})};
  if(path.startsWith('/api/continuity/'))return {ok:true,status:200,json:async()=>({ledger:structuredClone(baseLedger),report:structuredClone(report)})};
  return {ok:true,status:200,json:async()=>({ok:true,job:'job-1'})};
};
const sandbox={console,document,localStorage,__storage:storage,__fixtures:{baseLedger,detail,manifest,node},fetch:(...a)=>fetchImpl(...a),location:{search:''},URLSearchParams,URL,Blob,structuredClone,setTimeout,clearTimeout,confirm:()=>true,navigator:{},window:{addEventListener:(k,f)=>{listeners[k]=f;}}};
vm.createContext(sandbox);
vm.runInContext(source.replace(/const qs=new URLSearchParams\(location\.search\);\nif\(qs\.get\('seg'\)\)SEG=qs\.get\('seg'\)\.toUpperCase\(\);\nreloadAll\(\)\.then\(\(\)=>\{if\(qs\.get\('selftest'\)==='1'\)runSelfTest\(\);\}\);/,''),sandbox);
const tests={
  test_clean_load_and_force_snapshot: async()=>{
    storage.set('studio-draft:fixture:S02',JSON.stringify({...baseLedger,scene:'脏稿'}));
    vm.runInContext(`MANIFEST=structuredClone(__fixtures.manifest)`,sandbox);
    const result=await vm.runInContext(`loadSegment('S02',true)`,sandbox);
    assert.equal(result,true);
    assert.equal(vm.runInContext('BUSY',sandbox),false);
    assert.equal(requests.filter(r=>r.path==='/api/segment/S02').length,1);
    assert.equal(vm.runInContext('LEDGER.scene',sandbox),'场景');
    assert.equal(vm.runInContext(`__fixtures.node('toast').textContent`,sandbox),'');
    assert.equal(storage.has('studio-draft:fixture:S02'),false);
    assert.equal(vm.runInContext('DIRTY',sandbox),false);
    storage.set('studio-draft:fixture:S02',JSON.stringify({...baseLedger,scene:'脏稿'}));
    await vm.runInContext(`loadSegment('S02',false)`,sandbox);
    assert.equal(vm.runInContext('LEDGER.scene',sandbox),'脏稿');
    assert.equal(vm.runInContext('DIRTY',sandbox),true);
  },
  test_only_dirty_drafts_persist: async()=>{
    vm.runInContext(`LEDGER=structuredClone(__fixtures.baseLedger);MANIFEST={root:'fixture'};SEG='S02';PROMPT_BASE=__fixtures.detail.prompt_txt;PROMPT_DIRTY=false;`,sandbox);
    const writes=[];sandbox.localStorage.setItem=(k,v)=>{writes.push(k);storage.set(k,String(v));};
    vm.runInContext(`markDirty(false)`,sandbox);
    assert.equal(writes.length,0);
    vm.runInContext(`markDirty(true)`,sandbox);
    assert.deepEqual(writes,['studio-draft:fixture:S02']);
    assert.equal(JSON.parse(storage.get('studio-draft:fixture:S02'))._selected,undefined);
  },
  test_prompt_guards_refresh_switch_and_compile: async()=>{
    await vm.runInContext(`loadSegment('S02',true)`,sandbox);
    vm.runInContext(`__fixtures.node('promptBox').value='新提示词';promptEdited();`,sandbox);
    assert.equal(vm.runInContext('PROMPT_DIRTY',sandbox),true);
    assert.equal(vm.runInContext('REPORT',sandbox),null);
    let confirms=0;sandbox.confirm=()=>{confirms++;return false;};
    await vm.runInContext(`reloadAll()`,sandbox);
    vm.runInContext(`selectSegment('S01')`,sandbox);
    assert.equal(confirms,2);
    assert.match(vm.runInContext(`__fixtures.node('promptBox').value`,sandbox),/新提示词/);
    const before=requests.length;
    await vm.runInContext(`saveAndCompile()`,sandbox);
    assert.equal(requests.length,before);
  },
  test_save_lock_and_new_edit_preserved: async()=>{
    await vm.runInContext(`loadSegment('S02',true)`,sandbox);
    vm.runInContext(`__fixtures.node('ledgerJSON').value=JSON.stringify({...__fixtures.baseLedger,scene:'提交版本'});ledgerEdited();`,sandbox);
    let release;
    fetchImpl=async(path,opt={})=>{requests.push({path,opt});await new Promise(r=>{release=r;});return {ok:true,status:200,json:async()=>({ok:true,ledger:{...baseLedger,scene:'提交版本'},report})};};
    assert.equal(vm.runInContext(`__fixtures.node('toast').textContent`,sandbox),'');
    const pending=vm.runInContext(`postLedger(false)`,sandbox);
    await new Promise(r=>setImmediate(r));
    assert.equal(vm.runInContext('BUSY',sandbox),true);
    const during=requests.length;
    vm.runInContext(`postLedger(false)`,sandbox);
    assert.equal(requests.length,during);
    vm.runInContext(`__fixtures.node('ledgerJSON').value=JSON.stringify({...__fixtures.baseLedger,scene:'后来编辑'});ledgerEdited();`,sandbox);
    release();
    await pending;
    assert.equal(vm.runInContext('LEDGER.scene',sandbox),'后来编辑');
    assert.equal(vm.runInContext('DIRTY',sandbox),true);
    assert.match(vm.runInContext(`__fixtures.node('toast').textContent`,sandbox),/新改动仍保留/);
  },
  test_click_selection_rerenders_without_prompt_replacement: async()=>{
    await vm.runInContext(`loadSegment('S02',true)`,sandbox);
    let sideRenders=0;
    const original=sandbox.document.querySelector;
    sandbox.document.querySelector=()=>null;
    const originalSide=sandbox.renderSide;
    sandbox.renderSide=(...a)=>{sideRenders++;};
    const fakeToken={classList:{add(){},remove(){}},closest(){return {querySelectorAll(){return [];}};},setPointerCapture(){}};
    vm.runInContext(`startDrag({button:0,pointerId:1,preventDefault(){}},0,characters()[0],__token)`,Object.assign(sandbox,{__token:fakeToken}));
    assert.equal(vm.runInContext('LEDGER._selected[0]',sandbox),'lin');
    assert.equal(sideRenders,1);
    assert.equal(vm.runInContext(`__fixtures.node('promptBox').value`,sandbox),detail.prompt_txt);
    vm.runInContext(`endDrag()`,sandbox);
    sandbox.document.querySelector=original;
    sandbox.renderSide=originalSide;
  },
  test_edit_invalidates_and_failure_restores_server_report: async()=>{
    await vm.runInContext(`loadSegment('S02',true)`,sandbox);
    vm.runInContext(`setState(0,'lin','posture','seated')`,sandbox);
    assert.equal(vm.runInContext('REPORT',sandbox),null);
    assert.equal(vm.runInContext('canRegenerate()',sandbox),false);
    const failed={status:'blocked',errors:[{code:'BAD_LEDGER',message:'坏台账'}],warnings:[],reference_errors:[{code:'MISSING_REFERENCE_SLOTS',message:'缺参考图',field:'Picture 1'}],evidence:{text_only:true,film_verified:false}};
    fetchImpl=async()=>({ok:false,status:400,json:async()=>({error:'continuity blocked',report:failed})});
    await vm.runInContext(`postLedger(true)`,sandbox);
    assert.equal(vm.runInContext('REPORT.reference_errors.length',sandbox),1);
    assert.match(node('gateList').innerHTML,/MISSING_REFERENCE_SLOTS/);
    assert.match(node('gateAlert').innerHTML,/共 2 项/);
  },
  test_api_error_feedback_and_save_prompt_lock: async()=>{
    await vm.runInContext(`loadSegment('S02',true)`,sandbox);
    let release;
    fetchImpl=async(path,opt={})=>{requests.push({path,opt});if(path.endsWith('/save'))await new Promise(r=>{release=r;});return {ok:true,status:200,json:async()=>path.endsWith('/save')?{ok:true}:detail};};
    node('promptBox').value='待保存提示词';
    const pending=vm.runInContext(`savePrompt()`,sandbox);
    await new Promise(r=>setImmediate(r));
    assert.equal(vm.runInContext('BUSY',sandbox),true);
    const during=requests.length;
    await vm.runInContext(`savePrompt()`,sandbox);
    assert.equal(requests.length,during);
    release();await pending;
    assert.equal(vm.runInContext('PROMPT_DIRTY',sandbox),false);
    assert.equal(vm.runInContext('REPORT',sandbox),null);
    fetchImpl=async()=>{throw Error('网络中断');};
    await vm.runInContext(`postLedger(false)`,sandbox);
    assert.match(node('toast').textContent,/保存失败：网络中断/);
  },
  test_reload_actually_loads_selected_segment: async()=>{
    fetchImpl=async(path)=>{
      requests.push({path});
      if(path==='/api/manifest')return {ok:true,status:200,json:async()=>manifest};
      if(path==='/api/segment/S01')return {ok:true,status:200,json:async()=>({...detail,id:'S01'})};
      if(path==='/api/continuity/S01')return {ok:true,status:200,json:async()=>({ledger:{...baseLedger,segment:'S01'},report})};
      if(path==='/api/episode/E01')return {ok:true,status:200,json:async()=>({markdown:'剧本'})};
      throw Error('unexpected '+path);
    };
    await vm.runInContext(`reloadAll()`,sandbox);
    assert.equal(vm.runInContext('SEG',sandbox),'S01');
    assert.equal(vm.runInContext('BUSY',sandbox),false);
    assert.ok(requests.some(r=>r.path==='/api/segment/S01'));
    assert.match(node('toast').textContent,/数据已刷新/);
  },
  test_prompt_save_preserves_later_edit: async()=>{
    await vm.runInContext(`loadSegment('S02',true)`,sandbox);
    let release;
    fetchImpl=async(path,opt={})=>{requests.push({path,opt});if(path.endsWith('/save'))await new Promise(r=>{release=r;});return {ok:true,status:200,json:async()=>path.endsWith('/save')?{ok:true}:detail};};
    node('promptBox').value='提交版本';vm.runInContext(`promptEdited()`,sandbox);
    const pending=vm.runInContext(`savePrompt()`,sandbox);
    await new Promise(r=>setImmediate(r));
    node('promptBox').value='后来编辑';vm.runInContext(`promptEdited()`,sandbox);
    release();await pending;
    assert.equal(node('promptBox').value,'后来编辑');
    assert.equal(vm.runInContext('PROMPT_DIRTY',sandbox),true);
    assert.match(node('toast').textContent,/后来的提示词改动仍未保存/);
  },
  test_continuity_http_error_does_not_open_empty_ledger: async()=>{
    fetchImpl=async(path)=>({ok:path==='/api/manifest',status:path==='/api/manifest'?200:500,json:async()=>path==='/api/manifest'?manifest:{error:'continuity unavailable'}});
    const result=await vm.runInContext(`loadSegment('S02',true)`,sandbox);
    assert.equal(result,false);
    assert.equal(vm.runInContext('SEG',sandbox),null);
    assert.equal(vm.runInContext('BUSY',sandbox),false);
    assert.match(node('toast').textContent,/continuity unavailable/);
  }
};
(async()=>{for(const name of config.tests){requests.length=0;storage.clear();await tests[name]();console.log('PASS '+name);}})().catch(e=>{console.error(e);process.exitCode=1;});
"""


def run_node(test, extra=""):
    if shutil.which("node") is None:
        raise RuntimeError("需要 Node.js 才能运行 /studio 脚本契约回归")
    config = Path(__file__).with_name(".director_studio_node_config.json")
    payload = Path(__file__).with_name(".director_studio_node_payload.js")
    try:
        config.write_text(json.dumps({"tests": [test]}), encoding="utf-8")
        payload.write_text(extra, encoding="utf-8")
        env = os.environ.copy()
        env["STUDIO_TEST_SOURCE"] = str(STUDIO)
        env["STUDIO_TEST_CONFIG"] = str(config)
        env["STUDIO_TEST_CASE"] = str(payload)
        return subprocess.run(
            ["node", "-e", NODE],
            text=True, encoding="utf-8", errors="replace", capture_output=True, cwd=HERE, timeout=30, env=env,
        )
    finally:
        config.unlink(missing_ok=True)
        payload.unlink(missing_ok=True)


class DirectorStudioContractTests(unittest.TestCase):
    def check_node(self, test):
        result = run_node(test)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS " + test, result.stdout)

    def test_clean_load_and_force_snapshot(self):
        self.check_node("test_clean_load_and_force_snapshot")

    def test_only_dirty_drafts_persist(self):
        self.check_node("test_only_dirty_drafts_persist")

    def test_prompt_guards_refresh_switch_and_compile(self):
        self.check_node("test_prompt_guards_refresh_switch_and_compile")

    def test_save_lock_and_new_edit_preserved(self):
        self.check_node("test_save_lock_and_new_edit_preserved")

    def test_click_selection_rerenders_without_prompt_replacement(self):
        self.check_node("test_click_selection_rerenders_without_prompt_replacement")

    def test_edit_invalidates_and_failure_restores_server_report(self):
        self.check_node("test_edit_invalidates_and_failure_restores_server_report")

    def test_api_error_feedback_and_save_prompt_lock(self):
        self.check_node("test_api_error_feedback_and_save_prompt_lock")

    def test_reload_actually_loads_selected_segment(self):
        self.check_node("test_reload_actually_loads_selected_segment")

    def test_prompt_save_preserves_later_edit(self):
        self.check_node("test_prompt_save_preserves_later_edit")

    def test_continuity_http_error_does_not_open_empty_ledger(self):
        self.check_node("test_continuity_http_error_does_not_open_empty_ledger")


if __name__ == "__main__":
    unittest.main()
