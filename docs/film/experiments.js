(() => {
  'use strict'
  // Reuse film-space drawing primitives and the same Snell calculation.
  const TAU=Math.PI*2, mix=(a,b,u)=>a+(b-a)*u

function line(c,points,color,width=2,dash=[]){
  c.save();c.strokeStyle=color;c.lineWidth=width;c.lineCap='round';c.lineJoin='round';c.setLineDash(dash)
  c.beginPath();for(const [x,y] of points)c.lineTo(x,y);c.stroke();c.restore()
}
function dot(c,x,y,r,color){
  c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,TAU);c.fill()
}

const ink='#1d4645',cool='#007170',copper='#a94416'
function refraction(dx,depth,n=1.333) {
  const i=Math.atan(dx/depth)
  const sin=n*Math.sin(i)
  if(sin>=1)return {i,refracted:null}
  const refracted=Math.asin(sin)
  return {i,refracted,slope:1/Math.tan(refracted)}
}

function arrow(c,P,A,t,col){
  const angle=Math.atan2(A[1]-P[1],A[0]-P[0])
  c.save();c.translate(mix(P[0],A[0],t),mix(P[1],A[1],t));c.rotate(angle)
  line(c,[[-15,-7],[1,0],[-15,7]],col,4);c.restore()
}
function pencil(c,X,Y,x,y,width,body=true){
  const size=Math.hypot(x-X,y-Y)
  c.save();c.translate(X,Y);c.rotate(Math.atan2(y-Y,x-X));c.scale(1,width/30)
  const tip=body?width*1.97:width*2.47
  const g=c.createLinearGradient(0,-15,0,15)
  for (const [p,col] of [[0,'#a8520c'],[.16,'#ffd25a'],[.31,'#f3ac21'],[.43,'#eba11c'],[.46,'#f5b332'],[.76,'#df8312'],[.81,'#ac5814'],[1,'#8f3a15']])g.addColorStop(p,col)
  if(!body){c.shadowColor='#54260080';c.shadowBlur=14;c.shadowOffsetX=-6;c.shadowOffsetY=7}
  c.fillStyle='#daa868';c.strokeStyle='#783e1d';c.lineWidth=1.5
  c.beginPath();c.moveTo(0,0);c.lineTo(tip,-15);c.lineTo(size,-15);c.lineTo(size,15);c.lineTo(tip,15);c.closePath();c.fill();c.stroke()
  c.shadowColor='#0000';c.fillStyle=g;c.beginPath();c.moveTo(tip,-15);c.quadraticCurveTo(tip-7,-8,tip,-3);c.quadraticCurveTo(tip-6,3,tip,9);c.quadraticCurveTo(tip-4,11,tip,15);c.lineTo(size,15);c.lineTo(size,-15);c.closePath();c.fill()
  c.fillStyle='#1b2726';c.beginPath();c.moveTo(0,0);c.lineTo(tip*.273,-4);c.lineTo(tip*.287,4);c.closePath();c.fill()
  if(body){
    c.fillStyle='#b3644c';c.fillRect(size-24,-15,24,30)
    c.fillStyle='#a57336';c.fillRect(size-40,-15,20,30)
    for(let i=0;i<4;i++){c.fillStyle='#fae0aa';c.fillRect(size-39+i*5,-14,2,28)}
  }
  c.restore()
}
function eye(c,x,y,a){
  c.save();c.translate(x,y);c.rotate(-a)
  const path=new Path2D('M-5 0 Q38 -54 99 -7 Q53 43 -5 0')
  c.fillStyle='#fff2d44f';c.fill(path)
  c.save();c.clip(path)
  dot(c,30,-3,23,'#598577');dot(c,30,-3,14,'#203c41');dot(c,22,-10,5,'#fff6d3')
  c.restore()
  c.strokeStyle=ink;c.lineWidth=3.8;c.stroke(path)
  c.stroke(new Path2D('M5 -18 Q45 -60 104 -23'))
  c.restore()
}


  const get=id=>document.getElementById(id)
  const canvas=get('experimentCanvas'),ctx=canvas.getContext('2d')
  const slider=get('angle'),extension=get('extension')
  let en=false,drag=null
  const d=199,Y=243,P=[111,Y+d]
  const radians=a=>Math.PI*a/180
  const degrees=a=>a*180/Math.PI
  function position(){
    const dx=d*Math.tan(radians(+slider.value)),A=[P[0]+dx,Y]
    const {i,refracted,slope}=refraction(dx,d)
    const r=Math.min(286,151/Math.cos(refracted))
    const E=[A[0]+r*Math.sin(refracted),Y-r*Math.cos(refracted)]
    const V=[P[0],Y+dx*slope]
    return {A,E,V,i,refracted,dx}
  }
  const choose=(z,e)=>en?e:z
  function text(label,x,y,size,color=ink,align='left',face='sans-serif'){
    ctx.save();ctx.font=(face==='math'?'italic ':'500 ')+size+'px '+(face==='math'?'Georgia':'"Noto Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif')
    ctx.fillStyle=color;ctx.textAlign=align;ctx.textBaseline='middle';ctx.fillText(label,x,y);ctx.restore()
  }
  function arc(x,y,start,end,col,angle){
    ctx.save()
    ctx.beginPath();ctx.arc(x,y,60,start,end)
    ctx.lineWidth=2.6;ctx.strokeStyle=col;ctx.stroke()
    const small=degrees(end-start)<26
    if(angle===1)text('θ₁',x+(small?31:-23),y+77,26,col,'center','math')
    else text('θ₂',x+(small?61:22),y-82,26,col,'center','math')
    ctx.restore()
  }
  function draw(){
    const c=ctx
    const {A,E,V,i,refracted,dx}=position(),waterline='#2f7a71',paper='#faf8f1',gold='#f1ab43'
    c.setTransform(2,0,0,2,0,0)
    c.fillStyle=paper;c.fillRect(0,0,730,540)
    for(let u=15;u<730;u+=32)line(c,[[u,0],[u,540]],'#33635412',1)
    for(let u=13;u<540;u+=32)line(c,[[0,u],[730,u]],'#33635412',1)
    const g=c.createLinearGradient(0,Y,0,540);g.addColorStop(0,'#91d3c350');g.addColorStop(1,'#4aafa744')
    c.fillStyle=g;c.fillRect(0,Y,730,540-Y)
    line(c,[[0,Y],[730,Y]],waterline,2.7)
    line(c,[[P[0],Y],[P[0],P[1]]],'#38635f93',1.8,[4,7])
    text(choose('空气','Air'),695,Y-34,22,ink,'right')
    text(choose('水','Water'),696,Y+37,22,cool,'right')
    // Pencil slants away from the light ray, including at shallow incidence.
    const back=[35,52]
    pencil(c,...P,...back,19)
    const V0=[P[0]+(back[0]-P[0])*d/(P[1]-back[1]),Y]
    line(c,[[A[0],57],[A[0],459]],'#2d635ca1',2,[6,8])
    line(c,[P,A,E],copper,4)
    arrow(c,P,A,.42,copper);arrow(c,A,E,.58,copper)
    arc(...A,Math.PI/2,Math.PI/2+i,copper,1)
    arc(...A,-Math.PI/2,-Math.PI/2+refracted,copper,2)
    c.save();c.translate(...E);c.scale(.79,.79);eye(c,0,0,Math.PI/2-refracted);c.restore()
    dot(c,...P,6,copper)
    line(c,[[P[0]+9,P[1]],[404,P[1]]],copper,1.8,[3,6])
    text(choose('实际的笔尖','Actual tip'),426,P[1]+1,25,copper)
    if(extension.checked){
      line(c,[A,V],cool,3.2,[8,6])
      line(c,[V0,V],'#15796c51',14)
      line(c,[V0,V],cool,2,[4,5])
      dot(c,...V,7,cool)
      const guideY=Math.max(345,V[1]+3)
      line(c,[V,[V[0]+28,guideY],[405,guideY]],'#1d7069ad',2,[4,6])
      text(choose('看到的笔尖','Apparent tip'),426,guideY,25,cool)
    }
    dot(c,...A,drag===null?22:27,'#b66b183b');dot(c,...A,14,'#723c0e');dot(c,...A,11,gold);dot(c,...A,3,paper)
    const degrees1=degrees(i).toFixed(1)+'°',degrees2=degrees(refracted).toFixed(1)+'°'
    get('incidence').value=degrees1;get('refraction').value=degrees2
    slider.setAttribute('aria-valuetext',degrees1)
    const apparent=(10*dx/(d*Math.tan(refracted))).toFixed(1)
    get('reading').textContent=extension.checked?choose(
      '实际笔尖在水下 10 厘米。沿视线往回找，它看起来只在水下约 '+apparent+' 厘米。',
      'The tip is 10 cm below the surface. Tracing this ray back, it appears to be only '+apparent+' cm deep.'):
      choose('光从水中斜着进入空气时，会偏离法线。试试把视线向后延长。','The ray bends away from the normal as it enters the air. Try extending your line of sight.')
  }
  const local=event=>{
    const r=canvas.getBoundingClientRect()
    return [(event.clientX-r.left)*730/r.width,(event.clientY-r.top)*540/r.height]
  }
  function setAngle(event){
    const [x]=local(event)
    slider.value=String(Math.round(2*degrees(Math.atan((x-P[0])/d)))/2)
    draw()
  }
  canvas.addEventListener('pointerdown',event=>{
    if(event.button!==0||drag!==null)return
    const [x,y]=local(event)
    if(Math.abs(y-Y)>60||x<58||x>475)return
    drag=event.pointerId
    canvas.setPointerCapture(drag)
    setAngle(event)
  })
  canvas.addEventListener('pointermove',event=>{if(drag===event.pointerId)setAngle(event)})
  function stop(event){
    if(drag!==event.pointerId)return
    drag=null;draw()
  }
  for(const key of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(key,stop)
  slider.addEventListener('input',draw)
  extension.addEventListener('change',draw)
  get('reset').addEventListener('click',()=>{slider.value='37';extension.checked=true;draw()})
  window.labLocale=value=>{en=value;draw()}
})();

