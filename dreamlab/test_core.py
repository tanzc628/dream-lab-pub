"""Synthetic, offline regression tests for the standalone 3D viewer (Node 18+)."""
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from gsbench import splats

CORE = Path(__file__).with_name("web") / "core.js"
NODE = which("node")

# All scene files live in the test's temporary directory. No HTTP server is used.
SETUP = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
global.window = {location: {href: "https://viewer.invalid/"}};
const core = require(process.argv[1]);
function file(name) {
  return Uint8Array.from(fs.readFileSync(name)).buffer;
}
const camera = {
  w:64, h:40, fx:50, fy:40, cx:31.5, cy:18.5,
  world_to_camera:[[1,0,0,0],[0,1,0,0],[0,0,1,0]],
  background:[0.2,0.4,0.6]
};
function close(x,y) {
  assert.ok(Math.abs(x-y)<1e-5, x+" differs from "+y);
}
"""


@unittest.skipUnless(NODE, "Install Node.js 18+ to run the 3D viewer tests")
class SplatCoreTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.point = np.array([0, 0, 2, .04, .08, .03, 1, 0, 0, 0, .8, .2, .1, .75],
                              dtype=np.float32)
        splats.write(self.folder / "single", [self.point])

    def node(self, source):
        run = subprocess.run([NODE, "-e", SETUP + source, str(CORE.resolve())],
                             cwd=self.folder, capture_output=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace"))

    def test_degrees_and_rejected_files(self):
        for degree, n in enumerate((0, 9, 24, 45)):
            splats.write(self.folder / str(degree),
                         [np.r_[self.point, np.arange(n, dtype=np.float32)]])
        self.node(r"""
for (let i=0; i<4; i++) {
  const g=core.decode(file(String(i)));
  assert.equal(g.degree,i);
  assert.equal(g.count,1);
  assert.equal(g.data.length,14);
  close(g.data[4],.08);
  close(g.data[10],.8);
  close(g.data[13],.75);
}
const input=file("1");
function change(from,to) {
  const txt=Buffer.from(input).toString("latin1").replace(from,to);
  return Uint8Array.from(Buffer.from(txt,"latin1")).buffer;
}
assert.throws(()=>core.decode(input.slice(0,-1)));
assert.throws(()=>core.decode(change("f_rest_0","f_rest_9")));
assert.throws(()=>core.decode(change("f_dc_0","f_dc_1")));
assert.throws(()=>core.decode(change("vertex 1","vertex 2000001")),/2,000,000/);
new DataView(input).setFloat32(input.byteLength-4,NaN,true);
assert.throws(()=>core.decode(input));
""")

    def test_duplicates_signs_movement_and_filtering(self):
        old, gone, added = (self.point.copy() for _ in range(3))
        old[10], gone[0], added[0] = .2, -.5, .5
        edited, flipped = old.copy(), self.point.copy()
        edited[13], flipped[6], flipped[0] = .3, -1, -0.
        splats.write(self.folder / "before", [self.point, old, gone])
        splats.write(self.folder / "after", [edited, flipped, added])
        self.node(r"""
const a=core.decode(file("before")), b=core.decode(file("after"));
const matches=core.match(a,b);
assert.deepEqual(Array.from(matches.pair),[1,0,-1]);
assert.deepEqual(matches.counts,[1,1,1,1]);
const scene=core.build(a,b), pose=core.initial(camera,null,scene);
core.sort(scene,pose,null);
assert.equal(core.visible(scene,core.BEFORE),3);
assert.equal(core.visible(scene,core.AFTER),3);
assert.equal(core.visible(scene,core.UNION),4);
core.sort(scene,pose,[.5,0,2,.01]);
assert.equal(core.visible(scene,core.BEFORE),0);
assert.equal(core.visible(scene,core.AFTER),1);
assert.deepEqual(core.build(a,a).counts,[3,0,0,0]);
""")

    def test_projection_camera_controls_and_software_color(self):
        self.node(r"""
