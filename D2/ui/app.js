'use strict';
const $=id=>document.getElementById(id), clone=structuredClone;
const esc=s=>String(s).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const icon=(name,size=17)=>'<svg width="'+size+'" height="'+size+'" viewBox="0 0 24 24" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" fill="none"><path d="'+({
 undo:'M9 4 3 10l6 6M3 10h11a6 6 0 0 1 0 12',redo:'M15 4l6 6-6 6m6-6H10a6 6 0 0 0 0 12',
 reset:'M3 4v6h6M3 10a9 9 0 1 1 2 8',play:'M6 4v16l13-8z',list:'M9 6h12M9 12h12M9 18h12M3 6h1M3 12h1M3 18h1',
 edit:'m4 16 12-12 4 4L8 20H4zM14 6l4 4',settings:'M4 7h8m5 0h3M4 17h3m5 0h8M12 4v6M7 14v6',
 save:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',load:'M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5',
 swords:'M3 3l5 1 11 12-3 3L4 8zM14 20l6-6m-2 4 3 3M14 8l3-4 4-1-1 5-4 3M9 16l-4 4M4 14l6 6',
 empty:'M5 3h14v18H5zM9 8h6m-6 4h6m-6 4h3',
 shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5z'
})[name]+'"/></svg>';
const crests={
 '厄影潘多拉':['#9f7bea','#403182','M8 15 17 19 22 6 28 19 42 10 39 30 31 39 23 34 16 39 9 30Z M13 24 22 26 19 31Z M28 26 37 23 31 31Z'],
 '泷景':['#3fd8ce','#06768b','M24 4Q2 28 12 38Q26 51 40 31Q24 40 18 31Q14 24 24 4ZM27 15Q26 26 22 29Q34 35 42 16Q36 20 27 15Z'],
 '墨菲斯':['#739edb','#313f73','M7 17 30 5 21 17 42 12 36 22 16 30 19 23 6 28ZM8 39 33 26 40 31 29 32 15 43Z'],
 '御械女帝':['#ed9f62','#9e3c25','M4 12 16 20 24 6 32 20 44 12 39 32H9ZM10 36H38L34 41H14ZM24 18 19 24 24 29 29 24Z'],
 '圣裁战龙王':['#e6bd67','#99541c','M7 7 22 15 40 6 35 16 43 21 30 27 38 28 30 38 11 43 20 34 14 24 6 25 11 17ZM21 18 28 22 34 18Z'],
 '噬元械龙':['#7e9fac','#2b495f','M24 3 41 13V34L24 45 7 34V13ZM24 10 13 17V30L24 37 35 30V17ZM26 12 16 26H23L21 35 32 21H25Z']};
