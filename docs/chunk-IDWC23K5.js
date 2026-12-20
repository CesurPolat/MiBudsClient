import"./chunk-LSIHGRHO.js";var P=[{open:0,lift:0},{open:103,lift:0},{open:108,lift:1}],S=`#version 300 es
layout(location=0) in vec3 vertex;
layout(location=1) in vec3 normal;
uniform vec3 pivot,position,axis,target,right,up,eye;
uniform float angle,aspect,zoom;
out vec3 N;
out float elevation;
void main() {
  float c=cos(angle),s=sin(angle);
  mat3 r=c*mat3(1.)+(1.-c)*outerProduct(axis,axis)+s*mat3(0.,axis.z,-axis.y,-axis.z,0.,axis.x,axis.y,-axis.x,0.);
  N=r*normal;
  vec3 world=r*(vertex*1000.-pivot)+pivot+position;
  elevation=world.y;
  vec3 p=world-target;
  gl_Position=vec4(dot(p,right)/zoom/aspect,dot(p,up)/zoom,-dot(p,eye)/180.,1.);
}`,F=`#version 300 es
precision highp float;
in vec3 N;
in float elevation;
uniform vec3 eye,albedo;
uniform float rough,metal;
out vec4 color;
float panel(vec3 ray, vec3 dir,vec3 across,vec2 size) {
  dir=normalize(dir); across=normalize(across-dot(across,dir)*dir);
  float facing=dot(ray,dir);
  if(facing<0.001)return 0.;
  vec2 edge=abs(vec2(dot(ray,across),dot(ray,cross(dir,across)))/facing)-size;
  return 1.-smoothstep(-rough,rough,max(edge.x,edge.y));
}
void main() {
  vec3 n=normalize(N)*(gl_FrontFacing?1.:-1.);
  vec3 ray=reflect(-eye,n);
  float key=panel(ray,vec3(-.8,1.1,.8),vec3(0,1,0),vec2(.72,.32));
  float rim=panel(ray,vec3(.9,.45,-.5),vec3(0,1,0),vec2(.95,.25));
  float top=panel(ray,vec3(.35,1.,.45),vec3(1,0,0),vec2(.95,.15));
  float fres=.046+.48*pow(1.-max(dot(n,eye),0.),3.);
  vec3 lights=key*vec3(2.1,2.65,3.15)+rim*vec3(.24,1.3,3.8)+top*vec3(.68,.90,1.22);
  vec3 diffuse=albedo*(vec3(.065,.08,.12)+vec3(.53,.64,.78)*max(dot(n,normalize(vec3(-.7,1,.65))),0.));
  vec3 linear=diffuse+mix(vec3(fres),albedo,metal)*(lights+vec3(.045,.075,.14));
  float rimFacing=smoothstep(-.45,.75,dot(n,normalize(vec3(.86,.45,-.33))));
  linear+=mix(vec3(.013,.025,.049),vec3(.085,.23,.47),rimFacing)*pow(1.-max(dot(n,eye),0.),3.);
  linear*=mix(.39,1.,smoothstep(.15,9.,elevation));
  color=vec4(pow(linear,vec3(1./2.2)),1.);
}`;async function L(c,y){let e=c.getContext("webgl2",{alpha:!0,antialias:!0});if(!e)throw new Error("WebGL2 unavailable");let x=await fetch(new URL("media/redmi-buds-6-play.glb",document.baseURI),{signal:y});if(!x.ok)throw new Error("Model unavailable");let p=await x.arrayBuffer();y.throwIfAborted();let w=new DataView(p).getUint32(12,!0),n=JSON.parse(new TextDecoder().decode(new Uint8Array(p,20,w))),l=e.createProgram();for(let[r,a]of[[e.VERTEX_SHADER,S],[e.FRAGMENT_SHADER,F]]){let t=e.createShader(r);if(e.shaderSource(t,a),e.compileShader(t),!e.getShaderParameter(t,e.COMPILE_STATUS))throw new Error(e.getShaderInfoLog(t)??"Shader");e.attachShader(l,t),e.deleteShader(t)}if(e.linkProgram(l),!e.getProgramParameter(l,e.LINK_STATUS))throw new Error("Shader linking failed");e.useProgram(l);let o=Object.fromEntries("pivot position axis target right up eye angle aspect zoom albedo rough metal".split(" ").map(r=>[r,e.getUniformLocation(l,r)])),v=n.bufferViews.map(r=>{let a=e.createBuffer();return e.bindBuffer(r.target,a),e.bufferData(r.target,new Uint8Array(p,28+w+(r.byteOffset??0),r.byteLength),e.STATIC_DRAW),a}),A=n.scenes[0].nodes.flatMap(r=>{let a=n.nodes[r];return a.children.map(t=>{let i=n.meshes[n.nodes[t].mesh].primitives[0],f=e.createVertexArray();e.bindVertexArray(f),[i.attributes.POSITION,i.attributes.NORMAL].forEach((d,u)=>{e.bindBuffer(e.ARRAY_BUFFER,v[n.accessors[d].bufferView]),e.vertexAttribPointer(u,3,e.FLOAT,!1,0,0),e.enableVertexAttribArray(u)});let m=n.accessors[i.indices];return e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,v[m.bufferView]),{group:a.extras.group,vao:f,indices:m,material:n.materials[i.material].pbrMetallicRoughness}})}),E=n.nodes.find(r=>r.extras?.group==="right").rotation,M=Math.acos(E[3]),T=E.slice(0,3).map(r=>r/Math.sin(M));return e.enable(e.DEPTH_TEST),e.clearColor(0,0,0,0),{draw(r){let a=Math.min(devicePixelRatio,2),t=Math.max(1,Math.round(c.clientWidth*a)),i=Math.max(1,Math.round(c.clientHeight*a));(t!==c.width||i!==c.height)&&(c.width=t,c.height=i),e.viewport(0,0,t,i),e.clear(e.COLOR_BUFFER_BIT|e.DEPTH_BUFFER_BIT);let f=Math.sin(-.4),m=Math.cos(-.4),d=Math.sin(.36),u=Math.cos(.36);e.uniform3fv(o.eye,[f*u,d,m*u]),e.uniform3fv(o.right,[m,0,-f]),e.uniform3fv(o.up,[-f*d,u,-m*d]),e.uniform3fv(o.target,[0,34,-2]),e.uniform1f(o.aspect,t/i),e.uniform1f(o.zoom,50*Math.max(1,i/t));for(let s of A){let h=[0,0,0],g=0,R=s.group==="right";s.group==="lid"&&(h=[0,18.2,-25.4],g=-r.open*Math.PI/180),R&&(h=[10+23*r.lift,15+47*r.lift,8.7+3*r.lift],g=2*M*r.lift);let b=s.group==="left";b&&(h=[-21*r.lift,40*r.lift,7*r.lift],g=-1.18*r.lift),e.uniform3fv(o.pivot,b?[-10,15,8.7]:[0,0,0]),e.uniform3fv(o.position,h),e.uniform3fv(o.axis,R?T:b?[0,.8,.6]:[1,0,0]),e.uniform1f(o.angle,g),e.uniform3fv(o.albedo,s.material.baseColorFactor.slice(0,3)),e.uniform1f(o.rough,s.material.roughnessFactor),e.uniform1f(o.metal,s.material.metallicFactor),e.bindVertexArray(s.vao),e.drawElements(e.TRIANGLES,s.indices.count,s.indices.componentType,0)}},destroy(){A.forEach(r=>e.deleteVertexArray(r.vao)),v.forEach(r=>e.deleteBuffer(r)),e.deleteProgram(l)}}}export{L as createRenderer,P as presets};
