# Scenes: the toolkit and worked examples

eg_scene(start_sec, end_sec, html, css, js, covers, zone, three, images, title, why). The page is the video frame in pixels (M.W x M.H, usually 1080x1920); footage shows through where nothing is drawn. js runs once after fonts and pictures are loaded and builds one GSAP timeline `tl`; seconds count from the start of the scene (M.D = length). Any frame must be drawable on its own: no requestAnimationFrame, timers, Date, fetch, video, network. Put .abs on absolutely placed elements.

Toolkit M
- M.W M.H M.D, M.s (1 at 1080 wide: multiply your pixel offsets), M.stage, M.C {accent, onAccent, surface, light, dark, ground, palette}, CSS variables --accent --on-accent --surface --light --dark --ground --font --display, and --u (1 px at 1080 wide).
- M.ground({...}) returns {base, ink, accentText}; M.scrim("bottom"|"top"|"left"|"right", 0.6). See craft_guide("backgrounds").
- M.reveal(el, how, at, {each, dur, from}): mask, tilt, blur, ink, chars, wipe, track, whip, drop. Returns when it has landed. M.leave(el, how): blur, wipe, whip, up, shrink, cut; it ends with the last frame by itself. A full scene leaves as a whole without it; M.exit("cut") for a hard end.
- M.travel(el, {x:[from,to], y, scale, rotate}, at, dur, ease, {fade}): movement with real motion blur. M.count(el, from, to, at, dur, format). M.draw(path, at, dur, ease): a stroke draws itself. M.fit(el, maxWidth, maxPx): largest size that fits.
- M.fx(kind, {at, dur, strength, target, x, y, color}): shake, punch, shine, glow, burst, ring, rgb, glitch, focus, wave, flash, grain... on the moment something lands. See craft_guide("effects").
- M.ease.arrive settle soft move swing leave. M.rand(a, b): repeatable random. M.mix(a, b, t), M.alpha(c, a), M.contrast(a, b). M.three(...): craft_guide("3d").
- gsap and tl are there for everything else (tl.fromTo is safest). DrawSVGPlugin and MorphSVGPlugin load when your js names them (morph one icon into another).

Method
1. Write the sentence. What is the mechanism behind it? Draw that: a curve, a cut-through, a scale, a path, a pile that grows.
2. One hero, one movement that carries the meaning, text that names it. Sizes from the frame, not from habit.
3. Order: ground, hero arrives, text lands, the meaningful action on the spoken word, hold, exit.
4. Overlay: use zone honestly; scrim instead of a box; leave() everything. Full: entrance, exit and a slow camera are added for you, so leave 0.8 s at the end where nothing new happens.
SVG: give paths fill="none" yourself, currentColor for ink. Text inside svg works with reveal "blur".

The examples show how things are built. Don't reuse their pictures; the next video has another mechanism.

