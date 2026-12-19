"use strict";
(() => {
  const $=id=>document.getElementById(id);
  const put=(host, tag, cls="", body="")=>{
    const el=document.createElement(tag);
    if (cls) el.className=cls;
    el.textContent=String(body ?? "");
    host.append(el);
    return el;
  };
  function button(host,label,fn,cls="btn"){
    const b=put(host,"button",cls,label); b.type="button"; b.onclick=fn;return b;
  }
  function pick(host,label,options,value,change) {
    const field=put(host,"label","",label);
    const el=put(field,"select");
    el.setAttribute("aria-label",label);
    for(const [id,name] of options)el.add(new Option(name,String(id)));
    el.value=String(value);
    el.onchange=()=>change(el.value);
    return el;
  }
  function link(host,url,label) {
    if(!/^\/asset\/[0-9a-f]{64}$/.test(url))return;
    const a=put(host,"a","",label);a.href=url;a.target="_blank";a.rel="noopener";
    return a;
  }
  function image(host,url,caption){
    const a=link(host,url,"");
    if(!a)return;
    a.className="pic";
    const img=put(a,"img");img.alt=caption;img.src=url;
    img.onerror=()=>{a.replaceChildren();put(a,"span","box","预览不可用，请刷新并检查源文件。")};
    put(host,"small","",caption+"　·　点击查看原图");
  }
  const state={draft:"草稿",prepared:"已备题",collecting:"收稿中",blind:"匿名评议",revealed:"复议中",
    completed:"已结案",report:"独立报告",archived:"仅归档",unavailable:"暂不可读"};
  const kind={real:"实拍",synthetic:"合成",custom:"外部导入",gsbench:"对比报告"};
  const names={mae:"全图 MAE",full:"全图 MAE",inside:"区域内",outside:"区域外",target:"目标区",
    keep:"稳定区",light:"光变区",thin:"细结构",reveal:"新露面",harmed:"稳定区退步比例",
    improved:"稳定区改善比例",drift:"稳定区改动",bbox:"投影框像素",blends:"有效混合次数"};
  const day=s=>String(s || "").slice(0,10);
  const fmt=v=>v==null?"—":Number.isInteger(v)&&v>1?v.toLocaleString():Number(v).toFixed(5);
  const has=o=>o&&Object.keys(o).length>0;
  let index=[],current=null,page="",view=0,inspect=null,side=null,take=0,follow=false;
  let ui=null,comparison=null,version=0,checking=false,previous="",active="";
  const content=$("content");
  const events=()=>current.timeline||[];
  function dispose(){
    ui?.destroy();comparison?.destroy();ui=null;comparison=null;
    content.replaceChildren();
  }
  function remember(){
    if(!current)return;
    const hash=new URLSearchParams({id:current.id,tab:page,v:String(view+1)});
    history.replaceState(null,"","#"+hash);
  }
  function message(t=""){$("error").hidden=!t;$("error").textContent=t}
  function highlight(){
    for(const b of $("cases").children)b.setAttribute("aria-current",String(b.dataset.id===active));
  }
  function listing(){
    if($("toolbox").open)toolbox();
    const q=$("search").value.trim().toLowerCase();
    $("cases").replaceChildren();
    $("total").textContent=index.length+" 项";
    for(const r of index){
      const type=state[r.state]||r.state;
      if(![r.title,type,kind[r.kind],r.kind,r.id].join(" ").toLowerCase().includes(q))continue;
      const entry=button($("cases"),"",()=>openRun(r),"case");
      entry.dataset.state=r.state;entry.dataset.id=r.id;
      put(entry,"b","",r.title);
      put(entry,"small","",[type,r.views?r.views+" 机位":r.snapshots?r.snapshots+" 份快照":null,
          day(r.created)].filter(Boolean).join(" · "));
      entry.title=r.title+"  "+r.id;
    }
    if(q&&!$("cases").children.length)put($("cases"),"small","","没有匹配的记录");
    highlight();
  }
  function describe(r){
    $("detail").hidden=false;$("empty").hidden=true;
    $("title").textContent=r.title;
    $("badge").textContent=state[r.state]||r.state;
    $("question").textContent=r.question||"";
    const meta=[kind[r.kind]||r.kind,day(r.created),r.id];
    if(r.expected)meta.push("已登记 "+r.received+"/"+r.expected+" 组");
    if(r.views.length)meta.push(r.views.length+" 个视角");
    if(r.boxes.length)meta.push(r.boxes.length+" 个标注框");
    $("meta").textContent=meta.filter(Boolean).join("　/　");
    document.title=r.title+" · Dream Lab";
  }
  function section(host,title,txt){
    const s=put(host,"section","section");put(s,"h2","",title);
    if(txt)put(s,"div","story",txt);
    return s;
  }
  function expand(host,title,text){
    const d=put(host,"details","card");
    put(d,"summary","",title);put(d,"div","story",text);return d;
  }
  function modelSet(){
    const all=new Map(Object.entries(current.models));
    events().forEach((s,i)=>{
      if(s.kind==="ply")all.set("@"+i,{label:[s.alias,s.label].filter(Boolean).join(" · "),path:s.src});
    });
    return all;
  }
  function metrics(host,values){
    const ks=Object.keys(values||{}), fields=Array.from(new Set(ks.flatMap(k=>Object.keys(values[k]))));
    if(!ks.length||!fields.length)return;
    const title=k=>current.views.flatMap(v=>v.images).find(im=>im.key===k)?.label||
                    current.models[k]?.label||k;
    const scroll=put(host,"div","scroll"), t=put(scroll,"table"), head=put(t,"tr");
    for(const value of ["项目",...ks.map(title)])put(head,"th","",value);
    for(const f of fields){
      const tr=put(t,"tr");put(tr,"td","",names[f]||f).title=f;
      for(const k of ks)put(tr,"td","",fmt(values[k][f]));
    }
  }
  function pictures(box){
    const point=Array.isArray(box)?box:null;
    let locate;
    if(point){
      const bar=put(content,"div","row");
      const label=put(bar,"small");
      button(bar,"停止追踪",()=>switchTab("views"));
      locate=v=>{
        const xy=SplatCore.reproject(v.camera,point);
        label.textContent=xy?"绿圈标出同一个高斯中心的投影。切换机位可继续追踪，遮挡需自行判断。":
          v.camera?"选中的高斯中心在画幅外或相机后方。":"该视角缺少相机参数。";
        return xy;
      };
    }
    const h=put(content,"div"),footer=put(content,"div");
    const inspectModel=(key,i,rect)=>{
      view=i;inspect=rect;side=key;switchTab("three");
    };
    comparison=DreamCompare.mount(h,{views:current.views,boxes:current.boxes,start:view,
      locate,onInspect:inspectModel,onChange:i=>{
        view=i;remember();footer.replaceChildren();
        const v=current.views[i];
        if(v.mask)link(footer,v.mask,"查看本机位的区域掩码");
        if(has(v.values)){put(footer,"h2","","本机位读数");metrics(footer,v.values)}
      }});
    if(Number.isInteger(box))comparison.focus(box);
    if(current.state==="blind")put(content,"p","box","此处只读。记录初评请在收到的 blind/review/index.html 中操作。");
    if(current.models.post)put(content,"p","hint","G★ 是从完成态资料另建的一份高斯，只作参照。三维预览与正式评分的渲染方式可能不同。");
    if(current.boxes.length){
      const marks=section(content,"从标注回到画面");
      current.boxes.forEach((b,j)=>button(marks,b.alias+"　"+b.view+"　"+b.note,()=>comparison.focus(j),"box"));
    }
  }
  function three(){
    const choices=modelSet();
    const base=choices.has("G0")?"G0":choices.keys().next().value;
    let left=base,right=choices.has(side)?side:Array.from(choices.keys()).find(x=>x!==base)||base;
    let selected=current.views[view]?.camera?view:current.views.findIndex(v=>v.camera);
    const controls=put(content,"div","selector"),viewport=put(content,"div"),note=put(content,"p","hint");
    const opts=Array.from(choices,([id,v])=>[id,v.label||id]);
    const camera=()=>current.views[selected]?.camera;
    function redraw(){
      ui?.destroy();
      const a=choices.get(left),b=choices.get(right);
      note.textContent=(camera()?"相机取自该机位。":"没有可用相机，先按点分布自动取景。")+
        " 拖动旋转，右键平移，滚轮缩放。匹配依据为完全相同的中心，移动可能显示为一删一增。高阶模型仅预览直流颜色。";
      ui=SplatCore.mount(viewport,{before:a.path,after:b.path,camera:camera(),
                                   onTrack:camera()&&current.views.some(v=>v.images.length)?
                                     point=>switchTab("views",point):null,
                                   leftTitle:a.label,rightTitle:b.label,label:b.label});
      if(inspect&&camera())ui.focus(inspect);
    }
    pick(controls,"左侧",opts,left,x=>{left=x;redraw()});
    pick(controls,"右侧",opts,right,x=>{right=side=x;redraw()});
    const angles=current.views.flatMap((v,i)=>v.camera?[[i,v.id]]:[]);
    if(angles.length)pick(controls,"机位",angles,selected,x=>{
      selected=view=Number(x);inspect=null;ui.setCamera(camera());remember();
    });
    if(current.views.some(v=>v.images.length))button(controls,"回到图像",()=>switchTab("views"));
    redraw();
  }
  function process(){
    const items=events();
    if(follow)take=items.length-1;
    take=Math.min(take,items.length-1);
    const row=put(content,"div","selector"),stage=put(content,"div");
    const draw=()=>{
      const x=items[take];
      stage.replaceChildren();controls.value=take;
      prev.disabled=take===0;next.disabled=take===items.length-1;
      live.setAttribute("aria-pressed",String(follow));
      if(x.kind==="ply"){
        button(stage,"在三维中检查这份快照",()=>{inspect=null;side="@"+take;switchTab("three")},"btn primary");
      }else image(stage,x.src,x.label);
      if(x.note)put(stage,"p","story",x.note);
      if(x.tools?.length)put(stage,"p","hint","记录的工具　"+x.tools.join(" · "));
      if(x.created)put(stage,"small","",x.created);
    };
    const manual=i=>{follow=false;take=i;draw()};
    const prev=button(row,"上一稿",()=>manual(take-1));
    const controls=pick(row,"阶段",items.map((s,i)=>[i,[s.alias,s.label].filter(Boolean).join(" · ")]),take,x=>manual(+x));
    const next=button(row,"下一稿",()=>manual(take+1));
    const live=button(row,"跟随最新",()=>{follow=!follow;if(follow)take=items.length-1;draw()});
    draw();
  }
  function material(){
    const list=current.materials;
    if(current.brief)expand(content,"委托原文",current.brief).open=!list.length;
    if(!list.length)return;
    const controls=put(content,"div","selector section"),body=put(content,"div");
    const draw=i=>{
      body.replaceChildren();
      const g=list[i];
      put(body,"p","hint",g.note);
      const photos=g.files.filter(f=>f.src);
      const extra=g.files.filter(f=>!f.src);
      if(photos.length){
        const row=put(body,"div","selector"),frame=put(body,"div");
        const show=j=>{frame.replaceChildren();image(frame,photos[j].src,photos[j].name)};
        if(photos.length>1)pick(row,"文件",photos.map((f,j)=>[j,(j+1)+" / "+photos.length+" · "+f.name]),0,j=>show(+j));
        show(0);
      }
      if(extra.length)expand(body,"其余附件 · 只列名称",extra.map(f=>f.name).join("\n")).open=true;
    };
    pick(controls,"资料组",list.map((g,i)=>[i,g.label+" ("+g.files.length+")"]),0,i=>draw(+i));
    draw(0);
  }
  function toolbox(){
    const host=$("uses"),groups=new Map();
    const expanded=new Set([...host.querySelectorAll("details[open]")].map(d=>d.dataset.key));
    host.replaceChildren();
    let total=0;
    for(const run of index){
      for(const p of run.tools||[]){
        total++;
        const reports=new Set(p.reported);
        for(const name of new Set([...reports,...Object.keys(p.counts)])){
          if(!name.trim())continue;
          if(!groups.has(name))groups.set(name,[]);
          const count=Object.hasOwn(p.counts,name)?p.counts[name]:null;
          groups.get(name).push({run,alias:p.alias,report:reports.has(name),count});
        }
      }
    }
    if(!groups.size){
      put(host,"p","box","还没有可汇总的工具记录。交稿时可在 record.json 的 used_tools 填工具名，有调用计数时另填 counts。");
      return;
    }
    put(host,"small","",groups.size+" 个工具名 · "+total+" 份带工具记录的提交。缺项表示没有记录。");
    const sorted=[...groups].sort(([a,x],[b,y])=>y.length-x.length||a.localeCompare(b));
    for(const [name,rows] of sorted){
      const d=put(host,"details");d.dataset.key=name;d.open=expanded.has(name);
      const title=put(d,"summary","",name);
      const used=rows.filter(r=>r.report).length,counts=rows.filter(r=>r.count!=null);
      const calls=counts.reduce((s,r)=>s+r.count,0);
      const n=new Set(rows.map(r=>r.run.id)).size;
      put(title,"small","",n+" 个实验　作者填报 "+used+" 份　调用 "+
        (counts.length?calls.toLocaleString()+" 次（"+counts.length+" 份有计数）":"未记录"));
      for(const r of rows){
        const label=[r.run.title,r.alias,r.report?"作者填报":null,r.count==null?null:r.count+" 次"].filter(Boolean);
        button(d,label.join(" · "),async()=>{
          $("toolbox").close();
          await openRun(r.run);
          if(current?.id===r.run.id&&active===r.run.id){
            switchTab("people");
            const card=[...content.querySelectorAll(".card")].find(c=>c.dataset.alias===r.alias);
            card?.scrollIntoView({block:"nearest"});
          }
        });
      }
    }
  }
  function accounts(){
    const stack=put(content,"div","stack");
    for(const p of current.participants){
      const card=put(stack,"section","card");
      card.dataset.alias=p.alias||p.id||"未标名";
      put(card,"h3","",[p.alias||"未交",p.id,p.author].filter(Boolean).join(" · "));
      if(p.tools)put(card,"p","","允许条件　"+p.tools);
      if(p.memory)put(card,"p","","经验条件　"+p.memory);
      if(p.used_tools?.length)put(card,"p","","作者填报　"+p.used_tools.join(" · "));
      if(p.notes)put(card,"p","story",p.notes);
      const detail=[p.hardware,p.count!=null?p.count.toLocaleString()+" 颗":null,
        p.minutes_limit?"计划 "+p.minutes_limit+" 分钟":null,p.minutes!=null?"实际 "+p.minutes+" 分钟":null,
        p.gpu_minutes!=null?"GPU "+p.gpu_minutes+" 分钟":null,p.cost!=null?"费用 "+p.cost+" "+(p.currency||""):null];
      put(card,"small","",detail.filter(Boolean).join("　/　")||"没有成本记录");
      if(p.flags?.length)put(card,"p","box",p.flags.join(" · "));
      if(has(p.counts)){
        const list=put(card,"div","row");
        for(const [k,v] of Object.entries(p.counts))put(list,"span","pill",k+" × "+v);
      }
    }
    if(has(current.controls))expand(content,"共同条件",Object.entries(current.controls).map(([k,v])=>k+"　"+v).join("\n"));
    put(content,"p","hint","调用次数不等于节省的时间。费用和用时由作者记录，缺失项不按零计算。");
  }
  function reading(){
    if(current.opinion)section(content,"初评",current.opinion);
    if(current.boxes.length){
      const list=section(content,"局部标注");
      current.boxes.forEach((b,i)=>{
        if(current.views.length)button(list,b.view+" · "+b.alias+"　"+b.note,()=>switchTab("views",i),"box");
        else put(list,"p","box",b.view+" · "+b.alias+"　"+b.note);
      });
    }
    if(current.reflection)section(content,"复议",current.reflection);
    if(current.proposal)section(content,"下一题",current.proposal);
  }
  function scores(){
    metrics(content,current.metrics);
    put(content,"p","hint","像素差是复核线索。各区域可能重叠，空值显示为 —。比较前请核对相机、掩码和参考来源。");
  }
  function progress(){
    put(content,"p","box",current.state==="draft"?"实验计划已登记，尚未封包。":
        "等待正式稿件。作者发布的中间版本会出现在「过程」中。");
    if(current.expected)put(content,"p","story","已收件或记录未交　"+current.received+" / "+current.expected);
  }
  function switchTab(key,box){
    dispose();
    const tabs=[
      ["views","图像对照",pictures,current.views.some(v=>v.images.length)],
      ["three","三维检查",three,modelSet().size>0],
      ["process","过程",process,events().length],
      ["materials","作者资料",material,current.brief||current.materials.length],
      ["reading","评议",reading,current.opinion||current.boxes.length||current.reflection||current.proposal],
      ["metrics","分区指标",scores,has(current.metrics)],
      ["people","工具与成本",accounts,current.participants.length],
      ["progress","进度",progress,["draft","prepared","collecting"].includes(current.state)]
    ].filter(x=>x[3]);
    const activeTab=tabs.find(t=>t[0]===key)||tabs[0];
    $("tabs").replaceChildren();
    if(!activeTab){put(content,"p","hint","没有可展示的材料。");return}
    page=activeTab[0];
    for(const [id,title] of tabs){
      const b=button($("tabs"),title,()=>{if(id==="three")inspect=null;switchTab(id)},"");
      b.setAttribute("aria-pressed",String(id===page));
    }
    activeTab[2](box);remember();
  }
  async function get(url){
    const r=await fetch(url,{cache:"no-store"});
    if(!r.ok)throw Error("无法读取本机记录");
    return r.json()
  }
  async function openRun(r,keep=false){
    const ticket=++version;
    active=r.id;highlight();message();
    if(!keep){page="";view=0;side=null;inspect=null;take=0;follow=false}
    if(r.state==="unavailable"){
      dispose();current=null;$("detail").hidden=true;
      message(r.error+"（"+r.detail+"）");return
    }
    try{
      const value=await get("/api/run/"+r.id);
      if(ticket!==version)return;
      if(keep&&current?.id===value.id&&page==="process"&&!follow){
        const src=events()[take]?.src;
        const idx=value.timeline.findIndex(s=>s.src===src);
        if(idx>=0)take=idx;
      }
      current=value;
      view=Math.min(Math.max(0,view),Math.max(0,current.views.length-1));
      describe(current);switchTab(page);
    }catch{
      if(ticket!==version)return;
      dispose();current=null;$("detail").hidden=true;message("记录发生变化，请刷新或检查本机归档。")
    }
  }
  async function refresh(force=false){
    if(checking)return;checking=true;
    try{
      index=await get("/api/index"+(force?"?refresh=1":""));
      if($("network").classList.contains("bad")){previous="";message()}
      $("network").textContent="本机 · 每 5 秒更新";$("network").classList.remove("bad");
      const fingerprint=JSON.stringify(index);
      if(force||fingerprint!==previous||(!current&&active)){
        previous=fingerprint;listing();
        $("empty").hidden=!!index.length;
        if(!index.length){
          ++version;active="";current=null;dispose();message();$("detail").hidden=true;return
        }
        if(!active){
          const params=new URLSearchParams(location.hash.slice(1));
          active=params.get("id")||"";
          page=params.get("tab")||"";
          view=Math.max(0,(Number.parseInt(params.get("v"),10)||1)-1);
        }
        const item=index.find(r=>r.id===active);
        if(!item)await openRun(index[0]);
        else if(force||!current||item.revision!==current.revision)await openRun(item,true);
      }
    }catch{
      $("network").textContent="连接中断";$("network").classList.add("bad");
      message("无法连接观察室。请查看启动终端，确认本机服务仍在运行。")
    }finally{checking=false}
  }
  $("search").oninput=listing;
  $("tools").onclick=()=>{toolbox();$("toolbox").showModal()};
  $("back").onclick=()=>$("toolbox").close();
  $("refresh").onclick=()=>refresh(true);
  $("help").onclick=$("guide").onclick=()=>$("manual").showModal();
  $("close").onclick=()=>$("manual").close();
  refresh();setInterval(refresh,5000);
})();