assert.deepEqual(core.reproject(camera,[0,0,2]),[31.5/64,18.5/40]);
assert.deepEqual(core.reproject({...camera,world_to_camera:[[1,0,0,1],[0,1,0,0],[0,0,1,1]]},
                              [0,0,1]),[56.5/64,18.5/40]);
for(const p of [[0,0,-2],[0,0,0],[3,0,1],[0,-5,1]])
  assert.equal(core.reproject(camera,p),null);
assert.equal(core.reproject(null,[1,0,1]),null);
const a=core.decode(file("single")), scene=core.build(a,a);
const pose=core.initial(camera,null,scene);
const m=core.project(pose,64,40), e=new Float64Array(6);
assert.ok(core.ellipse(scene.data,0,m,e));
[31.5,18.5,2,1.3,0,2.86].forEach((v,k)=>close(e[k],v));
core.sort(scene,pose,null);
assert.equal(core.hit(scene,m,core.BEFORE,31.5,18.5,0),0);
assert.equal(core.hit(scene,m,core.AFTER,0,0,0),-1);
const bytes=new Uint8ClampedArray(64*40*4), accum=new Float32Array(bytes.length);
const center=(18*64+31)*4;
assert.ok(core.paint(scene,m,core.BEFORE,0,-1,1,accum,bytes));
assert.deepEqual(Array.from(bytes.slice(0,4)),[51,102,153,255]);
[.65,.25,.225,1].forEach((v,k)=>assert.ok(Math.abs(bytes[center+k]-v*255)<1));
const clipped=core.project(core.initial({...camera,near:3}),64,40);
assert.equal(core.ellipse(scene.data,0,clipped,e),false);
core.preview(scene,clipped,core.BEFORE,-1,bytes);
assert.deepEqual(Array.from(bytes.slice(center,center+4)),[51,102,153,255]);
const box=[.25,0,.5,.5], crop=core.project(core.initial(camera,box),64,40);
close(crop.fx,80); close(crop.fy,64);
close(crop.cx+(.5*64-camera.cx)/camera.fx*crop.fx,32);
close(crop.cy+(.25*40-camera.cy)/camera.fy*crop.fy,20);
core.pan(pose,5,-3,m);
core.ellipse(scene.data,0,core.project(pose,64,40),e);
close(e[0],36.5); close(e[1],15.5);
core.zoom(pose,m,36.5,15.5,.5);
core.ellipse(scene.data,0,core.project(pose,64,40),e);
close(e[0],36.5); close(e[1],15.5);
core.orbit(pose,32,-15);
assert.notDeepEqual(pose.forward,[0,0,1]);
const other={w:64,h:40,f:37,world_to_camera:[...camera.world_to_camera,[0,0,0,1]]};
const changed=core.project(core.initial(other),64,40);
close(changed.fx,37); close(changed.fy,37); close(changed.cx,32);
assert.throws(()=>core.initial({...other,near:0}));
assert.throws(()=>core.initial({...other,background:[0,2,0]}));
assert.throws(()=>core.initial({...other,world_to_camera:other.world_to_camera.slice(1)}));
""")

    def test_mount_focus_replace_destroy_and_safe_labels(self):
        splats.write(self.folder / "sh", [np.r_[self.point, np.ones(45)]])
        self.node(r"""
