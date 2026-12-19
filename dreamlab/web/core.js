/* A self-contained Gaussian viewer. All input stays on the page's own origin. */
(function (root) {
  'use strict';
  const DC = 0.28209479177387814;
  const MAX_POINTS = 2_000_000;
  const MAX_BYTES = 512*1024*1024;
  const mounts = new WeakMap();
  const SAME=0, ADDED=1, LOST=2, EDITED=3, PRIOR=4;
  const BEFORE=(1<<SAME)|(1<<LOST)|(1<<PRIOR), AFTER=(1<<SAME)|(1<<ADDED)|(1<<EDITED), UNION=15;
  const COLORS=[[.56,.66,.78],[.15,.91,.72],[1,.37,.39],[1,.74,.23]];
  const NAMES=['不变','新增','缺少','属性改变'];
  const clamp=(x,l,h)=>Math.min(h,Math.max(l,x));
  const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
  const move=(v,w,s)=>[v[0]+s*w[0],v[1]+s*w[1],v[2]+s*w[2]];
  const turn=(v,t)=>[v[0]*Math.cos(t)-v[1]*Math.sin(t),v[0]*Math.sin(t)+v[1]*Math.cos(t),v[2]];
  const along=(a,x,b,y)=>[a[0]*x+b[0]*y,a[1]*x+b[1]*y,a[2]*x+b[2]*y];
  const lengthDisplay=n=>n.toLocaleString('en-US');
  const klass=t=>t===PRIOR ? EDITED : t;
  const EXPECTED='x y z scale_0 scale_1 scale_2 rot_0 rot_1 rot_2 rot_3 f_dc_0 f_dc_1 f_dc_2 opacity'.split(' ');

  // Decode XYZ / sigma / normalized WXYZ / RGB / alpha, in the same order as the reference.
  function decode(buf) {
    const header=new TextDecoder('ascii').decode(new Uint8Array(buf,0,Math.min(512*1024,buf.byteLength)));
    const end=/^end_header[ \t]*\r?\n/m.exec(header);
    if (!end || !/^ply\r?\nformat binary_little_endian 1\.0\r?\n/.test(header))
      throw new Error('需使用小端二进制 PLY');
    const offset=end.index+end[0].length;
    let count=0;
    const names=[];
    for (const line of header.slice(0,end.index).trim().split(/\r?\n/).slice(2)) {
      const [key,type,name,extra]=line.trim().split(/\s+/);
      if(key==='comment'||key==='obj_info') continue;
      if(key==='element' && type==='vertex' && !count && /^[0-9]+$/.test(name) && !extra) {
        count=Number(name);
        if(count>MAX_POINTS) throw new Error('每份 PLY 最多支持 '+lengthDisplay(MAX_POINTS)+' 个高斯');
        if(!count) throw new Error('PLY 缺少顶点');
      } else if(count && key==='property' && ['float','float32'].includes(type) && name && !extra) {
        names.push(name);
      } else throw new Error('需使用仅含 float32 顶点属性的 PLY');
    }
    const m=names.length, cols=EXPECTED.map(n=>names.indexOf(n));
    const unique=new Set(names);
    if(!count || unique.size!==m || cols.includes(-1) || offset+4*count*m>buf.byteLength)
      throw new Error('PLY 字段、顶点数或长度异常');
    const rest=names.filter(n=>n.startsWith('f_rest_'));
    const degree=[0,9,24,45].indexOf(rest.length);
    if(degree<0 || !rest.every((_,i)=>unique.has('f_rest_'+i)))
      throw new Error('仅支持从 f_rest_0 连续编号的 0 至 3 阶球谐系数');
    const coefficients=rest.map(name=>names.indexOf(name));
    // Headers can end on an unaligned byte boundary.
    const dv=new DataView(buf,offset);
    const data=new Float32Array(count*14);
    for(let i=0,j=0;i<count;i++,j+=14) {
      for(let k=0;k<14;k++) {
        const v=dv.getFloat32((i*m+cols[k])*4,true);
        if(!Number.isFinite(v)) throw new Error('PLY 含非有限数值');
        data[j+k]=v;
      }
      for(let k=0;k<coefficients.length;k++) {
        if(!Number.isFinite(dv.getFloat32((i*m+coefficients[k])*4,true)))
          throw new Error('PLY 含非有限球谐系数');
      }
      let norm=0;
      for(let k=6;k<10;k++) norm+=data[j+k]*data[j+k];
      if(!norm) throw new Error('PLY 旋转无效');
      const inv=1/Math.sqrt(norm);
      for(let k=6;k<10;k++) data[j+k]*=inv;
      for(let k=3;k<6;k++) {
        data[j+k]=Math.exp(data[j+k]);
        if(!(data[j+k]>0 && Number.isFinite(Math.fround(data[j+k]**2))))
          throw new Error('PLY 尺度超出预览范围');
      }
      for(let k=10;k<13;k++) data[j+k]=.5+DC*data[j+k];
      data[j+13]=1/(1+Math.exp(-data[j+13]));
    }
    return {count,data,degree};
  }

  // Coincident centers do not imply persistent IDs. Equal attributes take priority.
  function equalAttributes(a,i,b,j) {
    const sign=a[i+6]*b[j+6]+a[i+7]*b[j+7]+a[i+8]*b[j+8]+a[i+9]*b[j+9]<0 ? -1 : 1;
    for(let k=3;k<14;k++) {
      if(Math.abs(a[i+k]-b[j+k]*(k>=6&&k<10?sign:1))>1e-5) return false;
    }
    return true;
  }
  function match(before,after) {
    const a=before.data,b=after.data, na=before.count,nb=after.count;
    const used=new Uint8Array(na), pair=new Int32Array(nb).fill(-1), kind=new Uint8Array(nb);
    if(before===after) {
      for(let k=0;k<nb;k++) pair[k]=k;
      return {counts:[na,0,0,0],used:used.fill(1),pair,kind};
    }
    let size=1;
    while(size<2*na) size*=2;
    const heads=new Int32Array(size).fill(-1), next=new Int32Array(na);
    const u=new Uint32Array(a.buffer),v=new Uint32Array(b.buffer);
    // Mix the high bits as well: grid positions often have zero low mantissa bits.
    const bits=x=>x===0x80000000 ? 0 : x;
    const hash=(ar,i)=>{
      const h=Math.imul(bits(ar[i]),0x9e3779b1)^Math.imul(bits(ar[i+1]),0x85ebca77)^Math.imul(bits(ar[i+2]),0xc2b2ae3d);
      return (h^(h>>>16))&(size-1);
    };
    for(let k=na-1;k>=0;k--) {
      const h=hash(u,14*k);
      next[k]=heads[h]; heads[h]=k;
    }
    const counts=[0,0,0,0];
    let checks=0;
    const maxChecks=Math.max(1e6,32*(na+nb));
    for(let pass=0;pass<2;pass++) {
      for(let k=0;k<nb;k++) {
        if(pair[k]!==-1) continue;
        const j=k*14, h=hash(v,j);
        let prev=-1;
        for(let l=heads[h];l!==-1;prev=l,l=next[l]) {
          if(++checks>maxChecks) throw new Error('重复中心过多，无法在预览中完成匹配');
          const i=l*14;
          if(a[i]!==b[j] || a[i+1]!==b[j+1] || a[i+2]!==b[j+2]) continue;
          if(pass===0 && !equalAttributes(a,i,b,j)) continue;
          pair[k]=l;
          used[l]=1;
          if(prev===-1) heads[h]=next[l]; else next[prev]=next[l];
          kind[k]=pass===0 ? SAME : EDITED;
          break;
        }
        if(pass===1 && pair[k]===-1) kind[k]=ADDED;
      }
    }
    for(const n of kind) counts[n]++;
    counts[LOST]=na-counts[SAME]-counts[EDITED];
    return {counts,used,pair,kind};
  }

  // Four RGBA texels: position/tag, RGB/opacity, six unique entries of R diag(s²) Rᵀ,
  // and a pair of file-local zero-based row indices for inspection.
  function pack(dst,o,src,i,tag,a,b) {
    const w=src[i+6],x=src[i+7],y=src[i+8],z=src[i+9];
    const sx=src[i+3],sy=src[i+4],sz=src[i+5];
    const xx=sx*(1-2*(y*y+z*z)),xy=sy*2*(x*y-w*z),xz=sz*2*(x*z+w*y);
    const yx=sx*2*(x*y+w*z),yy=sy*(1-2*(x*x+z*z)),yz=sz*2*(y*z-w*x);
    const zx=sx*2*(x*z-w*y),zy=sy*2*(y*z+w*x),zz=sz*(1-2*(x*x+y*y));
    dst[o]=src[i]; dst[o+1]=src[i+1]; dst[o+2]=src[i+2]; dst[o+3]=tag;
    for(let d=0;d<4;d++) dst[o+4+d]=Math.max(0,src[i+10+d]);
    dst[o+8]=xx*xx+xy*xy+xz*xz;
    dst[o+9]=xx*yx+xy*yy+xz*yz;
    dst[o+10]=xx*zx+xy*zy+xz*zz;
    dst[o+11]=yx*yx+yy*yy+yz*yz;
    dst[o+12]=yx*zx+yy*zy+yz*zz;
    dst[o+13]=zx*zx+zy*zy+zz*zz;
    dst[o+14]=a; dst[o+15]=b;
  }
  const BINS=1<<17;
  function build(before,after) {
    const {counts,used,pair,kind}=match(before,after);
    const n=after.count+counts[LOST]+counts[EDITED];
    const data=new Float32Array(Math.ceil(n/512)*512*16);
    let k=0;
    for(let j=0;j<after.count;j++)
      pack(data,16*k++,after.data,j*14,kind[j],pair[j],j);
    for(let j=0;j<after.count;j++) if(kind[j]===EDITED)
      pack(data,16*k++,before.data,pair[j]*14,PRIOR,pair[j],j);
    for(let i=0;i<before.count;i++) if(!used[i])
      pack(data,16*k++,before.data,i*14,LOST,i,-1);
    return {before,after,n,data,counts,bins:new Uint32Array(BINS),keys:new Int32Array(n),
      depths:new Float32Array(n),ids:new Uint32Array(n),index:new Uint32Array(n)};
  }

  // One counting sort for both sides, back-to-front. Pan and zoom preserve ordering.
  function sort(scene,p,local) {
    const {n,data,depths,keys,bins,ids}=scene, f=p.forward;
    let lo=Infinity,hi=-Infinity;
    for(let i=0,o=0;i<n;i++,o+=16) {
      const x=data[o], y=data[o+1], z=data[o+2];
      if(local && (x-local[0])**2+(y-local[1])**2+(z-local[2])**2>local[3]**2) {
        depths[i]=Infinity; continue;
      }
      const d=depths[i]=Math.fround(f[0]*x+f[1]*y+f[2]*z);
      if(d<lo)lo=d;
      if(d>hi)hi=d;
    }
    const scale=hi===lo ? 0 : (BINS-1)/(hi-lo);
    bins.fill(0);
    for(let i=0;i<n;i++) {
      if(depths[i]===Infinity){keys[i]=-1;continue;}
      const h=(hi-depths[i])*scale|0;
      keys[i]=h; bins[h]++;
    }
    let total=0;
    for(let i=0;i<BINS;i++) { const c=bins[i]; bins[i]=total; total+=c; }
    for(let i=n-1;i>=0;i--) if(keys[i]>=0) ids[bins[keys[i]]++]=i;
    scene.total=total;
  }
  function visible(scene,mask) {
    const {total,data,ids,index}=scene;
    let n=0;
    for(let k=0;k<total;k++) {
      const i=ids[k];
      if(mask&(1<<data[i*16+3])) index[n++]=i;
    }
    return n;
  }

  function cameraParams(camera) {
    const {w,h,fx=camera.f,fy=camera.f,cx=w/2,cy=h/2,near=.001,
      background=[0,0,0],world_to_camera:m}=camera;
    if(![w,h].every(n=>Number.isInteger(n)&&n>0) ||
       ![fx,fy,cx,cy,near].every(Number.isFinite) || Math.min(fx,fy,near)<=0 ||
       !Array.isArray(background) || background.length!==3 ||
       !background.every(v=>Number.isFinite(v)&&v>=0&&v<=1))
      throw new TypeError('相机尺寸、焦距、近裁剪面或背景无效');
    if(!Array.isArray(m) || ![3,4].includes(m.length) ||
       !m.every(row=>Array.isArray(row)&&row.length===4&&row.every(Number.isFinite)) ||
       (m[3] && m[3].some((v,i)=>Math.abs(v-Number(i===3))>(i===3?1.001e-5:1e-8))))
      throw new TypeError('相机需要 3×4 或 4×4 刚体变换矩阵');
    for(let i=0;i<3;i++) for(let j=0;j<=i;j++) {
      if(Math.abs(dot(m[i],m[j])-Number(i===j))>.00011)
        throw new TypeError('相机旋转矩阵需正交');
    }
    return {w,h,fx,fy,cx,cy,near,background:background.slice(),
      world_to_camera:m.slice(0,3).map(row=>row.slice())};
  }

  // Reproject one world-space center. A point inside the frame can still be occluded.
  function reproject(camera,point) {
    if(!camera)return null;
    const c=cameraParams(camera),[x,y,z]=c.world_to_camera.map(row=>dot(row,point)+row[3]);
    if(z<c.near)return null;
    const u=(c.fx*x/z+c.cx)/c.w, v=(c.fy*y/z+c.cy)/c.h;
    return u>=0&&u<1&&v>=0&&v<1?[u,v]:null;
  }

  // Aim at a typical depth in this view, independent of world origin and units.
  function pivotDepth(c,scene) {
    const [r,d,f]=c.world_to_camera;
    const depths=[];
    if(scene) {
      const {n,data}=scene, step=Math.max(1,Math.floor(n/2048));
      for(let i=0;i<n;i+=step) {
        const o=i*16, x=data[o],y=data[o+1],z=data[o+2];
        const depth=f[0]*x+f[1]*y+f[2]*z+f[3];
        if(depth<c.near) continue;
        const u=c.cx+c.fx*(r[0]*x+r[1]*y+r[2]*z+r[3])/depth;
        const v=c.cy+c.fy*(d[0]*x+d[1]*y+d[2]*z+d[3])/depth;
        if(u>=0&&u<c.w&&v>=0&&v<c.h) depths.push(depth);
      }
    }
    if(!depths.length) return f[3]>c.near ? f[3] : Math.max(1,2*c.near);
    depths.sort((a,b)=>a-b);
    return depths[depths.length>>1];
  }
  function initial(camera,box,scene) {
    const c=cameraParams(camera),m=c.world_to_camera;
    const [r,d,f]=m.slice(0,3).map(row=>row.slice(0,3));
    const aimX=box ? box[0]+box[2]/2 : .5, aimY=box ? box[1]+box[3]/2 : .5;
    const u=(aimX*c.w-c.cx)/c.fx, v=(aimY*c.h-c.cy)/c.fy;
    const base=pivotDepth(c,scene);
    // Solve the actual camera matrix. Supplied float32 rows need not be exactly orthogonal.
    const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
    const ir=cross(d,f),id=cross(f,r),ifw=cross(r,d),det=dot(ir,r);
    if(!(det>0)) throw new TypeError('相机旋转矩阵需为右手系');
    const target=move(along(ir,(u*base-m[0][3])/det,id,(v*base-m[1][3])/det),ifw,(base-m[2][3])/det);
    return {camera:c,right:r,down:d,forward:f,target,dist:base,base,u,v,box};
  }
  function project(p,w,h) {
    const {camera:c,right:r,down:d,forward:f,target,dist,u,v,box}=p;
    const fit=Math.min(w/c.w,h/c.h);
    const scale=box ? clamp(.8*Math.min(w/(box[2]*c.w),h/(box[3]*c.h)),fit,fit*24) : fit;
    const fx=scale*c.fx, fy=scale*c.fy, cx=w/2-u*fx,cy=h/2-v*fy;
    return {w,h,fx,fy,cx,cy,near:c.near,background:c.background,blur:.3*fit*fit,scale,fit,
      r:[...r,u*dist-dot(r,target)],d:[...d,v*dist-dot(d,target)],f:[...f,dist-dot(f,target)]};
  }
  function orbit(p,dx,dy) {
    const yaw=-.006*dx, pitch=.006*dy;
    p.right=turn(p.right,yaw);
    const f=turn(p.forward,yaw),d=turn(p.down,yaw);
    const ff=along(f,Math.cos(pitch),d,Math.sin(pitch));
    if(Math.abs(ff[2])<.999 || Math.abs(ff[2])<Math.abs(f[2])) {
      p.forward=ff; p.down=along(d,Math.cos(pitch),f,-Math.sin(pitch));
    } else {p.forward=f;p.down=d;}
  }
  function pan(p,dx,dy,m) {
    p.target=move(p.target,along(p.right,dx/m.fx,p.down,dy/m.fy),-p.dist);
  }
  function zoom(p,m,x,y,factor) {
    const next=clamp(p.dist*factor,Math.max(m.near,p.base*.01),p.base*15);
    const radial=along(p.right,(x-m.w/2)/m.fx,p.down,(y-m.h/2)/m.fy);
    p.target=move(p.target,radial,p.dist-next);
    p.dist=next;
  }

  // Reference projection for hit testing and the software renderer.
  // Output is [pixel x, pixel y, depth, variance x, covariance xy, variance y].
  function ellipse(data,o,m,out) {
    const {r,d,f,fx,fy}=m;
    const x=data[o],y=data[o+1],z=data[o+2];
    const depth=f[0]*x+f[1]*y+f[2]*z+f[3];
    if(depth<m.near) return false;
    const u=(r[0]*x+r[1]*y+r[2]*z+r[3])/depth;
    const v=(d[0]*x+d[1]*y+d[2]*z+d[3])/depth;
    out[0]=m.cx+u*fx; out[1]=m.cy+v*fy; out[2]=depth;
    const u0=r[0]-u*f[0],u1=r[1]-u*f[1],u2=r[2]-u*f[2];
    const v0=d[0]-v*f[0],v1=d[1]-v*f[1],v2=d[2]-v*f[2];
    const a=data[o+8],b=data[o+9],c=data[o+10],e=data[o+11],g=data[o+12],h=data[o+13];
    const kx=fx/depth,ky=fy/depth;
    const l=a*u0+b*u1+c*u2, n=b*u0+e*u1+g*u2, t=c*u0+g*u1+h*u2;
    out[3]=m.blur+kx*kx*(l*u0+n*u1+t*u2);
    out[4]=kx*ky*(l*v0+n*v1+t*v2);
    out[5]=m.blur+ky*ky*((a*v0+b*v1+c*v2)*v0+(b*v0+e*v1+g*v2)*v1+(c*v0+g*v1+h*v2)*v2);
    return true;
  }
  function hit(scene,m,mask,x,y,style) {
    const {total,ids,data}=scene, e=new Float64Array(6);
    let best=-1,score=0,opacity=1;
    for(let i=total-1;i>=0;i--) {
      const id=ids[i],o=id*16;
      if(!(mask&(1<<data[o+3])) || !ellipse(data,o,m,e)) continue;
      const u=x-e[0],v=y-e[1],det=e[3]*e[5]-e[4]*e[4];
      if(style!==2 && !(det>0)) continue;
      const h=style===2 ? (u*u+v*v)/3 : (e[5]*u*u-2*e[4]*u*v+e[3]*v*v)/det;
      if(h>9) continue;
      const a=style===0 ? Math.min(.99,data[o+7]*Math.exp(-.5*h)) : Math.exp(-.5*h);
      if(style===0 && a<1/255) continue;
      const contribution=a*opacity;
      if(contribution>score) {score=contribution;best=id;}
      opacity*=1-a;
      if(opacity<.0001) break;
    }
    return best;
  }

  const vertex=`#version 300 es
  precision highp float;
  precision highp int;
  layout(location=0) in vec2 corner;
  layout(location=1) in uint row;
  uniform highp sampler2D uSplat;
  uniform vec4 uR,uD,uF;
  uniform vec2 uSize,uCenter,uFocal;
  uniform float uNear,uBlur,uPixel;
  uniform int uStyle,uColor;
  uniform vec3 uPalette[4];
  flat out vec4 tint;
  out vec2 coord;
  vec4 readPart(int i,int n) {
    return texelFetch(uSplat,ivec2(4*(i&511)+n,i>>9),0);
  }
  void main() {
    int k=int(row);
    vec4 a=readPart(k,0);
    vec4 p=vec4(a.xyz,1.);
    float z=dot(uF,p);
    gl_Position=vec4(2.,2.,0.,1.);
    if(z<uNear) return;
    vec2 uv=vec2(dot(uR,p),dot(uD,p))/z;
    vec2 center=uCenter+uFocal*uv;
    vec4 rgb=readPart(k,1);
    if(rgb.a<.00392157 && uStyle==0) return;
    int tag=int(a.w);
    if(tag==4) tag=3;
    if(uStyle>0) rgb.a=(uStyle==2 ? .95 : .76);
    if(uColor>=0) {
      if((uColor==0 && tag==0)||(uColor>0 && uColor!=tag+1)){
        float y=dot(rgb.rgb,vec3(.2126,.7152,.0722));
        rgb.rgb=vec3(.065,.087,.119)+y*vec3(.31,.34,.39);
        if(uColor>0) rgb.a*=.105;
      } else {
        rgb.rgb=uPalette[tag];
        rgb.a=max(rgb.a,.585);
      }
    }
    tint=rgb;

    vec2 delta;
    if(uStyle==2) {
      coord=corner;
      delta=corner*1.32*uPixel;
    } else {
      vec4 b=readPart(k,2);
      vec2 c=readPart(k,3).xy;
      mat3 cov=mat3(b.x,b.y,b.z, b.y,b.w,c.x, b.z,c.x,c.y);
      vec3 jx=(uR.xyz-uv.x*uF.xyz)*(uFocal.x/z);
      vec3 jy=(uD.xyz-uv.y*uF.xyz)*(uFocal.y/z);
      float xx=dot(jx,cov*jx)+uBlur;
      float xy=dot(jx,cov*jy);
      float yy=dot(jy,cov*jy)+uBlur;
      vec2 reach=3.*sqrt(max(vec2(xx,yy),vec2(0.)));
      if(any(lessThan(center+reach,vec2(0.)))||any(greaterThan(center-reach,uSize))) return;
      // Cholesky factor times the unit quad gives a projected anisotropic footprint.
      float ax=sqrt(max(xx,.0001));
      float ay=xy/ax;
      float by=sqrt(max(yy-ay*ay,.0001));
      coord=corner*3.;
      delta=vec2(ax*coord.x,ay*coord.x+by*coord.y);
    }
    gl_Position=vec4((center+delta)/uSize*vec2(2.,-2.)+vec2(-1.,1.),0.,1.);
  }`;
  const fragment=`#version 300 es
  precision highp float;
  precision highp int;
  flat in vec4 tint;
  in vec2 coord;
  uniform int uStyle;
  out vec4 outputColor;
  void main(){
    float h=dot(coord,coord);
    float a=tint.a;
    if(uStyle==0){
      if(h>9.) discard;
      a=min(.99,a*exp(-.5*h));
    } else if(uStyle==1){
      float d=sqrt(h);
      float w=clamp(fwidth(d),.045,1.0);
      a*=1.-smoothstep(.12*w,1.15*w,abs(d-2.));
    } else if(h>1.) discard;
    if(a<.00392157) discard;
    outputColor=vec4(a*tint.rgb,a);
  }`;

  function webgl(gl,scene) {
    if(scene.data.length/8192>gl.getParameter(gl.MAX_TEXTURE_SIZE))
      throw new Error('场景超过当前设备的纹理大小限制');
    const program=gl.createProgram();
    function attach(type,source) {
      const shader=gl.createShader(type);
      gl.shaderSource(shader,source); gl.compileShader(shader);
      if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
      gl.attachShader(program,shader); gl.deleteShader(shader);
    }
    attach(gl.VERTEX_SHADER,vertex); attach(gl.FRAGMENT_SHADER,fragment);
    gl.linkProgram(program);
    if(!gl.getProgramParameter(program,gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    const U={};
    for(const s of ['Splat','R','D','F','Size','Center','Focal','Near','Blur','Pixel','Style','Color','Palette[0]'])
      U[s]=gl.getUniformLocation(program,'u'+s);
    const quad=gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER,quad);
    gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1, 1,-1, -1,1, 1,1]),gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);
    const buffer=gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
    gl.bufferData(gl.ARRAY_BUFFER,scene.n*4,gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribIPointer(1,1,gl.UNSIGNED_INT,0,0);
    gl.vertexAttribDivisor(1,1);
    const texture=gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D,texture);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA32F,2048,scene.data.length/8192,0,gl.RGBA,gl.FLOAT,scene.data);
    gl.uniform1i(U.Splat,0);
    gl.uniform3fv(U['Palette[0]'],COLORS.flat());
    gl.disable(gl.DEPTH_TEST); gl.disable(gl.DITHER); gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
    if(gl.getError()!==gl.NO_ERROR) throw new Error('WebGL 资源分配失败');
    return {
      backend:'WebGL 2',soft:false,
      draw(m,mask,style,color,pixel) {
        const n=visible(scene,mask);
        gl.clearColor(...m.background,1);
        gl.viewport(0,0,m.w,m.h); gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniform4fv(U.R,m.r); gl.uniform4fv(U.D,m.d); gl.uniform4fv(U.F,m.f);
        gl.uniform2f(U.Size,m.w,m.h); gl.uniform2f(U.Center,m.cx,m.cy);
        gl.uniform2f(U.Focal,m.fx,m.fy); gl.uniform1f(U.Near,m.near); gl.uniform1f(U.Blur,m.blur);
        gl.uniform1f(U.Pixel,pixel); gl.uniform1i(U.Style,style); gl.uniform1i(U.Color,color);
        if(!n) return;
        gl.bufferSubData(gl.ARRAY_BUFFER,0,scene.index,0,n);
        gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,n);
      },
      destroy(){
        if(!gl.isContextLost()){
          gl.deleteBuffer(quad); gl.deleteBuffer(buffer); gl.deleteTexture(texture); gl.deleteProgram(program);
          gl.getExtension('WEBGL_lose_context')?.loseContext();
        }
      }
    };
  }

  // CPU path blends near-to-far. Bound the cost for very large overlapping footprints.
  function paint(scene,m,mask,style,color,pixel,accum,bytes) {
    const {data,ids,total}=scene, e=new Float64Array(6), W=m.w,H=m.h;
    let budget=40_000_000;
    accum.fill(0);
    for(let i=total-1;i>=0;i--) {
      const o=ids[i]*16,raw=data[o+3];
      if(!(mask&(1<<raw)) || !ellipse(data,o,m,e)) continue;
      const tag=klass(raw);
      let r=data[o+4],g=data[o+5],b=data[o+6],a=style===2 ? .95 : style===1 ? .76 : data[o+7];
      if(a<1/255) continue;
      if(color>=0) {
        if(color===0 ? tag===0 : tag!==color-1) {
          const l=r*.2126+g*.7152+b*.0722;
          r=.065+l*.31;g=.087+l*.34;b=.119+l*.39;
          if(color>0) a*=.105;
        } else {
          const c=COLORS[tag];r=c[0];g=c[1];b=c[2];a=Math.max(.585,a);
        }
      }
      const x=e[0]-.5,y=e[1]-.5;
      const rx=style===2 ? Math.max(1,1.32*pixel) : 3*Math.sqrt(e[3]);
      const ry=style===2 ? rx : 3*Math.sqrt(e[5]);
      if(x+rx<0 || x-rx>=W || y+ry<0 || y-ry>=H) continue;
      const x0=Math.max(0,Math.ceil(x-rx)),x1=Math.min(W-1,Math.floor(x+rx));
      const y0=Math.max(0,Math.ceil(y-ry)),y1=Math.min(H-1,Math.floor(y+ry));
      const det=e[3]*e[5]-e[4]*e[4];
      if(style!==2 && !(det>0)) continue;
      budget-=(x1-x0+1)*(y1-y0+1);
      if(budget<0) return false;
      const inv=1/det;
      const A=e[5]*inv,B=-2*e[4]*inv,C=e[3]*inv;
      const width=clamp(3/Math.min(rx,ry),.06,1);
      for(let yy=y0;yy<=y1;yy++) {
        const dy=yy-y,by=B*dy,cy=C*dy*dy;
        for(let xx=x0,j=(yy*W+x0)*4;xx<=x1;xx++,j+=4) {
          const trans=1-accum[j+3];
          if(trans<.0001) continue;
          const dx=xx-x;
          let alpha=a;
          if(style===2) {
            if(dx*dx+dy*dy>rx*rx) continue;
          } else {
            const h=(A*dx+by)*dx+cy;
            if(h>9) continue;
            if(style===1) {
              if(Math.abs(Math.sqrt(h)-2)>width*.72) continue;
            } else alpha=Math.min(.99,a*Math.exp(-.5*h));
          }
          if(alpha<1/255) continue;
          const t=trans*alpha;
          accum[j]+=t*r;accum[j+1]+=t*g;accum[j+2]+=t*b;accum[j+3]+=t;
        }
      }
    }
    const [red,green,blue]=m.background;
    for(let j=0;j<bytes.length;j+=4) {
      const trans=1-accum[j+3];
      bytes[j]=(accum[j]+red*trans)*255;
      bytes[j+1]=(accum[j+1]+green*trans)*255;
      bytes[j+2]=(accum[j+2]+blue*trans)*255;
      bytes[j+3]=255;
    }
    return true;
  }
  // Keep CPU-only orbit interactive: one depth-ordered center pixel per primitive.
  function preview(scene,m,mask,color,bytes) {
    const {data,ids,total}=scene,{r,d,f,fx,fy,w,h,cx,cy}=m;
    const [red,green,blue]=m.background.map(v=>v*255);
    for(let j=0;j<bytes.length;j+=4) {
      bytes[j]=red; bytes[j+1]=green; bytes[j+2]=blue; bytes[j+3]=255;
    }
    for(let k=0;k<total;k++) {
      const o=16*ids[k],raw=data[o+3];
      if(!(mask&(1<<raw))) continue;
      const x=data[o],y=data[o+1],z=data[o+2],Z=f[0]*x+f[1]*y+f[2]*z+f[3];
      if(Z<m.near) continue;
      const px=Math.floor(cx+fx*(r[0]*x+r[1]*y+r[2]*z+r[3])/Z);
      const py=Math.floor(cy+fy*(d[0]*x+d[1]*y+d[2]*z+d[3])/Z);
      if(px<0||py<0||px>=w||py>=h) continue;
      const i=(py*w+px)*4,tag=klass(raw);
      if(color<0) {
        bytes[i]=data[o+4]*255;bytes[i+1]=data[o+5]*255;bytes[i+2]=data[o+6]*255;
      } else if(color===0 ? tag===0 : tag!==color-1) {
        bytes[i]=47;bytes[i+1]=55;bytes[i+2]=66;
      } else {
        const c=COLORS[tag];bytes[i]=c[0]*255;bytes[i+1]=c[1]*255;bytes[i+2]=c[2]*255;
      }
    }
  }
  function software(canvas,scene) {
    const ctx=canvas.getContext('2d',{alpha:false});
    if(!ctx) throw new Error('当前设备无法创建画布');
    let frame,accum;
    return {
      backend:'软件预览',soft:true,
      draw(m,mask,style,color,pixel){
        if(!frame || frame.width!==m.w || frame.height!==m.h) {
          frame=ctx.createImageData(m.w,m.h);
          accum=new Float32Array(m.w*m.h*4);
        }
        const centers=style===3 || !paint(scene,m,mask,style,color,pixel,accum,frame.data);
        if(centers) preview(scene,m,mask,color,frame.data);
        ctx.putImageData(frame,0,0);
        return centers;
      },
      destroy(){frame=accum=null;}
    };
  }

  function layout(onTrack) {
    const el=document.createElement('div');
    el.className='gs3';
    function add(parent,tag,cls='',text='',attrs={}) {
      const node=document.createElement(tag);
      if(cls) node.className=cls;
      if(text) node.textContent=text;
      for(const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
      parent.append(node);
      return node;
    }
    function icon(parent,d) {
      const ns='http://www.w3.org/2000/svg';
      const svg=document.createElementNS(ns,'svg'), path=document.createElementNS(ns,'path');
      const attrs={viewBox:'0 0 24 24','aria-hidden':'true',width:16,height:16,fill:'none',
        stroke:'currentColor','stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round'};
      for(const [key,value] of Object.entries(attrs)) svg.setAttribute(key,value);
      path.setAttribute('d',d);
      svg.append(path);
      parent.append(svg);
    }
    function button(parent,key,value,text='',title='') {
      const b=add(parent,'button','',text,{type:'button',['data-'+key]:value});
      if(title) {b.title=title;b.setAttribute('aria-label',title);}
      return b;
    }
    const toolbar=add(el,'div','gs3-toolbar');
    function group(name,label,items) {
      const row=add(toolbar,'div','gs3-group','',{role:'group','aria-label':label});
      for(const [value,text] of items) button(row,name,value,text);
    }
    group('mode','对比方式',[['before','编辑前'],['after','编辑后'],['split','滑动'],['blink','闪烁'],['diff','变化分布']]);
    group('style','显示形态',[[0,'高斯'],[1,'椭圆'],[2,'中心']]);
    const actions=add(toolbar,'div','gs3-actions');
    const reset=button(actions,'op','reset','','恢复预设相机（R）');
    icon(reset,'M3 11a9 9 0 1 1 2.5 7M3 4v7h7');
    reset.append('复位');
    icon(button(actions,'op','full','','全屏'),'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5');

    const view=add(el,'div','gs3-view','',{tabindex:0,role:'group',
      'aria-label':'三维高斯场景，拖动旋转，滚轮缩放，按住 Shift 拖动平移，按 R 复位'});
    add(view,'canvas','gs3-main');
    add(view,'canvas','gs3-left').hidden=true;
    const divider=add(view,'div','gs3-divider','',{tabindex:0,role:'slider',
      'aria-label':'编辑前占画面百分比','aria-valuemin':0,'aria-valuemax':100});
    divider.hidden=true;
    icon(add(divider,'span'),'M9 6l-6 6 6 6m6-12 6 6-6 6');
    for(const cls of ['gs3-label gs3-l','gs3-label gs3-r','gs3-pin','gs3-backend'])
      add(view,'div',cls).hidden=true;
    add(view,'div','gs3-wait','读取高斯数据…',{role:'status'});

    const card=add(view,'aside','gs3-card');
    card.hidden=true;
    const heading=add(card,'div','gs3-line');
    add(heading,'strong');
    icon(button(heading,'op','close','','关闭点选信息'),'M6 6l12 12M18 6L6 18');
    add(card,'div','gs3-values');
    const line=add(card,'div','gs3-line');
    button(line,'op','aim','聚焦此处');
    button(line,'op','local','仅看附近');
    if(onTrack)button(card,'op','track','在各机位追踪此点');
    const radius=add(card,'label','gs3-radius','半径');
    radius.hidden=true;
    add(radius,'input','','',{type:'range',min:0,max:100,value:50,'aria-label':'局部半径'});
    add(radius,'output');

    add(el,'div','gs3-warning','',{role:'status'}).hidden=true;
    const meta=add(el,'div','gs3-meta');
    add(meta,'span','','拖动旋转 · Shift 或右键拖动平移 · 滚轮缩放 · 单击选点 · 双击聚焦');
    add(meta,'span','gs3-num');
    const stats=add(el,'div','gs3-stats','',{role:'group','aria-label':'按变化类别筛选'});
    button(stats,'tag',-1,'全部');
    for(const tag of [ADDED,LOST,EDITED,SAME]) {
      const b=button(stats,'tag',tag);
      add(b,'i');
      b.append(NAMES[tag]);
      add(b,'b','','…');
    }
    const ctx=add(stats,'label','gs3-ctx');
    ctx.hidden=true;
    add(ctx,'input','','',{type:'checkbox'});
    ctx.append('保留背景');
    add(el,'div','gs3-note','点选类别查看分布。按相同的中心坐标一对一匹配，移动可能计为缺少和新增。属性比较涵盖直流颜色、透明度、尺度和旋转。');
    return el;
  }

  // Uncalibrated snapshots: provide an initial orbit around the central 98% of points.
  function overview(scene) {
    const center=[0,0,0];
    let span=0.01;
    if(scene){
      for(let axis=0;axis<3;axis++){
        const a=[];
        for(let j=0;j<scene.n;j+=Math.max(1,Math.floor(scene.n/4096)))a.push(scene.data[j*16+axis]);
        a.sort((x,y)=>x-y);
        const lo=a[Math.floor(a.length*.01)],hi=a[Math.floor(a.length*.99)];
        center[axis]=(lo+hi)/2;
        span=Math.max(span,hi-lo);
      }
    }
    return {w:960,h:600,f:600,near:span*.0001,
      world_to_camera:[[1,0,0,-center[0]],[0,0,-1,center[2]],[0,1,0,span*1.8-center[1]]]};
  }

  function mount(host,{before,after,camera,label='',leftTitle='',rightTitle='',onTrack}) {
    let automatic=!camera;
    if(automatic)camera=overview(null);
    mounts.get(host)?.destroy();
    const el=layout(onTrack);
    host.replaceChildren(el);
    const $=s=>el.querySelector(s);
    const view=$('.gs3-view'),left=$('.gs3-left'),divider=$('.gs3-divider'),status=$('.gs3-wait');
    const ltag=$('.gs3-l'),rtag=$('.gs3-r'),card=$('.gs3-card'),pin=$('.gs3-pin'),backend=$('.gs3-backend');
    const ctxOpt=$('.gs3-ctx input'),radius=$('.gs3-radius input');
    let canvas=$('.gs3-main');
    const controller=new AbortController(),{signal}=controller;
    function listen(target,type,fn,options={}) {
      target.addEventListener(type,fn,{...options,signal});
    }
    let scene,renderer,pose,frame=0,blinkTimer=0,idle=0,revision=0;
    let mode='split',style=0,solo=-1,selected=-1,split=.5,blinkingLeft=false;
    let focusBox=null,sorted=false,local=false,moving=false,fullscreen=false;
    let cached='',base='',haveLeft=false,leftCenters=false,baseCenters=false;
    const layer=left.getContext('2d',{alpha:false});
    const selectedPosition=()=>Array.from(scene.data.subarray(16*selected,16*selected+3));
    const localRadius=()=>pose.base*.008*Math.pow(85,Number(radius.value)/100);
    const both=()=>mode==='split'||mode==='blink';
    const diffMask=()=>solo<0||ctxOpt.checked ? UNION : 1<<solo;
    const afterLabel=rightTitle||(label?'编辑后 · '+label:'编辑后');
    const press=(sel,attr,val)=>el.querySelectorAll(sel).forEach(b=>b.setAttribute('aria-pressed',String(b.dataset[attr]===String(val))));
    function request(sortAgain=false) {
      if(sortAgain) sorted=false;
      if(!signal.aborted && renderer && !frame) frame=requestAnimationFrame(render);
    }
    function change(rotate=false,drag=false) {
      revision++;
      if(drag) {
        moving=true;clearTimeout(idle);
        idle=setTimeout(()=>{moving=false;request();},140);
      }
      request(rotate);
    }
    function updateLabels() {
      const showLeft=mode==='before'||(mode==='blink'&&blinkingLeft);
      left.hidden=!haveLeft || !(mode==='split'||showLeft);
      left.style.clipPath=mode==='split'?'inset(0 '+100*(1-split)+'% 0 0)':'none';
      divider.hidden=mode!=='split'||!renderer;
      divider.style.left=split*100+'%';
      divider.setAttribute('aria-valuenow',Math.round(split*100));
      ltag.hidden=!renderer||(mode==='split' ? split<.12 : !showLeft&&mode!=='diff');
      rtag.hidden=!renderer||(mode==='split' ? split>.85 : showLeft||mode==='diff');
      ltag.textContent=mode==='diff'?(solo<0?'变化分布':NAMES[solo]):(leftTitle||'编辑前');
      rtag.textContent=afterLabel;
    }
    function controls() {
      press('[data-mode]','mode',mode);press('[data-style]','style',style);
      press('[data-tag]','tag',solo);
      $('.gs3-ctx').hidden=mode!=='diff'||solo<0;
      $('[data-op="local"]').setAttribute('aria-pressed',String(local));
      $('.gs3-radius').hidden=!local;
      if(local) $('.gs3-radius output').textContent=localRadius().toFixed(3);
      updateLabels();
    }
    function setMode(next,category=-1) {
      clearInterval(blinkTimer);blinkingLeft=false;
      mode=next;solo=category;
      if(mode==='blink') {
        blinkingLeft=true;
        blinkTimer=setInterval(()=>{blinkingLeft=!blinkingLeft;updateLabels();},820);
      }
      controls();request();
    }
    function reset(box=null,nextCamera=camera) {
      pose=initial(nextCamera,box,scene);
      camera=pose.camera;focusBox=box;
      clearTimeout(idle);moving=false;lastTap=null;
      selected=-1;local=false;card.hidden=pin.hidden=true;
      controls();change(true);
    }
    function updatePin() {
      if(selected<0) {pin.hidden=true;return;}
      const e=new Float64Array(6);
      pin.hidden=!ellipse(scene.data,16*selected,project(pose,view.clientWidth,view.clientHeight),e)||
        e[0]<0||e[1]<0||e[0]>view.clientWidth||e[1]>view.clientHeight;
      pin.style.left=e[0]+'px';pin.style.top=e[1]+'px';
    }
    function render() {
      frame=0;
      if(!renderer||signal.aborted||!view.clientWidth||!view.clientHeight) return;
      const w=view.clientWidth,h=view.clientHeight,soft=renderer.soft;
      const ratio=Math.min(root.devicePixelRatio||1,1.5,
        Math.sqrt((soft?(moving?230000:520000):(moving?650000:1600000))/(w*h)),4096/Math.max(w,h));
      const W=Math.max(1,Math.round(w*ratio)),H=Math.max(1,Math.round(h*ratio));
      const m=project(pose,W,H);
      const drawStyle=moving&&soft?3:style;
      const key=[revision,W,H,drawStyle].join('/');
      if(key!==cached) {
        cached=key;haveLeft=false;base='';
        if(canvas.width!==W || canvas.height!==H) {
          canvas.width=left.width=W;canvas.height=left.height=H;
        }
      }
      if(!sorted) {
        sort(scene,pose,local ? [...selectedPosition(),localRadius()] : null);
        sorted=true;
      }
      if(both() && !haveLeft) {
        if(base!=='before') baseCenters=renderer.draw(m,BEFORE,drawStyle,-1,ratio);
        layer.drawImage(canvas,0,0);
        haveLeft=true;base='before';leftCenters=baseCenters;
      }
      const want=mode==='diff'?'diff/'+solo+'/'+ctxOpt.checked:mode==='before'?'before':'after';
      if(base!==want && !(want==='before'&&haveLeft)) {
        if(!(base==='before' && want==='after' && scene.before===scene.after))
          baseCenters=renderer.draw(m,mode==='diff'?diffMask():mode==='before'?BEFORE:AFTER,drawStyle,mode==='diff'?solo+1:-1,ratio);
        base=want;
      }
      updateLabels();updatePin();
      const centers=both() ? (leftCenters||baseCenters) : (mode==='before'&&haveLeft ? leftCenters : baseCenters);
      const detail=centers ? (moving?' · 中心预览':' · 重叠过多时仅显示中心') : '';
      backend.textContent=(local?'局部 · ':'')+(focusBox?'选框 · ':'')+renderer.backend+detail;
      backend.hidden=false;
      status.hidden=true;
    }
    function choose(id) {
      const wasLocal=local;
      selected=id;
      if(id<0) {
        card.hidden=pin.hidden=true;local=false;
      } else {
        const data=scene.data,o=id*16,a=data[o+14],b=data[o+15],tag=klass(data[o+3]);
        const at=(arr,i,n,digits)=>Array.from(arr.subarray(i,i+n),v=>v.toFixed(digits)).join('  ');
        const describe=(title,src,i)=>{
          const j=i*14;
          return '\n\n'+title+' #'+(i+1)+'　α '+src[j+13].toFixed(3)+
            '\nRGB　'+at(src,j+10,3,3)+'\nσ　　'+at(src,j+3,3,4);
        };
        card.querySelector('strong').textContent=NAMES[tag]+' · 高斯属性';
        $('.gs3-values').textContent='XYZ　'+at(data,o,3,4)+
          (a>=0&&tag!==SAME?describe('编辑前',scene.before.data,a):'')+
          (b>=0?describe('编辑后',scene.after.data,b):'');
        card.hidden=false;
        updatePin();
      }
      if(wasLocal) change(true);
      controls();
    }
    function aim() {
      if(selected<0) return;
      pose.target=selectedPosition();
      pose.dist=clamp(Math.min(.4*pose.base,.53*pose.dist),Math.max(camera.near,pose.base*.01),pose.base);
      change();
    }
    function pick(x,y,twice) {
      if(!scene||!renderer) return;
      if(!sorted) {
        sort(scene,pose,local ? [...selectedPosition(),localRadius()] : null);
        sorted=true;
      }
      const m=project(pose,view.clientWidth,view.clientHeight);
      const mask=mode==='diff'?diffMask():(mode==='before'||(mode==='blink'&&blinkingLeft)||(mode==='split'&&x<split*m.w))?BEFORE:AFTER;
      const centers=mask===BEFORE&&haveLeft ? leftCenters : baseCenters;
      const id=hit(scene,m,mask,x,y,centers?2:style);
      if(id>=0||!local) choose(id);
      if(id>=0&&twice) aim();
    }
    function syncFullscreen() {
      const on=document.fullscreenElement===el||fullscreen;
      el.classList.toggle('gs3-max',on);
      const b=$('[data-op="full"]');
      b.title=on?'退出全屏':'全屏';b.setAttribute('aria-label',b.title);
      request();
    }
    function full() {
      if(fullscreen){fullscreen=false;syncFullscreen();}
      else if(document.fullscreenElement===el) document.exitFullscreen().catch(()=>{});
      else if(el.requestFullscreen) el.requestFullscreen().catch(()=>{if(!signal.aborted){fullscreen=true;syncFullscreen();}});
      else {fullscreen=true;syncFullscreen();}
    }


    listen(document,'fullscreenchange',syncFullscreen);
    listen(document,'keydown',e=>{
      if(e.key==='Escape'&&fullscreen){fullscreen=false;syncFullscreen();}
    });
    listen(el,'click',e=>{
      const b=e.target.closest('button');
      if(!b || !renderer) return;
      const d=b.dataset;
      if(d.mode) setMode(d.mode);
      if(d.tag!==undefined) setMode('diff',Number(d.tag));
      if(d.style!==undefined) {style=Number(d.style);controls();request();}
      switch(d.op) {
        case 'reset':reset();break;
        case 'full':full();break;
        case 'close':choose(-1);break;
        case 'aim':aim();break;
        case 'track':if(selected>=0)onTrack?.(selectedPosition());break;
        case 'local':local=!local;controls();change(true);break;
      }
    });
    listen(ctxOpt,'input',()=>request());
    listen(radius,'input',()=>{controls();change(true,true);});
    listen(view,'keydown',e=>{
      if(!renderer||e.target.closest('.gs3-card')) return;
      if(e.target===divider && ['ArrowLeft','ArrowRight','Home','End'].includes(e.key)) {
        split=e.key==='Home'?0:e.key==='End'?1:clamp(split+(e.key==='ArrowLeft'?-.02:.02),0,1);
        updateLabels();e.preventDefault();return;
      }
      if(e.key==='r'||e.key==='R') reset();
      else if(e.key==='Escape') choose(-1);
      else if(e.code==='Space') {e.preventDefault();if(!e.repeat) setMode(mode==='before'?'after':'before');}
    });
    const pointers=new Map();
    let gesture,lastTap;
    const pos=e=>{
      const r=view.getBoundingClientRect();
      return [e.clientX-r.left,e.clientY-r.top];
    };
    const metric=()=>{
      const [a,b]=pointers.values();
      return b?[(a[0]+b[0])*.5,(a[1]+b[1])*.5,Math.hypot(a[0]-b[0],a[1]-b[1])]:a;
    };
    function divide(x){split=clamp(x/view.clientWidth,0,1);updateLabels();}
    listen(view,'contextmenu',e=>e.preventDefault());
    listen(view,'pointerdown',e=>{
      if(!renderer||e.target.closest('.gs3-card')||pointers.size>=2) return;
      const p=pos(e);
      pointers.set(e.pointerId,p);
      if(pointers.size===1) {
        gesture={type:divider.contains(e.target)?'divider':e.shiftKey||e.button!==0?'pan':'orbit',start:p,moved:false};
        if(gesture.type==='divider') divide(p[0]);else view.focus({preventScroll:true});
      } else gesture={type:'pan',moved:true};
      view.setPointerCapture(e.pointerId);
    });
    listen(view,'pointermove',e=>{
      if(!pointers.has(e.pointerId)) return;
      const last=metric(),p=pos(e);
      if(!gesture.moved && Math.hypot(p[0]-gesture.start[0],p[1]-gesture.start[1])<3) return;
      gesture.moved=true;
      pointers.set(e.pointerId,p);
      if(gesture.type==='divider') {divide(p[0]);return;}
      const cur=metric(),dx=cur[0]-last[0],dy=cur[1]-last[1];
      if(gesture.type==='orbit') {orbit(pose,dx,dy);change(true,true);}
      else {
        const m=project(pose,view.clientWidth,view.clientHeight);
        pan(pose,dx,dy,m);
        if(cur[2]>0 && last[2]>0) zoom(pose,m,cur[0],cur[1],last[2]/cur[2]);
        change(false,true);
      }
    });
    function release(e) {
      if(!pointers.delete(e.pointerId)) return;
      if(e.type==='pointerup' && gesture.type==='orbit'&&!gesture.moved) {
        const [x,y]=pos(e),now=performance.now();
        const twice=lastTap&&now-lastTap[2]<380&&Math.hypot(lastTap[0]-x,lastTap[1]-y)<9;
        pick(x,y,twice);
        lastTap=twice?null:[x,y,now];
      }
      if(!pointers.size){gesture=null;moving=false;request();}
    }
    for(const name of ['pointerup','pointercancel','lostpointercapture']) listen(view,name,release);
    listen(view,'wheel',e=>{
      if(!renderer||e.target.closest('.gs3-card')) return;
      e.preventDefault();
      const p=pos(e),m=project(pose,view.clientWidth,view.clientHeight);
      zoom(pose,m,p[0],p[1],Math.exp(clamp(e.deltaY*(e.deltaMode ? .035 : .00125),-.45,.45)));
      change(false,true);
    },{passive:false});

    function fallback() {
      const old=renderer;
      const fresh=document.createElement('canvas');
      fresh.className='gs3-main';canvas.replaceWith(fresh);canvas=fresh;
      renderer=software(canvas,scene);cached='';haveLeft=false;
      old?.destroy();
    }
    function startRenderer() {
      let gl;
      try {
        gl=canvas.getContext('webgl2',{alpha:false,antialias:false,depth:false,stencil:false,
          failIfMajorPerformanceCaveat:true,preserveDrawingBuffer:true});
        if(!gl) {renderer=software(canvas,scene);return;}
        listen(canvas,'webglcontextlost',e=>{
          if(e.target===canvas&&!signal.aborted) {fallback();request();}
        });
        renderer=webgl(gl,scene);
      } catch {
        gl?.getExtension('WEBGL_lose_context')?.loseContext();
        fallback();
      }
    }
    const observer=typeof ResizeObserver==='function' ? new ResizeObserver(()=>request()) : null;
    if(observer) observer.observe(view);
    else listen(root,'resize',()=>request());
    function address(url) {
      if(typeof url!=='string'||!url.trim()) throw new TypeError('缺少 PLY 地址');
      const page=new URL(root.location.href);
      const file=new URL(url,page);
      if(!['http:','https:'].includes(file.protocol) || page.origin!==file.origin ||
         file.username || file.password) throw new TypeError('仅允许同源 HTTP 或 HTTPS 地址');
      file.hash='';
      return file.href;
    }
    async function load(url) {
      const response=await fetch(url,{signal,mode:'same-origin',redirect:'error'});
      if(!response.ok) throw new Error('无法读取 PLY（HTTP '+response.status+'）');
      if(Number(response.headers.get('content-length'))>MAX_BYTES) {
        await response.body?.cancel();
        throw new Error('每份 PLY 最多支持 512 MiB');
      }
      const buf=await response.arrayBuffer();
      if(signal.aborted) return null;
      if(buf.byteLength>MAX_BYTES) throw new Error('每份 PLY 最多支持 512 MiB');
      return decode(buf);
    }
    async function start() {
      try {
        if(!layer) throw new Error('当前设备无法创建画布');
        reset();
        // Decode one file at a time so we never hold both raw SH payloads.
        const first=address(before),second=address(after);
        const a=await load(first);
        if(signal.aborted) return false;
        const b=first===second ? a : await load(second);
        if(signal.aborted) return false;
        status.textContent='匹配高斯中心…';
        await new Promise(resolve=>setTimeout(resolve,0));
        if(signal.aborted) return false;
        scene=build(a,b);
        if(automatic)camera=overview(scene);
        reset(focusBox);
        const warning=$('.gs3-warning');
        if(a.degree||b.degree) {
          warning.hidden=false;
          warning.textContent='球谐阶数为 '+a.degree+' 阶和 '+b.degree+' 阶。颜色预览与属性比较仅使用直流项（DC），忽略随视角变化的颜色。';
        }
        for(let j=0;j<4;j++) {
          const button=$('[data-tag="'+j+'"]');
          button.style.setProperty('--tag','rgb('+COLORS[j].map(n=>Math.round(n*255)).join(',')+')');
          button.querySelector('b').textContent=lengthDisplay(scene.counts[j]);
          button.disabled=scene.counts[j]===0;
        }
        $('.gs3-num').textContent='编辑前 '+lengthDisplay(scene.before.count)+'　编辑后 '+lengthDisplay(scene.after.count);
        startRenderer();
        controls();render();
        return true;
      } catch(e) {
        if(!signal.aborted) {
          renderer?.destroy();renderer=null;scene=null;
          status.hidden=false;
          status.textContent='三维视图加载失败 · '+e.message;
        }
        return false;
      }
    }
    const api={
      ready:start(),
      setCamera(c) {if(!signal.aborted){automatic=!c;reset(null,c||overview(scene));}},
      focus(box) {
        if(signal.aborted) return;
        if(box==null){reset();return;}
        if(!Array.isArray(box)||box.length!==4||!box.every(v=>Number.isFinite(v)&&v>=0&&v<=1)||
           box[2]<=0||box[3]<=0||box[0]+box[2]>1+1e-6||box[1]+box[3]>1+1e-6)
          throw new TypeError('需要归一化 [x, y, w, h] 选框');
        reset(box.slice());
      },
      destroy() {
        if(signal.aborted) return;
        mounts.delete(host);
        controller.abort();clearInterval(blinkTimer);clearTimeout(idle);cancelAnimationFrame(frame);
        observer?.disconnect();renderer?.destroy();renderer=null;scene=null;
        canvas.width=left.width=1;
        el.remove();
      }
    };
    mounts.set(host,api);
    return api;
  }
  if(typeof module!=='undefined'&&module.exports)
    module.exports={decode,match,build,sort,visible,initial,project,reproject,orbit,pan,zoom,ellipse,hit,paint,preview,BEFORE,AFTER,UNION};
  if(root) root.SplatCore={mount,reproject};
})(typeof window==='undefined'?null:window);