## Process over time (full, dark). The dot runs along the curve, then goes back to the point that matters.
html:
```html
<div class="abs t">25 seconds decide the taste</div>
<svg class="abs" viewBox="0 0 900 760" fill="none">
<path id="ax" d="M0 0V700H900" stroke="currentColor" stroke-opacity=".5" stroke-width="4"/>
<rect id="band" x="360" y="0" width="190" height="700"/>
<path id="cv" d="M0 690C160 660 250 250 455 210S760 90 900 30" stroke-width="12" stroke-linecap="round"/>
<circle id="dot" r="20"/>
<g class="z" fill="currentColor"><text id="a" x="120" y="752" text-anchor="middle">sour</text><text id="b" x="455" y="752" text-anchor="middle">sweet</text><text id="c" x="760" y="752" text-anchor="middle">bitter</text></g>
</svg>
```
css:
```css
.t{left:90px;top:250px;font:800 calc(104*var(--u))/1.02 var(--display);letter-spacing:-.03em;width:860px}
svg{left:90px;top:640px;width:900px;height:760px;overflow:visible}
.lab{font:700 calc(40*var(--u))/1.1 var(--font)} .z{font:700 40px var(--font)}
```
js:
```js
const g=M.ground({tone:'dark',kind:'blueprint'});
M.reveal('.t','mask',.25);
const cv=M.stage.querySelector('#cv'),dot=M.stage.querySelector('#dot'); cv.setAttribute('stroke',g.accentText); dot.setAttribute('fill','#fff'); M.stage.querySelector('#band').setAttribute('fill',M.alpha(g.accentText,.24));
M.draw('#ax',.55,.6); M.draw(cv,1.0,1.7,'none');
const L=cv.getTotalLength(),o={p:0}; const at=()=>{const q=cv.getPointAtLength(L*o.p);dot.setAttribute('cx',q.x);dot.setAttribute('cy',q.y)}; at();
tl.fromTo(dot,{opacity:0},{opacity:1,duration:.1},1.0); tl.fromTo(o,{p:0},{p:1,duration:1.7,ease:'none',immediateRender:false,onUpdate:at},1.0);
['#a','#b','#c'].forEach((n,i)=>M.reveal(n,'blur',1.15+i*.62));
tl.fromTo('#band',{scaleY:0,transformOrigin:'50% 100%'},{scaleY:1,duration:.5,ease:M.ease.arrive},2.75);
tl.to(o,{p:.53,duration:.6,ease:M.ease.move,onUpdate:at},2.75);
```

## Comparison (full, no ground: two planes). The grain itself shows the difference; amounts fall as they are named.
html:
```html<div class="abs h"><div class="r" id="top"><div class="w">Coarse</div><div class="d">water runs through, sour cup</div><svg id="s1" viewBox="0 0 620 760"></svg></div>
<div class="r" id="bot"><div class="w">Fine</div><div class="d">water holds, sweet cup</div><svg id="s2" viewBox="0 0 620 760"></svg></div></div>
```
css:
```css
.h{inset:0;display:flex;flex-direction:column} .r{position:absolute;left:0;right:0;height:50%;overflow:hidden}
#top{top:0;background:#efe6d8;color:#1d1512} #bot{bottom:0;color:#fff}
.w{position:absolute;left:84px;top:110px;font:800 calc(150*var(--u))/.95 var(--display);letter-spacing:-.04em}
.d{position:absolute;left:92px;top:300px;font:700 calc(46*var(--u))/1.25 var(--font);width:480px}
svg{position:absolute;right:0;bottom:0;width:620px;height:760px}
```
js:
```js
const bot=M.stage.querySelector('#bot'); bot.style.background=M.C.accent;
const fill=(id,r,gap,c)=>{const s=M.stage.querySelector(id);let h='';const v=gap*.866;for(let y=760-r,j=0;y>220;y-=v,j++)for(let x=60+(j%2)*gap/2;x<620;x+=gap){h+=`<circle cx="${x}" cy="${y}" r="${r}" data-k="${j}"/>`}s.innerHTML='<g fill="'+c+'">'+h+'</g>';return [...s.querySelectorAll('circle')]};
const A=fill('#s1',52,112,'#4a2c1c'),B=fill('#s2',15,32,'#2a0f08');
M.travel('#top',{y:[-960,0]},0,.95); M.travel('#bot',{y:[960,0]},.12,.95);
M.reveal('#top .w','mask',.5); M.reveal('#top .d','blur',.85); M.reveal('#bot .w','mask',1.3); M.reveal('#bot .d','blur',1.65);
const fall=(L,at,sp)=>L.forEach(c=>{const j=+c.dataset.k;tl.fromTo(c,{attr:{cy:+c.getAttribute('cy')-900}},{attr:{cy:+c.getAttribute('cy')},duration:.5,ease:'power2.in'},at+j*sp+M.rand(0,.12))});
fall(A,.45,.1); fall(B,1.15,.045);
```