(() => {
  'use strict'
  const table={
    H:[410.174,434.0462,486.13615,656.28518],
    He:[447.1479,501.5678,587.56148,667.81517],
    Hg:[404.6563,435.8328,546.0735,579.0663]
  }
  const names={H:['氢','Hydrogen'],He:['氦','Helium'],Hg:['汞','Mercury']}
  const sky=['H','He']
  const tabs=[...document.querySelectorAll('button[data-lab]')],choices=[...document.querySelectorAll('button[data-gas]')]
  const get=id=>document.getElementById(id)
  let en=false,selected='',sample=0
  const say=(z,e)=>en?e:z
  const values=id=>table[id].map(u=>u.toFixed(1)).join(say('、',', '))+' nm'
  function label(c,text,x,y,sz,color,align='left',math=false){
    c.save();c.textAlign=align;c.textBaseline='middle';c.fillStyle=color
    c.font=math?'italic '+sz+'px Georgia':'500 '+sz+'px "Noto Sans SC","Microsoft YaHei",sans-serif'
    c.fillText(text,x,y);c.restore()
  }
  function draw(){
    const canvas=get('skyChart'),c=canvas.getContext('2d')
    const match=selected===sky[sample],starLines=table[sky[sample]]
    c.setTransform(2,0,0,2,0,0)
    const dark=c.createLinearGradient(0,0,730,540)
    dark.addColorStop(0,'#143b47');dark.addColorStop(.42,'#092b39');dark.addColorStop(1,'#051c29')
    c.fillStyle=dark;c.fillRect(0,0,730,540)
    for(let i=0;i<142;i++){
      const x=(i*714.24+61)%730,y=(Math.cos(i*23.3)*.5+.5)*540
      c.fillStyle=i%6===0?'#ffe7ae66':'#fff4cf2d'
      c.beginPath();c.arc(x,y,.45+(i%8)/10,0,2*Math.PI);c.fill()
    }
    const x=49,y=149,w=632
    const coord=nm=>x+(nm-390)*w/305
    const colors=c.createLinearGradient(x,y,x+w,y)
  for(const [nm,c] of [[390,'#6144ae'],[418,'#7750c9'],[449,'#3b6edc'],[478,'#38afea'],[496,'#53d7c2'],[526,'#64ca76'],[555,'#c7d963'],[582,'#ffde66'],[609,'#ffa131'],[641,'#e34c35'],[686,'#ac3431'],[695,'#872a31']])colors.addColorStop((nm-390)/305,c)

    const ivory='#ffe6bc',mint='#9bdfd0'
    label(c,say('模拟星光','Simulated starlight')+'  '+(sample?'B':'A'),x,75,30,ivory)
    label(c,'390 – 695 nm',x+w,75,24,ivory,'right',true)
    c.fillStyle=colors;c.fillRect(x,y-32,w,64)
    for(const value of starLines){
      const a=coord(value)
      c.fillStyle='#051326';c.fillRect(a-3.5,y-32,7,64)
      c.strokeStyle=match?'#ffdd93':'#adcaca83';c.lineWidth=match?2.4:1.8;c.setLineDash([5,7])
      c.beginPath();c.moveTo(a,y+38);c.lineTo(a,321);c.stroke()
    }
    c.setLineDash([])
    c.fillStyle='#02131bdc';c.fillRect(x,323,w,68)
    if(selected){
      for(const nm of table[selected]){
        const a=coord(nm)
        c.save()
        c.fillStyle=colors
        c.shadowBlur=26;c.shadowColor='#a0ffe9';c.fillRect(a-4,326,8,60)
        c.fillStyle='#ffffff5e';c.fillRect(a-1.6,326,3.2,60);c.restore()
        if(match){
          c.fillStyle='#ffe2a3';c.beginPath();c.arc(a,408,4,0,2*Math.PI);c.fill()
        }
      }
    }else label(c,say('请选择一种气体','Select a gas'),365,357,24,'#b3c5c3','center')
    c.strokeStyle='#bed5d384';c.lineWidth=1.5
    c.beginPath();c.moveTo(x,427);c.lineTo(x+w,427);c.stroke()
    for(const nm of [400,450,500,550,600,650,690]){
      const p=coord(nm)
      c.beginPath();c.moveTo(p,426);c.lineTo(p,436);c.stroke()
    }
    label(c,say('实验室谱线','Laboratory lines'),x,478,27,ivory)
    if(selected)label(c,names[selected][en?1:0]+'   '+selected,x+w,478,26,mint,'right')
    const response=match?say('四条线都对齐了。这组暗线来自'+names[selected][0]+'，它吸收了这些波长的光。','All four lines match. '+names[selected][1]+' absorbed light at these wavelengths.'):
      selected?say('四条线没能同时对齐。看看最右边的亮线，再试试另一种气体。','Look at the rightmost bright line. Does it line up with the dark line in the red?'):
      say('上方的星光缺了四种颜色。选一种气体，看看下方会出现什么。','Four colors are missing above. Pick a gas to see its lines below.')
    get('feedback').textContent=response
    get('feedback').dataset.match=String(match)
    get('sampleNumber').textContent=say('模拟星光 ','Simulated star ')+(sample?'B':'A')+'　·　'+(sample+1)+' / 2'
    const description=say('星光暗线位置为 ','Dark lines at ')+values(sky[sample])+(selected?say('。亮线位置为 ','. Bright lines at ')+values(selected):'')
    canvas.setAttribute('aria-label',description);get('lineValues').textContent=description
    for(const b of choices)b.setAttribute('aria-pressed',String(selected===b.dataset.gas))
  }
  function chooseTab(key){
    for(const b of tabs){
      const current=b.dataset.lab===key
      b.setAttribute('aria-pressed',String(current));get(b.dataset.lab).hidden=!current
    }
    if(key==='stars')draw()
  }
  for(const b of tabs)b.addEventListener('click',()=>chooseTab(b.dataset.lab))
  for(const b of choices)b.addEventListener('click',()=>{selected=b.dataset.gas;draw()})
  get('nextStar').addEventListener('click',()=>{sample=1-sample;selected='';draw()})
  window.skyLocale=value=>{en=value;draw()}
})();

const englishLabels = document.documentElement.lang === "en";
window.labLocale(englishLabels);
window.skyLocale(englishLabels);