// A small DOM adapter exercises the public API without a browser or GPU.
const poison='</div><span id="unexpected">input</span>';
const frames=new Map(), observers=new Set(), requests=[];
let sequence=0;
global.requestAnimationFrame=fn=>{frames.set(++sequence,fn);return sequence;};
global.cancelAnimationFrame=id=>frames.delete(id);
function flush() {
  const queue=[...frames.values()];
  frames.clear();
  for(const fn of queue) fn();
}
global.ResizeObserver=class {
  observe(){ observers.add(this); }
  disconnect(){ observers.delete(this); }
};
class Element {
  constructor(tag){
    this.tag=tag;
    this.style={setProperty(){}};
    this.children=[];
    this.dataset={};
    this.clientWidth=64;this.clientHeight=40;
  }
  set innerHTML(value){ throw Error("Unexpected markup"); }
  append(child){ if(typeof child!=="string") this.children.push(child); }
  querySelector(key){ return this.querySelectorAll(key)[0]; }
  querySelectorAll(key){
    const [part,next]=key.split(" ");
    const data=/^\[data-(\w+)(?:="([^"]*)")?\]$/.exec(part);
    function matches(el) {
      if(data) return data[1] in el.dataset && (data[2]===undefined||el.dataset[data[1]]===data[2]);
      if(part[0]===".") return (el.className||"").split(" ").includes(part.slice(1));
      return el.tag===part;
    }
    return this.children.flatMap(el=>[
      ...(matches(el)?(next?el.querySelectorAll(next):[el]):[]), ...el.querySelectorAll(key)
    ]);
  }
  replaceChildren(child){ this.child=child; }
  remove(){ this.removed=true; }
  addEventListener(type,fn,options){ this.signal=options.signal; this["on"+type]=fn; }
  setAttribute(name,value){
    if(name.startsWith("data-")) this.dataset[name.slice(5)]=String(value);
    else this[name]=String(value);
  }
  getContext(type){
    if(type!=="2d") return null;
    return {
      createImageData:(width,height)=>({width,height,data:new Uint8ClampedArray(width*height*4)}),
      putImageData:frame=>{this.image=frame.data.slice();},
      drawImage(){}
    };
  }
}
global.document=new Element();
document.createElement=tag=>new Element(tag);
document.createElementNS=(ns,tag)=>new Element(tag);
const host=new Element(), before="/asset/0011", after="/asset/0022";
global.fetch=async (url,opts)=>{
  assert.equal(opts.mode,"same-origin");
  assert.equal(opts.redirect,"error");
  const path=new URL(url).pathname;
  requests.push(path);
  return new Response(file(path===before?"single":"sh"));
};
(async()=>{
  const {mount}=window.SplatCore;
  const first=mount(host,{before,after,camera,label:poison,leftTitle:poison,onTrack:()=>{}});
  first.focus([0,0,.5,.5]);
  assert.ok(await first.ready);
  const el=host.child, q=s=>el.querySelector(s);
  assert.equal(q('[data-op="track"]').textContent,"在各机位追踪此点");
  assert.equal(q(".gs3-l").textContent,poison);
  assert.ok(q(".gs3-r").textContent.includes(poison));
  assert.equal(q('[data-tag="0"]').querySelector("b").textContent,"1");
  assert.equal(q('[data-mode="split"]')["aria-pressed"],"true");
  assert.equal(q('[data-tag="1"]').disabled,true);
  assert.match(q(".gs3-warning").textContent,/DC/);
  assert.match(q(".gs3-backend").textContent,/选框.*软件/);
  first.focus(null);flush();
  const image=q(".gs3-main").image;
  first.setCamera({...camera,cx:8});flush();
  assert.notDeepEqual(q(".gs3-main").image,image);
  assert.throws(()=>first.focus([0,0,1,2]));
  assert.throws(()=>first.setCamera({...camera,fx:0}));
  first.setCamera(camera);flush();
  assert.deepEqual(q(".gs3-main").image,image);
  el.onclick({target:{closest:()=>q('[data-mode="blink"]')}});
  assert.equal(q('[data-mode="blink"]')["aria-pressed"],"true");
  first.focus([0,0,.25,.25]);
  const second=mount(host,{before,after:before,camera});
  assert.ok(await second.ready);
  assert.deepEqual(requests,[before,after,before]);
  assert.ok(el.removed && el.signal.aborted);
  assert.equal(observers.size,1);
  second.destroy();second.destroy();second.setCamera(null);
  assert.equal(frames.size,0);
  assert.equal(observers.size,0);
  const refused=mount(host,{before,after:"//elsewhere.invalid/model",camera});
  assert.equal(await refused.ready,false);
  assert.equal(requests.length,3);
  const pending=mount(host,{before,after,camera});
  pending.destroy();
  assert.equal(await pending.ready,false);
  assert.equal(observers.size,0);
})().catch(error=>{console.error(error);process.exitCode=1;});
""")


if __name__ == "__main__":
    unittest.main()