## Number on footage (overlay, zone [0.18, 0.5]). No box: a scrim, one huge figure, a scale that says where on the way it is.
html:
```html<div class="abs n"><span id="v">93</span><span class="u">°C</span></div><div class="abs s">not boiling water</div>
<svg class="abs" viewBox="0 0 890 30"><path id="p" d="M0 15H890" stroke="#fff" stroke-opacity=".35" stroke-width="6"/><path id="p2" d="M0 15H828" stroke-width="10"/></svg>
```
css:
```css
.n{left:80px;bottom:560px;font:800 calc(300*var(--u))/.8 var(--display);letter-spacing:-.05em;color:#fff}
.u{font-size:.36em;letter-spacing:-.02em;margin-left:.08em}
.s{left:92px;bottom:450px;font:700 calc(52*var(--u))/1.1 var(--font);color:#fff}
svg{left:92px;bottom:390px;width:890px;height:30px}
```
js:
```js
M.scrim('bottom',.7); M.stage.querySelector('#p2').setAttribute('stroke',M.C.accent);
M.travel('.n',{y:[160*M.s,0]},0,.9,'arrive',{fade:true}); M.count('#v',20,93,.05,1.4); M.draw('#p',.15,.9,'swing'); M.draw('#p2',.35,1.2,'swing'); M.reveal('.s','blur',.6);
M.leave('.n','blur'); M.leave('.s','blur'); M.leave('svg','blur');
```

## Cut-through in 3D (full, three=true). The object opens and shows what happens inside.
html:
```html<div class="abs t">Water takes the easy way</div>
```
css:
```css
.t{left:90px;right:90px;top:230px;font:800 calc(108*var(--u))/1 var(--display);letter-spacing:-.03em;text-align:center}
.l{font:700 calc(44*var(--u))/1.1 var(--font);left:90px}
```
js:
```js
const g=M.ground({tone:'light',kind:'light',x:30,y:30});
M.reveal('.t','mask',.35);
M.three((T)=>{const X=T.THREE,grp=new X.Group();T.scene.add(grp);T.floor(-1.75,.22);T.camera.position.set(0,3.6,12);T.camera.lookAt(0,.55,0);
 const steel=T.mat('#c9c6c2',{metalness:1,roughness:.28}),cof=T.mat('#3a2014',{roughness:.95,clearcoat:0});
 const ring=new X.Mesh(new X.LatheGeometry([[1.62,-.55],[1.78,-.55],[1.82,.5],[1.7,.55],[1.62,.5],[1.62,-.55]].map(p=>new X.Vector2(...p)),96),steel);ring.castShadow=ring.receiveShadow=true;
 const puck=new X.Mesh(new X.CylinderGeometry(1.58,1.58,.8,96),cof);puck.castShadow=puck.receiveShadow=true;
 const grains=new X.InstancedMesh(new X.IcosahedronGeometry(.055,0),T.mat('#5a3420',{roughness:.9,clearcoat:0}),900),m4=new X.Matrix4();for(let i=0;i<900;i++){const r=1.54*Math.sqrt(M.rand()),a=M.rand(0,6.28);m4.makeRotationY(a*3).setPosition(r*Math.cos(a),.4,r*Math.sin(a));grains.setMatrixAt(i,m4)}puck.add(grains);
 const water=T.mat('#7fc4e8',{transmission:0,roughness:.12,clearcoat:1}),drops=[];for(let i=0;i<9;i++){const d=new X.Mesh(new X.SphereGeometry(.13,24,16),water);d.castShadow=true;drops.push(d);grp.add(d)}
 grp.add(ring,puck);
 return (t)=>{const k=T.ramp(t,0,1.5,'arrive'),l=T.ramp(t,.9,2.7);grp.rotation.set(.12,-.75+.95*k,0);grp.position.y=-2.4*(1-k)-.1;puck.position.y=l*1.35;
  drops.forEach((d,i)=>{const u=((t-2.1)*.75-i*.12);d.visible=u>0&&u<1.3;const x=-.55+(i%3)*.14;d.position.set(x,2.9-u*2.7,1.1+(i%2)*.12)})}
},{fov:36});
```
