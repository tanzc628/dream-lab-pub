"""Exercise the comparison controller offline with only the DOM methods it uses."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node.js is optional")
class CompareTests(unittest.TestCase):
    def run_js(self, checks):
        result = subprocess.run(
            ["node", "-"], input=_DOM + checks, capture_output=True, encoding="utf-8",
            cwd=Path(__file__).parent, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_assets_and_views(self):
        self.run_js(r"""
const bad = ["//elsewhere.test/test", "data:,1", "javascript:alert(1)", "blob:https://lab.test/id",
             "https://name@lab.test/path", "http://lab.test/file", "https://lab.test:9000/path"];
const label = "<img src=x onerror='alert(1)'>";
const many = [input, candidate, {key:"target", label, src:"/asset/t"}, {key:"B", src:"/asset/b"},
              ...bad.map((src,i) => ({key:"bad"+i, src, diff:src}))];
const changes = [];
const api = mount(host, {views:[view, {id:label,w:800,h:600,images:many}], start:1,
                         onChange:i=>changes.push(i), onInspect:()=>{}});
assert.equal(all("dc-image").length, 11);
assert.equal(all("dc-label")[2].textContent, label);
assert.equal(all("dc-original").length, 4);
assert.equal(buttons("看三维").length, 1);
buttons("差异图")[0].onclick();
assert.deepEqual(all("dc-image").map(el=>el.src).filter(Boolean),
                 ["g","d","t","b"].map(k=>"https://lab.test/asset/"+k));
assert.equal(all("dc-original")[1].href, "https://lab.test/asset/a");
api.select(0);
assert.equal(all("dc-image").length, 2);
buttons("差异图")[0].onclick();
assert.equal(all("dc-image")[1].src, "https://lab.test/asset/a");
api.select(0);
api.select(-1);
api.destroy();
api.select(1);
assert.deepEqual(changes,[1,0]);
assert.equal(host.children.length,0);
""")

    def test_focus_and_synchronized_pan(self):
        self.run_js(r"""
let inspected;
const note = "<script>text</script>";
const boxes = [{alias:"A",view:"side",box:[780,570,20,30],note}];
const changes = [];
const api = mount(host, {views:[view,{...view,id:"side"}], boxes, onChange:i=>changes.push(i),
                         onInspect:(...args)=>{inspected=args;}});
const inspect = () => { buttons("看三维")[0].onclick(); return inspected; };
assert.deepEqual(inspect(),["A",0,null]);
api.focus(0);
assert.deepEqual(changes,[0,1]);
assert.deepEqual(all("dc-note").map(el=>el.hidden),[true,false]);
assert.ok(all("dc-note")[1].textContent.includes(note));
assert.ok(all("dc-rect").every(el=>!el.hidden && el.style.left==="97.5%"));
assert.deepEqual(inspect(),["A",1,[15/16,15/16,1/16,1/16]]);
buttons("全图")[0].onclick();
const frame = all("dc-frame")[0];
const p = {pointerId:1,isPrimary:true,clientX:200,clientY:150,button:0,detail:1};
frame.onclick(p);
assert.deepEqual(inspect(),["A",1,[0.25,0.25,0.5,0.5]]);
frame.onpointerdown(p);
frame.onpointermove({...p,clientX:100,clientY:300});
frame.onpointerup(p);
frame.onclick(p);
assert.deepEqual(inspect(),["A",1,[0.375,0,0.5,0.5]]);
api.select(0);
assert.deepEqual(inspect(),["A",0,null]);
assert.ok(all("dc-note").every(el=>el.hidden));
""")

    def test_pin_reprojects_and_clears_when_out_of_frame(self):
        self.run_js(r"""
const api = mount(host, {views:[view,{...view,id:"side"}],
                         locate:v=>v.id==="side"?null:[.25,.75]});
assert.equal(all("dc-pin").length,2);
assert.ok(all("dc-pin").every(el=>el.style.left==="25%" && el.style.top==="75%"));
api.select(1);
assert.equal(all("dc-pin").length,0);
""")

    def test_no_diff_or_assets(self):
        self.run_js(r"""
const noDiff = {...view,images:[input, {...candidate,diff:undefined}]};
const api = mount(host, {views:[noDiff],boxes:[{view:"unknown",alias:"A",box:[1,1,1,1]}]});
api.focus(0);
assert.ok(buttons("差异图")[0].hidden);
assert.ok(all("dc-select")[1].hidden);
assert.equal(buttons("看三维").length,0);
api.destroy();
const empty = mount(host,{views:[]});
empty.select(0);
empty.focus(0);
empty.destroy();
assert.equal(host.children.length,0);
""")


_DOM = r"""
const assert = require("node:assert/strict");
class Element {
  get parentElement() { return this.parent; }
  children = [];
  style = { setProperty(name,value) { this[name]=value; } };
  classList = { add(){}, remove(){}, toggle(){} };
  setAttribute(name,value) { this[name]=value; }
  getAttribute(name) { return this[name]; }
  removeAttribute(name) { delete this[name]; }
  append(child) { this.children.push(child); child.parent=this; }
  replaceChildren(...children) { this.children=children; }
  remove() { this.parent.children=this.parent.children.filter(c=>c!==this); }
  scrollIntoView() {}
  setPointerCapture() {}
  getBoundingClientRect() { return {left:0,top:0,width:400,height:300}; }
  set innerHTML(_) { throw Error("Unexpected HTML"); }
}
global.window = {location:new URL("https://lab.test/")};
global.document = {createElement:()=>new Element()};
require("./web/compare.js");
const {mount} = window.DreamCompare;
const host = new Element();
const descendants = el => [el,...el.children.flatMap(descendants)];
const all = name => descendants(host).filter(el=>el.className===name);
const buttons = text => all("dc-action").filter(el=>el.textContent===text);
const input = {key:"G0",src:"/asset/g"};
const candidate = {key:"A",src:"/asset/a",diff:"/asset/d",points:0};
const view = {id:"front",w:800,h:600,images:[input,candidate]};
"""