function badge(name,size=58){
 if(typeof PET_ASSETS!=='undefined'&&PET_ASSETS[name])return petPortrait(name,size,'bg');
 let [c,d,path]=crests[name];
 return '<span class="crest '+(size<48?'sm':'')+'" style="background:linear-gradient(145deg,'+c+','+d+')"><svg width="'+size+'" height="'+size+'" viewBox="-4 -4 56 56"><circle cx="24" cy="24" r="25" fill="none" stroke="#ffffff25"/><path fill="#fff" fill-rule="evenodd" d="'+path+'"/></svg></span>';
}
const side=i=>i?'乙':'甲', tone=i=>i?'b':'a';
const tag=(x,c='')=>'<span class="tag '+c+'">'+x+'</span>';
const btn=(text,action,off=false,cls='')=>'<button type="button" class="'+cls+'" data-action="'+action+'" '+(off?'disabled':'')+'>'+text+'</button>';
let meta,match,editing=false,draft,focusTeam=0,slot=0,picks=[],busy=false,previewNo=0,toastId,fxEnabled=true,lastStepFx=null,metaCostFilter='',metaSearch='';
function toast(t){clearTimeout(toastId);$('toast').textContent=t;$('toast').style.display='block';toastId=setTimeout(()=>$('toast').style.display='none',3600)}
function modal(html){$('inside').innerHTML=html;$('modal').showModal()}
async function api(op,d=null){
 const r=await fetch(op,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});
 const v=await r.json();if(!r.ok)throw Error(v.error||'服务不可用');return v;
}
function selectPage(edit){
 editing=edit;
 document.body.classList.toggle('battle-mode',!edit);
 $('setupPage').classList.toggle('active',edit);$('battlePage').classList.toggle('active',!edit);
 $('save').disabled=edit;$('load').disabled=edit;
 if(edit)$('skillTip').hidden=true;
}
function extractStepFx(step){
 if(!step||!Array.isArray(step.events))return null;
 const pops=[[],[]],lunges=[false,false],hits=[false,false];
 let banner='';
 for(const e of step.events){
  const d=e.detail;
  if(d?.check&&Array.isArray(d.events)){
   if(!banner)banner='【'+d.pet+'】使出【'+d.skill+'】！';
   lunges[e.side]=true;
   if(!d.check.hit){
    pops[1-e.side].push({cls:'miss',text:'MISS'});
    continue;
   }
   for(const v of d.events){
    if(v.hp_loss>0){
     const tgt=v.side!==undefined?v.side:(1-e.side);
     hits[tgt]=true;
     pops[tgt].push({cls:d.critical?'crit':'dmg',text:(d.critical?'暴击 ':'')+'-'+v.hp_loss});
    }
    if(v.absorbed>0){
     const tgt=v.side!==undefined?v.side:(1-e.side);
     pops[tgt].push({cls:'shield',text:'护盾 -'+v.absorbed});
    }
    if(v.event==='回复'&&v.amount>0){
     const tgt=v.side!==undefined?v.side:e.side;
     pops[tgt].push({cls:'heal',text:'+'+v.amount});
    }
   }
  }else if((e.event==='场地回复'||e.event==='药剂')&&e.amount>0&&e.side!==undefined){
   pops[e.side].push({cls:'heal',text:'+'+e.amount});
  }else if(e.event==='异常结算'&&e.loss>0&&e.side!==undefined){
   hits[e.side]=true;
   pops[e.side].push({cls:'dmg',text:e.status+' -'+e.loss});
  }else if(['主动换宠','阵亡补位'].includes(e.event)&&!banner){
   banner=side(e.side)+'方派出【'+(match?.spec?.[e.side]?.[e.slot]?.name||'')+'】';
  }
 }
 return {pops,lunges,hits,banner};
}
let aiState={available:false,enabled:false,deterministic:false,lastProbs:[],lastMove:''};
function syncAiUi(ai){
 if(ai)aiState=ai;
 const tb=$('aiToggleBtn'),mb=$('aiMirrorBtn');
 if(tb){
  tb.textContent=aiState.enabled?'AI乙方: 开':'AI乙方: 关';
  tb.classList.toggle('primary',!!aiState.enabled);
  tb.disabled=!aiState.available;
  tb.title=aiState.available?'切换乙方由 actor_latest.pt 自动出招':(aiState.error||'未加载 AI 权重');
 }
 if(mb)mb.disabled=!aiState.available;
}
function showMatch(data,withFx=false){
 match=data;selectPage(false);draft=null;
 if(data.ai)syncAiUi(data.ai);
 picks=match.state.legal.map(list=>list.length===1?list[0]:'');
 if(aiState.enabled){
  if(match.state.legal[0].includes('wait')&&match.state.pending.includes(1)&&!match.state.pending.includes(0))picks[0]='wait';
  picks[1]='__ai__';
 }
 lastStepFx=(withFx&&fxEnabled&&match.cursor>0)?extractStepFx(match.steps[match.cursor-1]):null;
 if(data.warning)toast(data.warning);
 render();
}
async function change(op,d){
 if(busy)return;busy=true;
 try{showMatch(await api(op,d),op==='step')}catch(e){toast(e.message)}finally{busy=false}
}
function labels(mem,pet,sideIdx){
 const l=mem.local||{},vals={};
 const badges=sideIdx!==undefined?match?.state?.badges?.[sideIdx]:null;
 if(!badges){
  Object.assign(vals,{'魔能':mem.mana,'厄影':mem.shadow,'火力':mem.fire,'龙魂':l.souls,'灵露':l.dew,'灵能':l.energy,'着色':mem.colors?.length,'减伤次数':l.count,'限伤次数':l.caps,'记录属性':mem.recorded?.join(' / '),'灵芽':mem.bud});
 }
 if(l.form&&l.form!=='常态')vals['形态']=l.form;
 if(pet.locks.length||pet.holy_locks.length)vals['锁强']=[...pet.locks,...pet.holy_locks].join(' / ');
 if(pet.critical)vals['暴击']=pet.critical;
 if(pet.deep_sleep)vals['沉睡']=true;
 if(l.induce)vals['诱导技能格']=l.induce[0]+1;
 const a=(badges||[]).concat(Object.entries(vals).filter(x=>x[1]).map(([k,v])=>k+(v===true?'':' '+v)));
 if(l.durations?.immune||l.immune>match.state.turn)a.push('免疫异常 '+(l.durations?.immune?.[1]??(l.immune-match.state.turn)));
 for(const x of Object.values(pet.buffs||{}))a.push(x.op+(x.key||'')+' · '+(x.left==null?'永久':x.left+(['提升先手','降低先手','必定先手','必定后手','降低速度'].includes(x.op)?'次排序':'回合')));
 for(const [op,key,n,left] of Object.values(pet.modifiers||{})){
  const value=typeof n==='object'?(n.copy_stage||key)+(n.add_stage?('偏移'+n.add_stage):''):['必暴','免疫概率暴击','免伤','强化反转','异常反弹'].includes(op)?'':n+(['增疗','减疗','压低血限','强化增效','强化减效','跟随回血','限伤转怒'].includes(op)?'%':'');
  a.push(op+(key==='全部'?'':key)+value+' · '+left+'回合');
 }
 return a.concat(Object.keys(pet.ticks),Object.entries(pet.stages).map(([k,v])=>k+(v>0?'+':'')+v));
}
function chosen(i){
 let code=picks[i],t=match.state.battle.teams[i];
 if(!code)return '未选择';
 if(code==='escape')return '逃跑';
 if(code[0]==='p')return '药剂 '+(+code[1]+1);
 if(code==='wait')return match.state.pending.length?match.state.pending.includes(i)?'随机补位':'等待对方补位':'等待';
 return code[0]==='s'?'换上 '+match.spec[i][+code[1]].name:match.spec[i][t.active].skills[+code[1]].name;
}
function specialLabels(i){
 const st=match.state,t=st.battle.teams[i],k=t.active,u=t.members[k],special=[];
 if(t.immune)special.push(t.immune_left?'防踢 '+t.immune_left+' 回合':'防踢');
 if(st.battle.confined[i])special.push('禁锢 '+st.battle.confined[i]);
 if(st.battle.restricted[i])special.push('限换 '+st.battle.restricted[i]);
 for(const m of st.battle.marks){
  if(m.owner[0]!==i||m.owner[1]!=null&&m.owner[1]!==k||m.pid!=null&&m.pid!==u.pid)continue;
  special.push(m.name+' × '+m.stacks+(m.remaining==null?'':' · 剩 '+m.remaining+' 次'));
 }
 return special;
}
function hudPlate(i){
 const st=match.state,t=st.battle.teams[i],k=t.active,p=match.spec[i][k],u=t.members[k],mem=st.memory[i][k];
 const hpPct=Math.max(0,Math.min(100,100*u.hp/p.hp));
 const shPct=Math.max(0,Math.min(100,100*u.shield/p.hp));
 const hpCls=hpPct<25?'low':hpPct<55?'mid':'';
 const balls=t.members.map((m,x)=>'<span class="ball '+(m.hp?'':'ko')+(x===k&&m.hp?' active':'')+'" title="'+esc(match.spec[i][x].name+(m.hp?' '+m.hp+'/'+m.maximum:' 已阵亡'))+'"></span>').join('');
 const chips=labels(mem,u,i).concat(specialLabels(i)).map(statusTagHtml).join('');
 return '<div class="hud-plate '+tone(i)+'">'+
  '<div class="hud-head">'+petPortrait(p.name,48,'hud'+i)+
   '<div class="hud-meta"><div class="hud-title-row"><span class="hud-name">'+esc(p.name)+'</span><span class="lv-badge">Lv.'+p.level+'</span>'+p.types.map(typePill).join('')+talentIcon(p.name,p.talent,p.talent_id)+'</div>'+
   '<div class="balls">'+balls+'</div></div>'+
   '<div class="hud-actions">'+btn('详情','inspect:'+i,false,'hud-btn')+btn('配置','edit:'+i+':'+k,false,'hud-btn')+'</div>'+
  '</div>'+
  '<div class="hp-wrap"><div class="hp-numbers"><span>精力 <b>'+u.hp+'</b> / '+p.hp+'</span><span class="shield-num">'+shieldIconHtml()+' '+u.shield+'</span></div>'+
  '<div class="hp-track"><div class="hp-fill '+hpCls+'" style="width:'+hpPct+'%"></div>'+(u.shield?'<div class="hp-shield-bar" style="width:'+shPct+'%"></div>':'')+'</div></div>'+
  '<div class="hud-chips">'+chips+'</div>'+
 '</div>';
}
function renderArenaStage(){
 const s=match.state,pending=s.pending.length>0,done=s.outcome!==null;
 const title=done?(['甲方胜出','乙方胜出'][s.outcome]||(s.outcome==='limit'?'已达回合上限':'平局')):pending?'阵亡补位':'第 <span class="num">'+String(s.turn+1).padStart(2,'0')+'</span> 回合';
 const [ga,gb]=s.board.sides;
 const activeField=Object.values(s.fields).find(v=>v.rounds);
 const fieldName=(ga.name!==gb.name||ga.left!==gb.left)?(ga.name||gb.name||''):(activeField?.name||'');
 const fm=fieldMeta(fieldName);
 const fieldTitle=(ga.name!==gb.name||ga.left!==gb.left)?'双侧独立场地':(fieldName||'无场地');
 const fieldSub=(ga.name!==gb.name||ga.left!==gb.left)?('甲:'+(ga.name||'无')+'('+ga.left+') / 乙:'+(gb.name||'无')+'('+gb.left+')'):(activeField?activeField.rounds+' 回合':fm.kind);
 const fighters=[0,1].map(i=>{
  const t=s.battle.teams[i],k=t.active,p=match.spec[i][k],u=t.members[k];
  const fx=lastStepFx;
  const cls=['fighter',tone(i),u.hp?'':'ko',(fx&&fx.lunges[i])?'lunge-'+tone(i):'',(fx&&fx.hits[i])?'hit-shake':''].filter(Boolean).join(' ');
  const pops=(fx&&fx.pops[i].length)?'<div class="float-pops">'+fx.pops[i].map(x=>'<span class="pop-num '+x.cls+'">'+esc(x.text)+'</span>').join('')+'</div>':'';
  const tickKeys=Object.keys(u.ticks||{});
  const statusFx=tickKeys.length?'<div class="status-fx">'+tickKeys.slice(0,3).map(k=>{const uIcon=statusIconUrl(k);return '<span>'+(uIcon?'<img src="'+uIcon+'" alt="">':'')+esc(k)+'</span>'}).join('')+'</div>':'';
  return '<div class="'+cls+'">'+pops+'<div class="fighter-body">'+petSprite(p.name,{side:i,idPrefix:'sp'+i})+(u.shield>0?'<div class="shield-dome"></div>':'')+statusFx+'</div><div class="pedestal"></div></div>';
 }).join('');
 const statStrips=[0,1].map(i=>{
  const p=match.spec[i][s.battle.teams[i].active];
  const vals=[...s.actual[i].map(n=>+n.toFixed(1)),p.hit+'/'+p.dodge];
  return '<div class="stat-strip">'+['攻击','防御','魔攻','魔抗','速度','命/闪'].map((n,z)=>'<div><small>'+n+'</small><b>'+vals[z]+'</b></div>').join('')+'</div>';
 }).join('');
 return '<section class="arena-stage" data-theme="'+fm.theme+'">'+
  '<div class="stage-sky"></div><div class="stage-ambient"></div><div class="stage-ground"></div>'+
  '<div class="hud-top">'+hudPlate(0)+
   '<div class="hud-center"><div class="vs-badge">VS</div><h1>'+title+'</h1>'+
   '<div class="field-orb" style="--orb-accent:'+fm.accent+';--orb-glow:'+fm.glow+'" title="'+esc(fm.desc)+'">'+fieldOrbIcon(fieldName)+'<div class="field-orb-text"><strong>'+esc(fieldTitle)+'</strong><small>'+esc(fieldSub)+'</small></div></div>'+
   '<div class="hud-center-tools"><span class="seed-pill">种子 '+match.config.seed+'</span>'+btn(icon('reset',13)+'重开','reset',false,'hud-btn')+btn(icon('settings',13)+'配置双方','edit:0:0',false,'hud-btn')+'</div></div>'+
   hudPlate(1)+'</div>'+
  (lastStepFx?.banner?'<div class="battle-banner">'+esc(lastStepFx.banner)+'</div>':'')+
  '<div class="stage-fighters">'+fighters+'</div>'+
  '<div class="stage-stats">'+statStrips+'</div>'+
 '</section>';
}
function sideCard(i){
 let st=match.state,t=st.battle.teams[i],k=t.active,p=match.spec[i][k],mem=st.memory[i][k],group=match.spec[i],leg=st.legal[i];
 const can=c=>leg.includes(c),active=c=>picks[i]===c?' chosen':'';
 const extras=leg.filter(c=>c==='escape'||c.startsWith('p')).map(c=>btn(c==='escape'?'逃跑':'药剂 '+(+c[1]+1)+' ×'+st.inventory[i][+c[1]].count,'pick:'+i+':'+c,false,'tiny'+active(c))).join('');
 const body=p.skills.map((s,x)=>{
  let code='m'+x,pp=st.pp[i][k][x],prio=st.priority[i][x],tm=typeMeta(s.element),ppPct=s.pp?Math.max(0,Math.min(100,100*pp/s.pp)):0;
  return btn(
   '<div class="prio-badge" title="当前先手 '+prio+'">'+prio+'<small>先手</small></div>'+
   '<div class="skill-main"><div class="skill-top"><strong>'+esc(s.name)+'</strong><span class="dot"></span></div>'+
   '<div class="skill-meta"><span>'+esc(s.element)+'·'+esc(s.category)+(s.power?' '+s.power:'')+'</span><span>PP '+pp+'/'+s.pp+'</span></div>'+
   '<div class="pp-bar '+(pp<=1?'low':'')+'"><span style="width:'+ppPct+'%"></span></div></div>',
   'pick:'+i+':'+code,!can(code),'skill'+active(code)
  ).replace('<button ','<button data-tip-side="'+i+'" data-tip-idx="'+x+'" style="--type-bg:'+tm.bg+';--type-bg2:'+tm.bg2+';--type-bdr:'+tm.border+';--type-glow:'+tm.glow+'" title="'+esc(tips[s.name]||'')+'" ');
 }).join('');
 const bench=group.map((q,x)=>{
  if(x===k)return '';let c='s'+x,v=t.members[x],hpPct=v.maximum?Math.max(0,Math.min(100,100*v.hp/v.maximum)):0;
  return btn(petPortrait(q.name,30,'bn'+i+'_'+x)+'<span><b>'+esc(q.name)+'</b><small>'+(v.hp?v.hp+' / '+v.maximum:'已阵亡')+'</small><div class="mini-hp"><span style="width:'+hpPct+'%"></span></div></span>','pick:'+i+':'+c,!can(c),'reserve'+active(c));
 }).join('');
 const pendingSide=st.pending.includes(i);
 const aiHosted=i===1&&aiState.enabled;
 const aiProbTxt=(aiHosted&&aiState.lastProbs?.length)?'AI思考: '+aiState.lastProbs.map(x=>x.cmd+'('+(x.prob*100).toFixed(0)+'%)').join(' · '):'';
 return '<article class="panel side '+tone(i)+'">'+
  '<div class="deck-head"><span class="deck-title">'+side(i)+'方操作 · '+esc(p.name)+(aiHosted?' <small>[AI托管]</small>':'')+'</span><span class="pick-pill">'+(st.outcome!==null?'已结束':aiHosted?(aiProbTxt||'AI自动出招'):chosen(i))+'</span></div>'+
  '<div class="body"><div class="between section"><h3>选择技能</h3>'+btn('状态详情','inspect:'+i,false,'flat tiny')+'</div><div class="skills">'+body+'</div>'+
  '<div class="between section"><h3>'+(pendingSide?'选择替补':'换宠')+'</h3>'+(can('wait')?btn(st.pending.length?chosen(i):'等待','pick:'+i+':wait',false,'tiny'+active('wait')):'<small>点击队友切换</small>')+'</div>'+
  '<div class="bench '+(pendingSide?'pending-box':'')+'">'+(bench||'<small>无场下队友</small>')+'</div></div>'+
  (extras?'<div class="line extras-row">'+extras+'</div>':'')+
 '</article>';
}
function eventText(e){
 const d=e.detail;
 if(d?.check && Array.isArray(d.events)){
  if(d.silent)return d.pet+' · '+d.skill+'（无动画，详见事件）';
  const lines=d.events.map(v=>{
   if(Array.isArray(v.display)&&!v.display.length)return v.event+'（隐藏数值）';
   if(v.display?.length>1)return v.event+' '+v.display.join(' / ')+' · 实扣 '+v.hp_loss;
   if(v.display?.length===1&&v.hp_loss!==undefined&&v.display[0]!==-v.hp_loss)return v.event+' 显示 '+v.display[0]+' · 实扣 '+v.hp_loss;
   if(v.event==='PP变化')return side(v.side)+'方第 '+(v.member+1)+' 格 PP '+v.old.join('/')+' → '+v.new.join('/');
   if(v.event==='附加效果'){const op=v.detail?.operation?v.detail:v;return op.operation+' · '+side(op.side)+'方'}
   if(v.hp_loss!==undefined)return v.event+' −'+v.hp_loss+(v.absorbed?' · 护盾 −'+v.absorbed:'');
   if(v.losses)return '波及 −'+Object.values(v.losses).reduce((a,b)=>a+b,0);
   if(v.event==='回复'&&v.amount===0)return '';
   return v.event+' '+(typeof v.amount==='number'?(v.amount>0&&v.event==='回复'?'+':'')+v.amount:v.result||v.name||'');
  }).filter(Boolean);
  if(d.affinity?.steps?.length>1)lines.push(d.affinity.steps.map(t=>esc(t.rule)+' ×'+esc(t.value)).join(' → '));
  return (d.follow?'追击 · ':'')+d.pet+' · '+d.skill+(d.redirected?' · 改向自身':'')+(d.critical?' · 暴击':'')+(d.relation&&d.relation!=='1'?' ×'+d.relation:'')+(d.check.hit?(d.check.display_miss?'（显示失手，实际命中）':''):'（'+d.check.reason+'）')+'<small>'+lines.join('，')+'</small>';
 }
 if(['主动换宠','阵亡补位','驱逐结算','即时驱逐'].includes(e.event))return e.event+' · '+(match.spec[e.side][e.slot]?.name||'未换宠');
 if(e.event==='场地回复'||e.event==='药剂')return e.event+' '+e.amount;
 if(e.event==='场地自然解除')return e.partial?'混乱 · 单侧清场':'场地到期 · 排序后清场';
 if(e.event==='双损解除')return '双损解除';
 if(e.event==='附加效果')return d.operation+' · '+side(d.side)+'方';
 if(e.event==='场地固伤')return e.event+' −'+d.hp_loss;
 if(e.event==='场地异常')return e.kind+' · '+e.result;
 if(e.event==='复活')return '复活 · 回复 '+e.recovery;
 if(['逃跑','曙光重置','雷暴删PP'].includes(e.event))return e.event;
 if(e.event==='异常结算')return e.status+' −'+e.loss;
 if(e.event==='主动取消'&&e.reason!=='换宠')return '取消出招 · '+e.reason;
 if(e.event==='驱逐压制')return e.event;
 if(e.event==='控制结算')return e.kind+(e.released?'解除':'持续');
 return '';
}
async function previewTurn(){
 const box=$('turnPreview');
 if(!box||!picks.every(Boolean))return;
 box.textContent='正在核对行动顺序…';
 try{
  const r=await api('turn-preview',picks);
  if(!box.isConnected)return;
  if(r.phase==='补位'){
   box.textContent='补位顺序　'+r.order.map(i=>side(i)+'方'+(r.random.includes(i)?'（随机）':'')).join(' → ')+'　·　不推进回合';
   return;
  }
  const lead=r.first===null?'同速 · 提交时随机':side(r.first)+'方先手 · '+r.reason;
  const rows=r.rows.map((t,i)=>side(i)+'方 '+t.name+'　先手 '+t.priority+' / 速度 '+t.speed+
   (t.force?' · '+(t.force>0?'必先':'必后')+'效果':'')+(t.mask?' · 排到先手时屏蔽主动效果':'')+
   (t.follow.length?' · 待带出第 '+t.follow.join('、')+' 格':''));
  box.innerHTML='<strong>'+esc(lead)+'</strong>'+rows.map(s=>'<span>'+esc(s)+'</span>').join('');
 }catch(e){box.textContent='预览不可用 · '+e.message}
}
function render(){
 const {state:s,cursor:c,steps:h}=match,pending=s.pending.length>0,done=s.outcome!==null;
 let log=h.slice(0,c).map((t,x)=>'<div class="entry"><div class="between"><strong>第 '+t.turn+' 回合'+(t.phase==='补位'?' · 补位':'')+'</strong>'+btn('详细事件','events:'+x,false,'tiny flat')+'</div>'+t.events.map(e=>{
  let txt=eventText(e);return txt?'<div class="event '+tone(e.side)+'"><b>'+side(e.side)+'</b>'+txt+'</div>':''
 }).join('')+'</div>').reverse().join('');
 $('main').innerHTML=renderArenaStage()+
 (c<h.length?'<div class="warn">正在查看历史局面。提交新指令会替换此处之后的回合，可先导出存档保留原路线。</div>':'')+
 '<div class="cards">'+sideCard(0)+sideCard(1)+'<section class="panel log"><div class="between logtop"><h2 class="line">'+icon('list')+'战斗记录</h2>'+tag('已结算 '+s.turn+' 回合')+'</div><div id="feed">'+(log||'<div class="empty"><div>'+icon('empty',46)+'<h3>等待首回合</h3><p>为甲乙双方选择技能或换宠，<br>结算后在这里查看出招与伤害。</p></div></div>')+'</div></section></div>'+
 '<div class="panel control"><div class="between"><div class="line">'+btn(icon('undo')+'回退回合','undo',!c)+btn(icon('redo')+'前进','seek:'+(c+1),c===h.length)+'</div><span class="sub">'+(done?'可回退重试或重新开局':pending?'补位不消耗回合':aiState.enabled?'AI已托管乙方 · 选好甲方后按 Enter 结算':'双方同时提交 · Enter 结算')+'</span>'+btn(icon('play',18)+(done?'对战结束':pending?'确认补位':'结算本回合'),'step',done||!(aiState.enabled?Boolean(picks[0]):picks.every(Boolean)),'primary go')+'</div>'+
 (done?'':'<div id="turnPreview" class="sub" aria-live="polite">选好双方行动后预览顺序，不扣 PP。</div>')+
 (h.length?'<div class="track">'+[null,...h].map((t,x)=>btn(t?t.turn+(t.phase==='补位'?' 补':''):'开局','seek:'+x,false,x===c?'now':x>c?'future':'')).join('')+'</div>':'')+'</div>'+
 '<footer class="between"><span>本地模拟 · 六只三费预设 · D2.26 规则开发版 · 概率可配置</span><span>当前对局自动保存在本机</span></footer>';
 previewTurn();
}

