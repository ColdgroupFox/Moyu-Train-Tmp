function advanced(b,moves){
 const r=draft.rules,a=b.initial;
 const group=(name,body)=>'<details class="rules"><summary>'+name+'</summary>'+body+'</details>';
 const grid=items=>'<div class="grid">'+items.join('')+'</div>';
 const toggle=(key,v)=>select(key,v?'yes':'no',[['yes','开启'],['no','关闭']]);
 const statusGroups=[['恐惧','睡眠','冰冻','麻醉','迷惑','烧伤','混乱'],['中毒','剧毒','寄生','诅咒'],['束缚']];
 const statuses=statusGroups.map((group,i)=>{
   const now=group.find(x=>x in a.ticks)||'';
   return field('异常 '+(i+1),select('status.'+i,now,[['','无'],...group]))+
     (now?field(now+'已结算次数',num('initial.ticks.'+now,a.ticks[now],0,999)):'');
 });
 const advancedState=grid([
   field('开局精力',num('initial.hp',a.hp,-1,65535)),
   field('开局护盾',num('initial.shield',a.shield,-1,65535)),
   field('入场盾',num('entry_shield',b.entry_shield,0,65535)),
   ...('睡眠' in a.ticks?[field('沉睡标记',toggle('initial.deep_sleep',a.deep_sleep))]:[]),
   field('异常伤害转等量回复',toggle('guard.status_convert',a.defence?.status_convert)),
   ...Object.keys(a.stages).map(key=>field(key+'等级',num('initial.stages.'+key,a.stages[key],-6,6))),
   field('暴击等级',num('initial.critical',a.critical,0,2)),...statuses,
   field('禁锢回合',num('initial.confined',a.confined||0)),
   field('限换回合',num('initial.restricted',a.restricted||0)),
   field('下只入场异常',select('initial.next',a.next||'',[['','无'],...statusGroups.flat()]))
 ]);
 const slots=b.slots.map((x,j)=>'<tr><td>'+select('slots.'+j,x,moves.moves.map((v,k)=>[k,v]))+'</td><td>'+
   num('accuracy.'+x,b.accuracy[x],0,500)+'</td><td>'+num('initial.pp.'+j,a.pp[j],-1,999)+'</td><td>'+num('initial.blind.'+j,a.blind[j])+'</td></tr>').join('');
 const comboRows=b.slots.map(x=>{
  const spec=moves.settings[x],o=b.profiles[x],path='profile.'+x+'.';
  const options=meta.patterns.map((label,k)=>[k,k?k+' · '+label:'预设']);
  return '<tr><td>'+esc(moves.moves[x])+(spec.pending?' <small>目标待核</small>':'')+'</td><td>'+
   select(path+'target',o.target??'',[['','预设 · '+spec.target],'自身','对方','全场'])+'</td><td>'+
   select(path+'sure',o.sure===undefined?'':String(o.sure),[['','预设 · '+(spec.sure?'必中':'非必中')],['true','必中'],['false','非必中']])+'</td><td>'+
   num(path+'repeats',o.repeats??spec.repeats,0,255)+'</td><td>'+select(path+'combo',o.combo??0,options)+'</td></tr>';
 }).join('');
 const damageRows=b.slots.map(x=>{
  const spec=moves.settings[x],o=b.profiles[x],path='profile.'+x+'.';
  const yesNo=(k,yes,no,base)=>select(path+k,o[k]===undefined?'':String(o[k]),[['','预设 · '+(base?yes:no)],['true',yes],['false',no]]);
  return '<tr><td>'+esc(moves.moves[x])+'</td><td>'+
    select(path+'category',o.category??'',[['','预设 · '+spec.category],'物理','魔法','变化'])+'</td><td>'+
    num(path+'power',o.power??spec.power,0,65535)+'</td><td>'+yesNo('magic','魔攻','物攻',spec.magic)+'</td><td>'+
    yesNo('hide_numbers','隐藏','显示',false)+'</td><td>'+
    yesNo('force_crit','必暴','常规',false)+'</td><td>'+yesNo('fixed_formula','公式固伤','威力',false)+'</td><td>'+yesNo('early_force','普通强克','常规',false)+'</td><td>'+num(path+'fixed_roll',o.fixed_roll??100,80,100)+'</td></tr>';
 }).join('');
 const sides=r.sides||[0,1].map(()=>({name:r.field,turns:r.rounds}));
 const choices=[['','无'],...meta.fields];
 const terrain='<details class="rules" id="fieldPanel"><summary>场地配置与试算 · 天气、环境和锁定</summary>'+
 '<p class="sub">统一设置会同步两侧。单独修改甲方或乙方可配置不对称场地。</p>'+
 grid([field('统一设置',select('@rules.field',r.sides?'@split':r.field,r.sides?[['@split','分别设置'],...choices]:choices)),
 field('统一回合',num('@rules.rounds',r.rounds,0,999).replace('<input',r.sides?'<input disabled':'<input')),
 ...sides.flatMap((x,i)=>[field(side(i)+'方开局场地',select('ground.'+i+'.name',x.name||'',choices)),
 field(side(i)+'方剩余回合',num('ground.'+i+'.turns',x.turns||0,0,999))])])+
 '<p class="sub">以下仅试算，不写入阵容。召唤失败仍独立计算即时调整。回合末修正对双方生效，锁定仅自然倒计时。下轮排序的 1 表示到期残留，不会额外生效一回合。</p>'+
 grid([field('试召唤',select('fieldTest.name','阴雨',meta.fields)),field('基础回合',num('fieldTest.rounds',5,1,999)),
 field('作用侧',select('fieldTest.scope','双方',['双方','甲方','乙方'])),
 ...[['cast','召唤增减'],['now','即时增减'],['end','回合末额外增减']].map(([k,t])=>field(t,num('fieldTest.'+k,0,-999,999)))])+
 '<div id="fieldRows" class="scroll"></div></details>';
 const d=a.defence||{};
 const guard='<details class="rules" id="guardPanel"><summary>防护配置与试算 · 连续受击</summary>'+
 '<p class="sub">上半区随当前宠物保存。开局精力和护盾在「初始状态与强化」设置。受伤比例填 100 表示全额，限伤填 −1 表示关闭，填 0 表示上限为零。</p>'+
 grid([...[['percent','受伤比例 %',100],['block','每段定额减伤',0],['cap','常驻限伤',-1],['first_cap','每回合一次限伤',-1],
 ['floor','常驻锁血下限',0],['charges','复活甲次数',0],['hp','触发后回复精力',0],['pp','触发后扣剩余 PP %',0,100]]
 .map(([k,label,v,max])=>field(label,num('guard.'+k,d[k]??v,v===-1?-1:0,max??65535))),
 field('待回复期间',select('guard.mode',d.mode||'持续',['持续','单次','排队'])),
 field('致命时整段免除',toggle('guard.block_lethal',d.block_lethal)),
 field('立即结算回复',toggle('guard.immediate',d.immediate)),
 field('转移到队伍格',select('guard.transfer',d.transfer??-1,[[-1,'关闭'],...[0,1,2,3,4,5].map(k=>[k,'第 '+(k+1)+' 格'])]))])+
 '<p class="sub">下半区只试算同一回合内连续的独立伤害段。每段先合并威力和固伤，再扣一次盾、限伤和锁血。显示拆分仅改变数字。转移目标用下方模拟精力，0 表示无存活目标。实际转移只对指定格的存活替补生效。忽略专属被动、场地、队友联动与标记。</p>'+
 grid([field('每段威力输出',num('guardTest.power',300,0,65535)),field('每段固伤输出',num('guardTest.fixed',0,0,65535)),
 field('独立伤害段数',num('guardTest.count',3,1,8)),field('每段显示数字个数',num('guardTest.parts',1,1,255)),
 field('伤害来源',select('guardTest.source','敌方',['敌方','环境'])),field('穿透护盾',toggle('guardTest.bypass',false)),
 field('转移目标精力',num('guardTest.mate',400,0,65535))])+
 '<div id="guardRows" class="scroll"></div></details>';
 const special='<details class="rules" id="specialPanel"><summary>通用效果 · 反弹、诱导与驱逐试算</summary>'+
 '<p class="sub">先后手、反弹、混乱只用于试算。表中显示基础目标，诱导只查技能、开局 PP 与封锁。最后一列按技能附带对敌禁锢或限换计算。</p>'+
 grid([field('我方后手',toggle('specialTest.later',true)),field('对方反弹',toggle('specialTest.reflect',true)),
 field('我方混乱改向',toggle('specialTest.confused',false))])+
 '<div id="specialRows" class="scroll"></div><p class="sub">把当前宠物视为场上宠物，使用本队其余成员的开局精力检查驱逐。此处不随机抽取替补。</p>'+
 grid([field('试算防踢',toggle('specialTest.immune',a.expel_immune)),
 field('试算换入格',select('specialTest.member',-1,[[-1,'随机'],...draft.teams[focusTeam].map((p,k)=>[k,(k+1)+' · '+p.name])]))])+
 '<p id="specialChoice"></p><p class="sub">开局印记随宠物配置保存，可在高级效果中编辑 initial.marks。开局防踢仅读取首发配置。</p>'+
 grid([field('开局防踢',toggle('initial.expel_immune',a.expel_immune))])+
 '<div id="markList">'+(a.marks||[]).map((x,k)=>'<div class="line">'+esc(x.key)+' × '+esc(x.amount??1)+' · '+esc(x.scope||'个体')+' '+btn('移除','removeMark:'+k,false,'tiny')+'</div>').join('')+'</div>'+
 '<div class="grid">'+field('印记名','<input id="markKey" maxlength="32" placeholder="输入印记名">')+
 field('层数','<input type="number" id="markAmount" value="1" min="1" max="65535">')+
 field('归属','<select id="markScope"><option>个体</option><option>队伍</option><option>同编号</option></select>')+
 btn('添加开局印记','addMark',false,'tiny')+'</div></details>';
 const matchRules=grid([
  field('双亡先补位',select('@rules.order',r.order[0],[[0,'甲方'],[1,'乙方']])),
  field('允许逃跑',toggle('@rules.escape',r.escape)),
  field('基础暴击率 %',num('@rules.crit',r.crit,0,100).replace('step="1"','step="any"')),
  field('每点暴击增加的百分点',num('@rules.crit_step',r.crit_step,0,100).replace('step="1"','step="any"')),
  ...r.crit_grades.map((n,k)=>field('暴击 '+(k+1)+' 级概率倍率 %',num('@rules.crit_grades.'+k,n,0,1000))),
  field('暴击倍率增量 %',num('@rules.crit_bonus',r.crit_bonus,-200,999)),
  ...r.wake.slice(0,2).map((n,k)=>field('睡眠第 '+(k+2)+' 次解除 %',num('@rules.wake.'+k,n,0,100)))
 ]);
 return terrain+guard+special+group('初始状态与强化','<p class="sub">精力和护盾填 −1 沿用入场值。首发精力至少为 1。禁锢、限换与下只入场异常仅首发有效。异常伤害转回复默认关闭，开启后按异常理论伤害直接回复，不改变对侧诅咒代价。</p>'+advancedState)+
 group('调换技能格与命中率','<p class="sub">调整技能会交换槽位。PP 填 −1 为满值。必中技能忽略基础命中率。</p><div class="scroll"><table><tr><th>技能</th><th>基础命中 %</th><th>初始 PP</th><th>致盲次数</th></tr>'+slots+'</table></div>')+
 group('技能目标与多回合命中','<p class="sub">目标影响致盲、混乱和风林火山。额外次数不含首击，填 0 关闭追击。模式编号对应教材第 107 页，非必中技能才会进行概率判定。</p><div class="scroll"><table><tr><th>技能</th><th>作用目标</th><th>固有命中</th><th>额外次数</th><th>连击模式</th></tr>'+comboRows+'</table></div>')+
 group('技能类别与伤害计算','<p class="sub">类别用于被动判定。威力与攻防类型分别设置，专属效果仍可修改威力。普通威力技能共用基础暴击率。必暴优先于概率免暴。公式固伤取固定波动（80–100%，默认 100%），忽略克制、暴击和威力专用攻防比例。</p><div class="scroll"><table><tr><th>技能</th><th>类别</th><th>面板威力</th><th>攻击类型</th><th>伤害数字</th><th>必暴</th><th>伤害类型</th><th>星云前强克</th><th>固伤波动 %</th></tr>'+damageRows+'</table></div>')+
 group('血脉与装备效果',grid([field('觉醒血脉',toggle('awake',b.awake)),field('暴击倍率增量 %',num('crit_bonus',b.crit_bonus,-200,999)),...meta.stats.map((v,x)=>field('血脉加'+v,num('blood.'+x,b.blood[x]))),...b.gear.map((v,x)=>field('装备 '+(x+1)+' 编号',num('gear.'+x+'.id',v.id,0,999999)))]))+
 group('双方共用规则与概率','<p class="sub">基础暴击率已经包含初始 20 点。装备暴击扣除对方抗暴，最低 0 点，再应用等级倍率。睡眠第 2、3 次解除率暂设为 0%，可手动调整。第 4 次必解除。</p>'+matchRules)+
 group('高级效果配置','<p class="sub">按战斗机制审阅稿第 11 节填写规则、药剂、受击与技能附加效果。技能参数使用预设原顺序。</p>'+btn('编辑 JSON','advanced',false,'tiny'));
}
function ruleInput(key,node,b){
 if(key.startsWith('guard.')){
  const k=key.split('.')[1],d=b.initial.defence??={};
  const val=node.type==='number'?node.valueAsNumber:k==='transfer'?Number(node.value):k==='mode'?node.value:node.value==='yes';
  if(val===-1&&['transfer','cap','first_cap'].includes(k))delete d[k];else d[k]=val;
  preview();return true;
 }
 if(key.startsWith('ground.')||key==='@rules.field'||key==='@rules.rounds'){
  const r=draft.rules;
  if(key.startsWith('ground.')){
   const [,i,k]=key.split('.');
   r.sides??=[0,1].map(()=>({name:r.field,turns:r.rounds}));
   const x=r.sides[i];
   if(k==='name'){x.name=node.value;x.turns=x.name?x.turns||5:0}
   else x.turns=node.valueAsNumber;
   r.field='';r.rounds=0;
   const common=document.querySelector('[data-field="@rules.field"]');
   if(!common.querySelector('option[value="@split"]'))common.add(new Option('分别设置','@split'),0);
   common.value='@split';
  }else{
   if(node.value==='@split')return true;
   delete r.sides;
   if(key==='@rules.field'){r.field=node.value;r.rounds=r.field?r.rounds||5:0}
   else r.rounds=node.valueAsNumber;
   document.querySelector('[data-field="@rules.field"] option[value="@split"]')?.remove();
  }
  const commonTurns=document.querySelector('[data-field="@rules.rounds"]');
  commonTurns.disabled=!!r.sides;commonTurns.value=r.rounds;
  for(const i of [0,1]){
   const x=r.sides?.[i]||{name:r.field,turns:r.rounds};
   for(const k of ['name','turns']){
    const el=document.querySelector('[data-field="ground.'+i+'.'+k+'"]');
    if(el!==node)el.value=x[k]??(k==='name'?'':0);
   }
  }
  preview();return true;
 }
 if(key.startsWith('profile.')){
  const [,n,k]=key.split('.'),o=b.profiles[+n];
  if(node.value==='')delete o[k];
  else o[k]=['sure','magic','hide_numbers','force_crit','fixed_formula','early_force'].includes(k)?node.value==='true':['target','category'].includes(k)?node.value:Number(node.value);
  preview();return true;
 }
 if(key.startsWith('status.')){
  const old=node.querySelector('option[selected]')?.value;
  if(old)delete b.initial.ticks[old];
  if(old==='睡眠'&&node.value!=='睡眠')b.initial.deep_sleep=false;
  if(node.value)b.initial.ticks[node.value]=0;
  editor(focusTeam,slot);return true;
 }
 if(key.startsWith('slots.')){
  const x=+key.split('.')[1],y=b.slots.indexOf(+node.value);
  for(const row of [b.slots,b.initial.pp,b.initial.blind])[row[x],row[y]]=[row[y],row[x]];
  editor(focusTeam,slot);return true;
 }
 if(key[0]!=='@'&&!['yes','no'].includes(node.value))return false;
 if(key[0]!=='@'&&node.type!=='select-one')return false;
 const path=key.replace(/^@/,'').split('.'),last=path.pop(),obj=path.reduce((a,k)=>a[k],key[0]==='@'?draft:b);
 obj[last]=node.type==='number'?node.valueAsNumber:node.value==='yes'?true:node.value==='no'?false:node.value;
 if(key==='@rules.order')obj.order=+node.value?[1,0]:[0,1];
 if(key==="awake"){editor(focusTeam,slot);return true}
 preview();return true;
}
function advancedDialog(b){
 const data={rules:draft.rules,initial:b.initial,profiles:b.profiles};
 const templates=[
  {op:'标记',target:'自身',key:'原印',amount:1,stack_limit:5,scope:'个体'},
  {op:'驱逐',target:'对方',immediate:true},
  {op:'免驱',target:'自身',duration:2},
  {op:'禁锢',target:'对方',amount:2},
  {op:'限换',target:'对方',amount:4},
  {op:'诱导',target:'对方',amount:2},
  {op:'段减',amount:80,uses:2,duration:3},
  {op:'限伤',amount:100,uses:1,duration:2,target:'自身'},
  {op:'锁血',amount:1,uses:1,duration:1},
  {op:'清除护盾',target:'对方',when:'前置'},
  {op:'召唤天气',key:'阴雨',amount:5},
  {op:'召唤环境',key:'乐园',amount:4},
  {op:'屏蔽天气',amount:2},
  {op:'缩短场效',key:'天气',amount:2},
  {op:'召唤延长',key:'天气',amount:2,duration:3,when:'前置'},
  {op:'召唤缩短',key:'环境',amount:2,duration:3,target:'对方'},
  {op:'结算延长',key:'天气',amount:2,duration:1},
  {op:'结算缩短',key:'环境',amount:2,duration:1},
  {op:'修改属性',key:'火',scope:'技能',when:'前置',duration:1},
  {op:'提升速度',amount:100,duration:5},
  {op:'跟随回血',amount:50,duration:3},
  {op:'比例删',basis:'剩余PP',amount:50,all_slots:true},
  {op:'化奶',slot:0,amount:3},
  {op:'限伤转怒',key:'怒气',amount:100,duration:3},
  {op:'异常反弹',key:'全部',duration:2},
  {op:'锁强',key:'全部',target:'全场',duration:3},
  {op:'重置',key:'全部',direction:'正向',target:'对方'},
  {op:'无视强化',key:'防御',direction:'正向',target:'对方',when:'前置',duration:1}
 ];
 const offset=templates.length,labels=templates.map(t=>t.op);
 for(const r of meta.examples){templates.push(r.effect);labels.push(r.num+' '+r.name+' · '+r.area)}
 modal('<h2>高级效果配置</h2><div class="line"><select id="fxSlot" aria-label="原技能序号">'+b.profiles.map((_,i)=>'<option value="'+i+'">原技能 '+(i+1)+'</option>').join('')+'</select><select id="fxType" aria-label="效果模板">'+templates.map((x,i)=>'<option value="'+i+'">'+labels[i]+'</option>').join('')+'</select><button id="addFx">追加效果</button></div><small id="fxHint">示例数值可改。格号从 0 起。被动模板写入宠物初始配置。</small><textarea id="ruleJson" spellcheck="false">'+esc(JSON.stringify(data,null,2))+'</textarea><div class="line"><button id="applyJson">检查并写入草稿</button><small id="ruleErr"></small></div>');
 const selected=()=>meta.examples[+$('fxType').value-offset];
 $('fxType').onchange=()=>{
  $('fxHint').textContent=selected()?.note||'示例数值可改。格号从 0 起。';
  $('fxSlot').disabled=selected()?.area==='被动';
 };
 $('addFx').onclick=()=>{
  try{
   const el=$('ruleJson'),obj=JSON.parse(el.value),fx=templates[+$('fxType').value];
   if(selected()?.area==='被动')(obj.initial.passives??=[]).push(fx);
   else (obj.profiles[+$('fxSlot').value].effects??=[]).push(fx);
   el.value=JSON.stringify(obj,null,2);
   const end=el.value.lastIndexOf('"op": "'+fx.op+'"');
   el.focus();el.setSelectionRange(end,end+fx.op.length+8);
   $('ruleErr').textContent='已追加 '+fx.op+'，检查后写入草稿';
  }catch(e){$('ruleErr').textContent=e.message}
 };
 $('applyJson').onclick=async()=>{
  try{
   const obj=JSON.parse($('ruleJson').value),copy=clone(draft);
   copy.rules=obj.rules;
   Object.assign(copy.teams[focusTeam][slot],{initial:obj.initial,profiles:obj.profiles});
   draft=await api('validate',copy);
   $('modal').close();editor(focusTeam,slot);
  }catch(e){$('ruleErr').textContent=e.message}
 };
}