const field=(name,raw)=>'<label>'+name+raw+'</label>';
function select(key,val,pairs){
 return '<select data-field="'+key+'">'+pairs.map(x=>{
 let [v,l]=Array.isArray(x)?x:[x,x];return '<option value="'+esc(v)+'" '+(v===val?'selected':'')+'>'+esc(l)+'</option>'
 }).join('')+'</select>';
}
function num(key,val,min=0,max=999){return '<input type="number" data-field="'+key+'" value="'+esc(val)+'" min="'+min+'" max="'+max+'" step="1">'}
function current(){return draft.teams[focusTeam][slot]}
function equipmentRow(item,x){
 const spec=meta.gearSlots[x],key='gear.'+x+'.';
 const names=[['','未装备'],...Object.entries(spec.items).map(([name,[k,v]])=>[name,name+' · '+meta.stats[k]+' +'+v])];
 const legacy=!('sub' in item);
 if(legacy)names.unshift(['@old','旧版 · '+(item.name||'自定义')]);
 const subs=Object.entries(spec.subs).map(([name,n])=>[name,name+' +'+n]);
 const extra=legacy?esc([...item.stats,item.hit,item.dodge].map((v,k)=>v?[...meta.stats,'命中','闪避'][k]+' +'+v:'').filter(Boolean).join(' / ')||'无加成'):
   (item.name?select(key+'sub',item.sub,subs):'—');
 return '<tr><td>'+spec.slot+'</td><td>'+select(key+'name',legacy?'@old':item.name,names)+'</td><td>'+extra+'</td><td>'+select(key+'enabled',item.enabled?'yes':'no',[['yes','开启'],['no','关闭']])+'</td></tr>';
}
function editor(i,k){
 const opened=editing&&i===focusTeam&&k===slot?[...document.querySelectorAll('details.rules')].map(v=>v.open):[];
 if(!editing)draft=clone(match.config);
 selectPage(true);focusTeam=i;slot=k;
 const b=current(),stats=meta.stats;
 const roster=draft.teams.map((row,j)=>'<section class="'+tone(j)+'"><div class="between section"><h3>'+side(j)+'方阵容 · '+row.length+'/6</h3>'+btn('＋ 新增','add:'+j,row.length===6,'tiny')+'</div>'+row.map((p,x)=>btn(badge(p.name,32)+'<span>'+p.name+'<small>Lv.'+p.level+' · '+p.nature+'</small></span>'+(x===0?tag('首发'):' '),'edit:'+j+':'+x,false,'slot'+(i===j&&k===x?' chosen':''))).join('')+'</section>').join('');
 function filteredPetNames(currentName){
  return Object.keys(meta.builds).filter(n=>{
   if(n===currentName)return true;
   const info=meta.pets?.[n];
   if(metaCostFilter&&String(info?.cost||3)!==metaCostFilter)return false;
   if(metaSearch){
    const q=metaSearch.trim().toLowerCase();
    const text=(n+' '+(info?.types||[]).join(' ')).toLowerCase();
    if(!text.includes(q))return false;
   }
   return true;
  });
 }
 const moves=meta.presets[b.name],names=filteredPetNames(b.name);
 const talents=moves.talents||[];
 const activeTalent=talents.find(t=>t.id===(b.talent_id??talents[0]?.id))?.name||moves.talent;
 const talentSelector=talents.length>1?field('血脉选择',select('talent_id',String(b.talent_id??talents[0].id),talents.map(t=>[String(t.id),t.name]))):'';
 const pool=moves.pool||[];
 const activeMoves=b.skill_ids?.length===4&&pool.length?b.skill_ids.map(id=>pool.find(x=>x.sid===id)?.name||'').map((n,x)=>n||moves.moves[x]):moves.moves;
 const poolSelectors=pool.length>4?'<div class="grid">'+[0,1,2,3].map(idx=>{
  const curId=b.skill_ids?.[idx]??pool[idx]?.sid;
  return field('第 '+(idx+1)+' 招',select('skill_ids.'+idx,String(curId),pool.map(x=>[String(x.sid),x.name+' ('+x.element+'·'+x.category+')'])));
 }).join('')+'</div>':'';
 const nature=Object.entries(meta.nature).map(([n,[up,down]])=>[n,n+(up?' · +'+stats[up]+' −'+stats[down]:' · 无修正')]);
 const bonus=[0,10,20].map(n=>[n,'+'+n]);
 const row=draft.teams[i];
 $('main').innerHTML='<div class="heading"><div><h1>阵容配置</h1><span class="sub">从预设选择宠物，调整双方的测试面板。应用后从第 1 回合开始。</span></div><div class="line">'+btn('取消编辑','cancel')+btn(icon('play')+'应用并开局','apply',false,'primary')+'</div></div>'+
 '<div class="editor"><aside class="panel lists">'+roster+'<div class="info">每队 1–6 只，第一格首发。调整顺序会影响相邻队友类技能。</div></aside>'+
 '<div><div class="details panel '+tone(i)+'"><div class="between detailtop"><div class="identity">'+badge(b.name,44)+'<div><small>'+side(i)+'方 · 第 '+(k+1)+' 格</small><h2>'+b.name+'</h2></div></div><div class="line">'+btn('上移','move:-1',!k,'tiny')+btn('下移','move:1',k===row.length-1,'tiny')+btn('还原预设','restore',false,'tiny')+btn('移除','remove',row.length===1,'tiny')+'</div></div>'+
 '<div class="loadout"><b>'+(b.awake?activeTalent:'未觉醒')+'</b>　'+b.slots.map(x=>activeMoves[x]).map(n=>'<span title="'+(tips[n]||'')+'">'+n+'</span>').join('　')+'</div>'+
 '<div class="line" style="margin-top:10px"><select id="petCostFilter" aria-label="按费用筛选"><option value="">全部费用</option><option value="5">5 费</option><option value="4">4 费</option><option value="3">3 费</option><option value="2">2 费</option><option value="1">1 费</option></select><input id="petSearch" type="search" placeholder="搜索宠物名或属性…" value="'+esc(metaSearch)+'" style="flex:1"></div>'+
 '<div class="grid">'+field('宠物预设',select('name',b.name,names))+talentSelector+field('等级','<input value="100 级" readonly aria-label="固定满级">')+field('主属性',select('types.0',b.types[0],meta.types))+field('副属性',select('types.1',b.types[1]||'',[['','无'],...meta.types]))+
 field('性格',select('nature',b.nature,nature))+field('亲密度 · 满 100 生效',num('intimacy',b.intimacy,0,100))+
 field('亲密关系',select('bond',b.bond,Object.entries(meta.bonds).map(([name,arr])=>[name,name+(arr.length?' · '+arr.map(x=>stats[x]).join('+'):'')])))+
 '</div>'+poolSelectors+'<div class="section"><h3>亲密加点　<small id="bondTotal"></small></h3></div>'+
 '<div class="grid">'+stats.slice(0,5).map((n,x)=>field(n,select('bonus.'+x,b.bonus[x],bonus))).join('')+'</div>'+
 '<div class="between section"><h3>能力值　<small id="evTotal"></small></h3><div class="line">'+btn('满天赋','full',false,'tiny')+btn('清空努力值','clear',false,'tiny')+btn('满速输出','fast',false,'tiny')+'</div></div>'+
 '<div class="scroll"><table><thead><tr>'+['能力','种族值','天赋','努力值','守护兽','性格','亲密','背包','装备','战斗'].map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+stats.map((n,x)=>'<tr><td>'+n+'</td>'+['base','iv','ev','guardian'].map((key,y)=>key==='guardian'&&x===5?'<td title="守护兽不能增加速度">0（固定）</td>':'<td>'+num(key+'.'+x,b[key][x],y===0?1:0,[999,31,255,50][y])+'</td>').join('')+'<td id="f'+x+'"></td><td id="b'+x+'"></td><td id="p'+x+'"></td><td id="g'+x+'"></td><td><strong id="v'+x+'">—</strong></td></tr>').join('')+'</tbody></table></div>'+
 '<details class="rules" id="statusPanel"><summary>异常试算 · 12 种状态与互斥</summary><p class="sub">按「初始状态与强化」及当前属性试算。各行独立，仅检查属性免疫和个体免疫名单。下次结算按已有次数推算，未携带时按首次计算。睡眠中间解除率为自设值。</p><div class="scroll" id="statusRows"></div></details>'+
 '<details class="rules" id="stagePanel"><summary>强化试算 · 真实等级与计算等级</summary><p class="sub">使用初始等级、队伍锁强和初始强化修正。每列独立试算，倍率仅指等级对能力的修正。暴击单独计算，命中、闪避不套用攻防倍率。</p>'+
 field('升降级数',num('stageTest.amount',2,1,6))+'<div class="scroll" id="stageRows"></div></details>'+
 '<details class="rules" id="ppPanel"><summary>PP 试算 · 选招、删除与回复</summary><p class="sub">取「调换技能格与命中率」中的初始 PP。每列独立显示操作后的剩余值。双损假设已生效，诱导假设已成功。横线表示该操作不可用。仅考虑槽位封锁与保护，不计场地、控制和专属效果。</p>'+
 '<div class="grid">'+field('定额删 / 回 PP',num('ppTest.amount',2,0,65535))+field('比例删 %',num('ppTest.rate',50,0,100))+'</div><div class="scroll" id="ppRows"></div></details>'+
 '<details class="rules" id="hpPanel"><summary>精力试算 · 扣血与回复</summary><p class="sub" id="hpNote"></p><div class="grid">'+
 [['current','起始精力',-1],['amount','伤害或回复量',100],['shield','护盾',0],['cap','单段限伤',65535],['floor','锁血下限',0],['up','增疗 %',0],['down','减疗 %',0],['ceiling','回复上限 %',100]].map(([k,label,v])=>field(label,num('hpTest.'+k,v,k==='current'?-1:0,k==='ceiling'?100:65535))).join('')+
 '</div><div class="scroll" id="hpRows"></div></details>'+
 '<details class="rules" id="damagePanel"><summary>伤害试算 · 对方首发</summary><p id="damageNote" class="sub"></p><div id="damageRows" class="scroll"></div></details>'+
 '<details class="rules" id="typePanel"><summary>属性抗性 · 查看 21 系来袭倍率</summary><p class="sub">按当前宠物主副属性计算。仅对比基础倍率和星云，不计技能、血脉及其他减伤。</p><div id="typeRows" class="scroll"></div></details>'+
 '<details class="rules" id="panelSteps"><summary>查看六维计算明细</summary><div id="panelBreakdown" class="scroll"></div></details>'+
 '<div class="between section"><h3>装备加成　<small id="totals"></small></h3>'+btn('清空装备','nogear',false,'tiny')+'</div>'+
 '<div class="scroll"><table><thead><tr><th>槽位</th><th>装备与主属性</th><th>副属性 · 四选一</th><th>生效</th></tr></thead><tbody>'+b.gear.map(equipmentRow).join('')+'</tbody></table></div>'+
 '<div class="info" id="critPreview"></div>'+advanced(b,moves)+'<div id="invalid"></div><div class="info">战斗面板 = 背包 + 装备 + 守护兽 + 已启用的血脉加值。暴击率预览按初始强化等级计算，不含必暴和免暴。亲密度未满时不计亲密加成。</div></div>'+
 '<div class="panel setup line">'+field('随机种子',num('@seed',draft.seed,0,4294967295))+btn('随机','random',false,'tiny')+field('回合上限',num('@limit',draft.limit,1,1000))+'<small>同种子、同配置和同指令可重复测试</small></div></div></div>';
  document.querySelectorAll('details.rules').forEach((v,x)=>v.open=!!opened[x]);
 $('petCostFilter').value=metaCostFilter;
 $('petCostFilter').onchange=()=>{metaCostFilter=$('petCostFilter').value;editor(focusTeam,slot)};
 $('petSearch').oninput=()=>{metaSearch=$('petSearch').value;editor(focusTeam,slot)};
 preview();
}
async function preview(){
 let b=current(),id=++previewNo;
 const used=b.bonus.reduce((a,n)=>a+n,0);
 $('bondTotal').textContent='已分配 '+used+' / 50 · 每项上限 20'+(b.intimacy===100?'':' · 满 100 生效');
 b.bonus.forEach((value,i)=>{
  const el=document.querySelector('[data-field="bonus.'+i+'"]');
  for(const opt of el.options)opt.disabled=used-value+Number(opt.value)>50;
 });
 $('evTotal').textContent='努力值 '+b.ev.reduce((a,n)=>a+n,0)+' / 510';
 try{
  const worksheet={};
  for(const input of document.querySelectorAll('#hpPanel input')){
   const key=input.dataset.field.split('.')[1];
   if(key==='current'&&input.valueAsNumber===-1)continue;
   worksheet[key]=input.valueAsNumber;
  }
  const ppSheet=Object.fromEntries([...document.querySelectorAll('#ppPanel input')].map(el=>[el.dataset.field.split('.')[1],el.valueAsNumber]));
  const stageSheet={amount:document.querySelector('#stagePanel input').valueAsNumber,locks:draft.teams[focusTeam].flatMap(x=>x.initial.locks||[])};
  const fieldSheet=Object.fromEntries([...document.querySelectorAll('#fieldPanel [data-field^="fieldTest."]')].map(el=>[el.dataset.field.split('.')[1],el.type==='number'?el.valueAsNumber:el.value]));
  const guardSheet=Object.fromEntries([...document.querySelectorAll('#guardPanel [data-field^="guardTest."]')].map(el=>[el.dataset.field.split('.')[1],el.type==='number'?el.valueAsNumber:el.dataset.field==='guardTest.bypass'?el.value==='yes':el.value]));
  const specialSheet=Object.fromEntries([...document.querySelectorAll('#specialPanel [data-field^="specialTest."]')].map(el=>[el.dataset.field.split('.')[1],el.dataset.field==='specialTest.member'?Number(el.value):el.value==='yes']));
  specialSheet.bench=draft.teams[focusTeam].flatMap((x,k)=>k!==slot&&x.initial.hp!==0?[k]:[]);
  const r=await api('panel',{pet:b,specialSheet,guardSheet,fieldSheet,stageSheet,worksheet,ppSheet,foe:draft.teams[1-focusTeam][0],rules:draft.rules});
  if(!editing||id!==previewNo)return;
  $('invalid').textContent='';
  $('critPreview').textContent='暴击面板 '+(20+r.gear_crit)+' · 初始强化 '+b.initial.critical+' 级 · 对零抗暴 '+r.crit_zero+'%'+(r.crit_vs===undefined?'':' · 对方首发抗暴 '+r.foe_resist+' · 预计暴击率 '+r.crit_vs+'%');
  $('specialRows').innerHTML=r.specialError?esc(r.specialError):'<table><thead><tr>'+['格','技能','PP','诱导','作用目标','禁锢 / 限换'].map(t=>'<th>'+t+'</th>').join('')+'</tr></thead><tbody>'+
   r.special.rows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  $('specialChoice').textContent=r.specialError?'':r.special.choice;
  $('guardRows').innerHTML=r.guardError?esc(r.guardError):!r.guardRows.length?'当前精力为 0，无法受击。':
   '<table><thead><tr>'+['段','受伤比例后','段减后','盾吸收 / 余盾','盾后','限伤后','限伤来源','转移实扣','自身实扣','显示','回复','段末精力','保命效果','余甲 / 待回','剩余 PP'].map(t=>'<th>'+t+'</th>').join('')+'</tr></thead><tbody>'+
   r.guardRows.map(t=>'<tr>'+[t.index,t.scaled,t.after_block,t.absorbed+' / '+t.shield,t.after_shield,t.limited,t.cap_source||'—',t.transferred,t.hp_loss,
    t.display.length>1?t.display[0]+' × '+t.display.length:t.display[0],t.recovery+(t.converted||0),t.final,t.rescued?'整段免除':t.prevented?(t.floor?'锁血 '+t.floor:'保留 1'):'—',t.charges+' / '+t.pending,t.pp.join(' · ')].map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  $('fieldRows').innerHTML=r.fieldError?esc(r.fieldError):'<table><thead><tr><th>时点</th><th>甲方</th><th>乙方</th><th>类别</th><th>公共效果</th><th>单侧保留</th></tr></thead><tbody>'+
   r.fieldRows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  $('statusRows').innerHTML=r.statusError?esc(r.statusError):'<table><thead><tr><th>互斥组</th><th>异常</th><th>类别</th><th>已结算</th><th>上限</th><th>尝试施加</th><th>效果参考</th></tr></thead><tbody>'+
   r.statusRows.map(t=>'<tr>'+[t.group,t.name,t.category,t.count??'未携带',t.limit??'不限',t.result,t.note].map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  $('stageRows').innerHTML=r.stageError?esc(r.stageError):'<table><thead><tr><th>能力</th><th>真实等级</th><th>计算等级</th><th>倍率</th><th>提升</th><th>降低</th><th>重置</th><th>倒置</th></tr></thead><tbody>'+
   r.stageRows.map(t=>'<tr>'+[t.key,t.real,t.effective,t.factor,...t.changes.map(z=>z.reason==='已处理'?z.new:z.new+' · '+z.reason)].map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  $('ppRows').innerHTML=r.ppError?esc(r.ppError):'<table><thead><tr><th>技能</th><th>初始 / 上限</th><th>保护</th><th>主动</th><th>双损</th><th>诱导</th><th>定额删</th><th>定额回</th><th>按上限删</th><th>按剩余删</th></tr></thead><tbody>'+
   r.ppRows.map(t=>'<tr>'+[t.name+(t.sealed?'（封锁）':''),t.current+' / '+t.maximum,t.protection,t.normal,t.double,t.induced,t.delete,t.restore,t.by_max,t.by_left].map(v=>'<td>'+esc(v??'—')+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  $('hpNote').textContent='最大精力 '+r.values[0]+' · 起始填 -1 取满血，填 0 查看场下复活。各行独立计算，仅使用下方参数，不写入阵容。';
  $('hpRows').innerHTML=r.hpError?esc(r.hpError):'<table><thead><tr><th>情况</th><th>起始</th><th>净变化</th><th>结余</th><th>计算明细</th></tr></thead><tbody>'+
   r.hpRows.map(t=>'<tr>'+[t.source,t.before,t.actual>0?'+'+t.actual:t.actual,t.after,t.note].map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  const calc=r.damage;
  const span=a=>!a?'—':a[0]===a[1]?a[0]:a.join(' – ');
  $('damageNote').textContent=calc?'目标 · '+calc.target+'　按战斗面板和基础属性关系，威力波动 80–100%，暴伤 '+calc.factor+'%。只算单次理论值，附加固伤单列。忽略强化、场地、专属脚本和受伤结算。':'请先修正对方首发配置。';
  $('damageRows').innerHTML=calc?'<table><thead><tr><th>技能</th><th>类型</th><th>威力</th><th>攻 / 防</th><th>相克</th><th>基础值</th><th>常规</th><th>暴击</th><th>附加固伤</th></tr></thead><tbody>'+
   calc.rows.map(t=>'<tr>'+[t.name,t.kind?(t.kind+(t.hidden?'（隐藏）':t.forced?'（必暴）':t.kind.endsWith('固伤')?' '+t.roll+'%':'')):'无基础威力',t.power,t.kind?t.offense+' / '+t.defense:'—',t.kind?t.relation+' ×':'—',t.base??'—',t.forced?'—':span(t.ordinary),span(t.burst),t.power?t.extra:'—'].map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>':'';
  const ratios=['3','2','1','1/2','1/3'];
  const chips=(key,value)=>r.resistances.filter(t=>t[key]===value).map(t=>'<span class="typeChip" title="'+esc(t.steps[0].rule)+'">'+esc(t.element)+'</span>').join('')||'—';
  $('typeRows').innerHTML='<table><thead><tr><th>倍率</th><th>常规 · 来袭技能</th><th>星云 · 来袭技能</th></tr></thead><tbody>'+
   ratios.filter(v=>r.resistances.some(t=>t.multiplier===v||t.nebula===v)).map(v=>'<tr><td><b>'+v+' ×</b></td><td>'+chips('multiplier',v)+'</td><td>'+chips('nebula',v)+'</td></tr>').join('')+'</tbody></table>';
  const heads=['能力','努力折算','等级折算','固定项','关系','自选','性格','取整前','背包','装备','守护兽','血脉','战斗'];
  $('panelBreakdown').innerHTML='<table><thead><tr>'+heads.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+
   r.steps.map(t=>'<tr>'+[t.stat,t.effort,t.scaled/100,t.offset,t.relationship,t.assigned,t.factor+'%',t.numerator/t.denominator,t.bag,t.gear,t.guardian,t.blood,t.battle].map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+
   '</tbody></table><div class="info">等级折算 = (种族值 × 2 + 天赋 + 努力折算) × 等级 ÷ 100。加固定项、关系和自选后乘性格倍率，向下取整得到背包值。战斗值再加装备、守护兽和已启用的血脉。</div>';
  $('totals').textContent='命中 +'+r.hit+'　闪避 +'+r.dodge+'　暴击 +'+r.gear_crit+'　抗暴 +'+r.gear_anti_crit;
  for(let x=0;x<6;x++){
   $('f'+x).textContent=r.factors[x]+'%';$('b'+x).textContent='+'+r.bonus[x];$('p'+x).textContent=r.bag[x];$('g'+x).textContent='+'+r.gear[x];$('v'+x).textContent=r.values[x];
  }
 }catch(e){
  if(editing&&id===previewNo){
   $('specialRows').textContent='请先修正配置。';$('specialChoice').textContent='';$('guardRows').textContent='请先修正配置。';$('fieldRows').textContent='请检查场地和剩余回合，无场地填 0，其余填 1 至 999。';$('statusRows').textContent='请先修正配置。';$('stageRows').textContent='请先修正配置。';$('ppRows').textContent='请先修正配置。';$('hpRows').textContent='';$('hpNote').textContent='请先修正配置。';$('damageRows').textContent='';$('damageNote').textContent='请先修正输入。';$('typeRows').textContent='请先修正输入。';$('panelBreakdown').textContent='请先修正输入。';$('critPreview').textContent='';$('invalid').textContent=e.message;$('totals').textContent='';
   for(let x=0;x<6;x++)for(let k of 'fbpgv')$(k+x).textContent='—';
  }
 }
}
$('main').addEventListener('input',e=>{
 const node=e.target,key=node.dataset.field;
 if(!editing||!key)return;
 let b=current(),r=draft.teams[focusTeam];
 if(key.startsWith('skill_ids.')){
  const idx=+key.split('.')[1],pool=meta.presets[b.name].pool||[];
  const ids=(b.skill_ids?.length===4?b.skill_ids:pool.slice(0,4).map(x=>x.sid)).slice();
  const nextId=+node.value,oldId=ids[idx],swap=ids.indexOf(nextId);
  if(swap!==-1)ids[swap]=oldId;
  ids[idx]=nextId;
  b.skill_ids=ids;
  return editor(focusTeam,slot);
 }
 if(key==='talent_id'){b.talent_id=Number(node.value);return editor(focusTeam,slot)}
 if(key==='name'){r[slot]=clone(meta.builds[node.value]);return editor(focusTeam,slot)}
 if(key.startsWith('gear.')&&key.endsWith('.name')){
  const x=+key.split('.')[1],item=b.gear[x];
  if(node.value==='@old')return;
  b.gear[x]={id:0,name:node.value,enabled:true,sub:item.sub||'命中'};
  return editor(focusTeam,slot);
 }
 if(key.startsWith('specialTest.')||key.startsWith('guardTest.')||key.startsWith('fieldTest.')||key.startsWith('stageTest.')||key.startsWith('hpTest.')||key.startsWith('ppTest.'))return preview();
 if(ruleInput(key,node,b))return;
 let path=key.split('.'),last=path.pop(),obj=path.reduce((a,k)=>a[k],b);
 obj[last]=node.type==='number'?node.valueAsNumber:key.startsWith('bonus')?Number(node.value):node.value;
 if(key==='types.1'&&!node.value)b.types.pop();
 if(key==='nature'){
  document.querySelector('.slot.chosen small').textContent='Lv.'+b.level+' · '+b.nature;
 }
 if(key==='bond'||key.startsWith('bonus')){
  if(b.bond!=='友好'||b.bonus.some(n=>n>0)){b.intimacy=100;document.querySelector('[data-field="intimacy"]').value=100}
 }
 preview();
});
function cancel(){
 if(!editing)return;
 if(JSON.stringify(draft)!==JSON.stringify(match.config)&&!confirm('放弃本次未应用的配置更改？'))return;
 selectPage(false);draft=null;render();
}
async function act(raw){
 const [key,a,z]=raw.split(':'),i=Number(a),k=Number(z);
 if(busy)return;
 if(key==='edit')return editor(i,k);
 if(key==='addMark'||key==='removeMark'){
  const initial=current().initial;
  if(key==='addMark'){
   const name=$('markKey').value.trim(),amount=$('markAmount').valueAsNumber;
   if(!name||!Number.isInteger(amount)||amount<1||amount>65535)return toast('请输入印记名和 1 至 65535 的整数层数');
   (initial.marks??=[]).push({key:name,amount,scope:$('markScope').value});
  }else{
   initial.marks.splice(i,1);
   if(!initial.marks.length)delete initial.marks;
  }
  return editor(focusTeam,slot);
 }
 if(key==='pick'){
  lastStepFx=null;
  const feed=$('feed').scrollTop;picks[i]=z;render();$('feed').scrollTop=feed;return;
 }
 if(key==='step'&&(aiState.enabled?Boolean(picks[0]):picks.every(Boolean))&&match.state.outcome===null){
  if(match.cursor<match.steps.length&&!confirm('改招会替换后面的记录，继续结算？'))return;
  return change('step',aiState.enabled?[picks[0],'__ai__']:picks)
 }
 if(key==='seek')return change('seek',i);
 if(key==='undo'){
  let to=match.cursor-1;
  if(to>0&&match.steps[to].phase==='补位')to--;
  return change('seek',Math.max(0,to));
 }
 if(key==='reset'&&confirm('用当前阵容和种子重开？本局历史将清空。'))return change('start',match.config);
 if(key==='events')return modal('<h2>回合事件</h2><pre>'+esc(JSON.stringify(match.steps[i],null,2))+'</pre>');
 if(key==='inspect'){
  const t=match.state.battle.teams[i],x=t.active,p=match.spec[i][x],u=t.members[x],m=match.state.memory[i][x];
  return modal('<h2>'+p.name+' · '+p.talent+'</h2><p>'+labels(m,u,i).map(esc).join('　')+'</p><p>'+p.skills.map((s,y)=>s.name+' · '+s.element+'系 · 基础先手 '+s.priority+' · 当前 '+match.state.priority[i][y]+'<br><small>'+tips[s.name]+'</small><br>').join('<br>')+'</p><h3>详细状态与计时</h3><pre>'+esc(JSON.stringify({个体:u,血脉:m,基础:match.spec[i],全队:t.members,技能PP:match.state.pp[i],标记:match.state.battle.marks},null,2))+'</pre>');
 }
 if(!editing)return;
 let b=current(),row=draft.teams[focusTeam];
 if(key==='advanced')return advancedDialog(b);
 if(key==='cancel')return cancel();
 if(key==='apply'){
  if(match.steps.length&&!confirm('应用新配置会开始新对战并替换当前历史，是否继续？'))return;
  for(const [j,team] of draft.teams.entries())for(const [x,obj] of team.entries()){
   try{await api('preview',obj)}catch(e){editor(j,x);return toast(e.message)}
  }
  return change('start',draft)
 }
 if(key==='add'){
  const t=draft.teams[i],v=Object.keys(meta.builds).find(n=>!t.some(p=>p.name===n))||b.name;
  t.push(clone(meta.builds[v]));return editor(i,t.length-1);
 }
 if(key==='remove'){row.splice(slot,1);slot=Math.min(row.length-1,slot)}
 if(key==='move'){[row[slot],row[slot+i]]=[row[slot+i],row[slot]];slot+=i}
 if(key==='restore')row[slot]=clone(meta.builds[b.name]);
 if(key==='full')b.iv.fill(31);
 if(key==='clear')b.ev.fill(0);
 if(key==='fast'){b.ev.fill(0);b.ev[b.base[1]>b.base[3]?1:3]=252;b.ev[5]=252;b.ev[0]=6}
 if(key==='nogear')b.gear=clone(meta.builds[b.name].gear);
 if(key==='random')draft.seed=crypto.getRandomValues(new Uint32Array(1))[0];
 editor(focusTeam,slot);
}
$('main').onclick=e=>{const b=e.target.closest('button[data-action]');if(b&&!b.disabled)act(b.dataset.action)};
$('setupPage').onclick=()=>{if(!editing&&match)editor(0,0)};
$('battlePage').onclick=cancel;
$('save').onclick=async()=>{
 try{
  const a=document.createElement('a'),data=await api('export');
  a.download='RocoLab-'+match.config.seed+'-T'+match.state.turn+'.json';
  a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
 }catch(e){toast(e.message)}
};
$('load').onclick=()=>$('file').click();
$('file').onchange=async e=>{
 const f=e.target.files[0];if(!f)return;e.target.value='';
 try{
  if(f.size>2000000)throw Error('存档不能大于 2 MB');
  const data=JSON.parse(await f.text());
  if(['D2.7','D2.8','D2.9','D2.10','D2.11','D2.11.1','D2.11.2','D2.12','D2.13','D2.14','D2.15','D2.16','D2.16.1','D2.17','D2.18','D2.19','D2.20','D2.21','D2.22'].includes(data.version)){
   if(confirm('旧阵容统一为 100 级，守护兽速度加成归零。'+(['D2.13','D2.14','D2.15','D2.16','D2.16.1','D2.17','D2.18','D2.19','D2.20','D2.21','D2.22'].includes(data.version)?'仅迁移阵容和规则，重新开局并替换当前历史。':'仅迁移阵容，采用新版暴击规则，移除旧速度自选。继续会替换当前历史。'))){
    data.config=await api('migrate-panel',data.config);
    if(!['D2.13','D2.14','D2.15','D2.16','D2.16.1','D2.17','D2.18','D2.19','D2.20','D2.21','D2.22'].includes(data.version))delete data.config.rules?.crit;
    for(const row of data.config.teams)for(const pet of row)for(const s of pet.profiles||[])delete s.crit_rate;
    await change('start',data.config);
   }
   return;
  }
  if(confirm('导入后会替换当前对局，继续？'))await change('load',data)
 }catch(e){toast(e.message)}
};
$('help').onclick=()=>modal('<h2>使用说明</h2><p>配置双方各 1–6 只宠物，第一格首发。当前支持 6 只三费宠物的四招预设，可调整技能格顺序。选择亲密关系或自选加成会自动填满亲密度。</p><p>点击双方技能或场下宠物，按 Enter 结算。阵亡时先选择替补；受限制时随机补位。追击由内核自动处理。</p><p>回退可恢复随机状态。点击时间轴查看历史回合，之后重新选招会覆盖原后续回合。导出存档可保留分支。</p><p>本机自动保存最近对局。饰品、防具、武器各选一件，每件选一项副属性，面板显示强化后的能力。命中暂用民间公式，共用基础暴击率默认 6.094%，抗暴只抵消装备暴击。睡眠中途解除概率默认设为 0。高级效果可编辑 JSON。规则开发版未进行对战验证。</p>');
document.onkeydown=e=>{
 if(editing||!match||$('modal').open||e.repeat||e.target.closest('input,select,button'))return;
 if(e.key==='Enter')act('step');
 if(e.ctrlKey&&e.key==='z')act('undo');
};
$('fxToggle').onclick=()=>{
 fxEnabled=!fxEnabled;
 $('fxToggle').textContent=fxEnabled?'演出: 开':'演出: 极速';
};
function moveSkillTip(e){
 const tip=$('skillTip');if(tip.hidden)return;
 const pad=14,w=tip.offsetWidth||270,h=tip.offsetHeight||140;
 const x=Math.min(window.innerWidth-w-pad,e.clientX+16);
 const y=Math.min(window.innerHeight-h-pad,e.clientY+16);
 tip.style.left=Math.max(pad,x)+'px';tip.style.top=Math.max(pad,y)+'px';
}
$('main').addEventListener('pointerover',e=>{
 if(editing||!match)return;
 const b=e.target.closest('button[data-tip-side]');
 if(!b)return;
 const i=+b.dataset.tipSide,x=+b.dataset.tipIdx;
 const st=match.state,k=st.battle.teams[i].active,s=match.spec[i][k].skills[x],mem=st.memory[i][k];
 const pp=st.pp[i][k][x],prio=st.priority[i][x];
 const tip=$('skillTip');
 tip.innerHTML='<div class="skill-tip-head"><strong>'+esc(s.name)+'</strong>'+typePill(s.element)+'</div>'+
  '<div class="skill-tip-grid"><span>类别：'+esc(s.category)+'</span><span>威力：'+(s.power||'—')+'</span>'+
  '<span>先手：'+prio+'（基础 '+s.priority+'）</span><span>PP：'+pp+' / '+s.pp+'</span>'+
  '<span>命中：'+(s.sure?'必中':s.base_accuracy+'%')+'</span><span>'+(mem.blind?.[x]?'致盲：'+mem.blind[x]+' 回合':'状态：正常')+'</span></div>'+
  '<p class="skill-tip-desc">'+esc(tips[s.name]||'')+'</p>';
 tip.hidden=false;moveSkillTip(e);
});
$('main').addEventListener('pointermove',moveSkillTip);
$('main').addEventListener('pointerout',e=>{
 const b=e.target.closest('button[data-tip-side]');
 if(b&&!b.contains(e.relatedTarget))$('skillTip').hidden=true;
});
document.addEventListener('error',e=>{if(e.target&&e.target.tagName==='IMG')e.target.style.display='none'},true);
for(let [id,name] of Object.entries({save:'save',load:'load',battlePage:'swords',setupPage:'settings'}))$(id).insertAdjacentHTML('afterbegin',icon(name));
api('init').then(v=>{meta=v;if(v.ai)syncAiUi(v.ai);if(typeof syncMetaAssets==='function')syncMetaAssets(v);if(v.tips)Object.assign(tips,v.tips);showMatch(v.current);if(v.warning)toast(v.warning)}).catch(e=>$('main').textContent=e.message);
$('aiMirrorBtn').onclick=()=>{if(!busy)change('ai-mirror-start',{})};
$('aiToggleBtn').onclick=async()=>{if(busy||!aiState.available)return;try{syncAiUi(await api('ai-toggle',{enabled:!aiState.enabled}));showMatch({state:match.state,spec:match.spec,steps:match.steps,cursor:match.cursor,config:match.config,ai:aiState})}catch(e){toast(e.message)}};
let moyuTargetSide=0;
$('importMoyuBtn').onclick=()=>{
 if(busy)return;
 modal('<h2>导入摸鱼录像阵容</h2><p>选择你的摸鱼录像 <code>.zip</code> 或 <code>.evidence.json</code>，自动还原 6 宠真实面板、努力值、性格与配招：</p><div class="line" style="gap:8px;margin:12px 0"><button class="primary" type="button" id="moyuSide0">导入到甲方（我方）</button><button type="button" id="moyuSide1">导入到乙方</button><button type="button" id="moyuSideBoth">导入为双方镜像</button></div>');
 for(const [bid,sd] of [['moyuSide0',0],['moyuSide1',1],['moyuSideBoth','both']]){
  $(bid).onclick=()=>{moyuTargetSide=sd;$('modal').close();$('moyuFile').click()};
 }
};
$('moyuFile').onchange=async e=>{
 const f=e.target.files[0];e.target.value='';
 if(!f||busy)return;
 busy=true;
 try{
  const buf=await f.arrayBuffer();
  const bytes=new Uint8Array(buf);
  let bin='';for(let i=0;i<bytes.length;i+=8192)bin+=String.fromCharCode(...bytes.subarray(i,i+8192));
  const res=await api('import-moyu-team',{filename:f.name,data_b64:btoa(bin),side:moyuTargetSide});
  showMatch(res);
  if(res.imported?.pets)toast('已导入: '+res.imported.pets.join(' / '));
 }catch(err){toast(err.message)}finally{busy=false}
};
setInterval(()=>api('ping').catch(()=>toast('本地服务中断，请重新启动工作台')),20000);


const tips={
'魔能初现':'净化并回复一半最大精力，召唤乐园，获得异常免疫与固伤减免。',
'缚影漩涡':'迷惑并删除最近技能 PP。对手有正面强化时提升威力并尝试重置强化。',
'魇梦哀歌':'敌方全技能减 PP，恢复自身其他技能 PP。相邻队友的负面强化会改变后续效果。',
'内讧':'敌方全队每级正面强化增加 50 威力，最多增加 320。',
'云腴显露':'净化并回复一半最大精力，召唤阴雨并获得限伤。灵能增强保护效果。',
'碧云引风':'提升自身物攻，按灵能追加固伤。对手有空 PP 技能时尝试驱逐。',
'甘茗涤虑':'威力吸血并删除敌方 PP，提升下次变化技能先手。',
'恩怨':'先手按敌方当前精力、后手按己方已损精力追加固伤。',
'雕龙入画魂':'消耗本技能全部 PP 释放储能，回复队友精力，按储能量追加 PP 回复。',
'丹青描风骨':'净化回血，6 回合免疫异常；按着色数量格挡伤害。',
'砚海渡云笺':'储能提升威力，攻击新目标时全队回血，按着色数量波及。',
'毫素展松风':'场上有空 PP 技能时必中并召唤陨石。删除最近技能 PP 并重置正面强化。',
'屏障缔造':'净化并回复 60% 最大精力，召唤铁壁环境，减少威力伤害。',
'力场庇护':'净化回血并提高火力上限，首回合免疫后手固伤，降低对方回复。',
'能源倾泻':'消耗护盾，恐惧对手，按护盾和强化追加固伤。火力提升先手。',
'格式化进程':'火力提高物攻和删 PP 量，后手追加固伤。火力达到 6 时必中。',
'唤魂龙谕':'净化恢复，叠加龙魂并召唤龙阵，首回合闪避后手。',
'衔烛移星':'先手必中，诅咒并删 PP，自身精力较低时获得护盾。',
'踏绛龙行':'删 PP 并回复其他专属技能，根据受伤情况增威，强化分支取决于自身状态。',
'苍龙追月':'威力伤害前强化 1 级物攻和速度。',
'电浆雨':'连续两回合。净化异常，首回合回血删 PP，次回合清理场地。',
'铦钢刃':'连续两回合。恐惧并致盲对手本回合技能，强化物攻和速度。无场地时必中。',
'融毁光':'连续两回合。首回合对不免疫迷惑的对手改为 999 固伤，无场地时必中。',
'电磁涡轮':'先手倒置后手治疗，后手必中。尝试召唤铁壁环境。'
};
