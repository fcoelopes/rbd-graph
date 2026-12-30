import React,{useState as S} from 'react'
import {createRoot} from 'react-dom/client'
import {ReactFlow,Background,Controls,Handle,Position,addEdge,applyNodeChanges,applyEdgeChanges,ReactFlowProvider,useReactFlow} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import {Workflow,Settings2,Plus,Split,Trash2,Download,Upload,Play,RotateCcw,Box,Zap,Activity,ChevronRight,FilePlus2,CircleHelp} from 'lucide-react'
import {solve} from './engine'
import './style.css'
const pct=r=>r==null?'—':(100*r).toFixed(3).replace('.',',')+'%',money=c=>'R$ '+c.toLocaleString('pt-BR')
const node=(id,x,y,name,kind='part',age=15000,b=2.5,e=32000,rev=8000,rep=30000)=>({id,type:'unit',position:{x,y},data:{name,kind,age,b,e,rev,rep,k:2,q:45}})
const sample={name:'Estação de bombeamento',h:4000,g:98,nodes:[node('s',0,145,'Início','start'),node('q',95,120,'QGBT-01','part',32000,2.2,95000,6500,28000),node('a',288,20,'M-101A','part',27000,2.1,65000,6800,23000),node('b',475,20,'B-101A','part',16500,2.7,30000,8200,32000),node('c',288,220,'M-101B','part',12000,2.1,65000,6800,23000),node('d',475,220,'B-101B','part',21000,2.7,30000,8200,32000),node('v',666,120,'V-01','part',18000,2.4,52000,3200,10500),node('t',860,145,'Fim','end')],edges:['sq','qa','ab','qc','cd','bv','dv','vt'].map(id=>({id,source:id[0],target:id[1]}))}
function Unit({data:d,selected}){
let end=['start','end'].includes(d.kind),Icon=d.kind==='gate'?Split:d.name.startsWith('Q')?Zap:Box
return <div className={(end?'end':'unit')+(selected?' selected':'')+(d.plan&&d.plan.a!=='Manter'?' green':'')}>
{d.kind!=='start'&&<Handle type="target" position={Position.Left}/>}
{end?d.name:<><strong><Icon size={16}/>{d.name}</strong><div>{d.kind==='gate'?d.k+' de '+d.n:pct(d.plan?.r)}</div><small>{d.kind==='gate'?'Votação':d.plan?.a||'Ativo'}</small></>}
{d.kind!=='end'&&<Handle type="source" position={Position.Right}/>}</div>}
const types={unit:Unit}
function Field({label,value,change,str=false}){return <label>{label}<input type={str?'text':'number'} step="any" value={value} onChange={e=>change(str?e.target.value:e.target.value===''?'':Number(e.target.value))}/></label>}
function App(){
const [p,set]=S(sample),[sel,select]=S('b'),[opt,run]=S(false),[help,toggle]=S(false),flow=useReactFlow()
let {nodes,edges}=p,n=nodes.find(x=>x.id===sel),d=n?.data,res,error
try{res=solve(p,opt)}catch(e){error=e.message}
function update(obj,reset=true){set(old=>({...old,...obj}));if(reset)run(false)}
function edit(o){update({nodes:nodes.map(x=>x===n?{...x,data:{...d,...o}}:x)})}
function fit(){setTimeout(()=>flow.fitView({padding:.12}),100)}
function load(x){if(!confirm('Substituir o diagrama? Exporte antes para guardar as alterações.'))return;set(x);select(null);run(false);fit()}
function add(kind){
let id=crypto.randomUUID(),a=flow.screenToFlowPosition({x:innerWidth*.41,y:innerHeight*.48})
let v=node(id,a.x+Math.random()*30,a.y,kind==='gate'?'Votação':'AT-'+(nodes.length-1),kind)
update({nodes:[...nodes,v]});select(id)}
function del(id){if(['s','t'].includes(id))return
update({nodes:nodes.filter(x=>x.id!==id),edges:edges.filter(x=>![x.source,x.target].includes(id))});select(null)}
const list=res?.best||res?.base
return <><header><b><Workflow/> RBD Studio</b><ChevronRight size={16}/><input aria-label="Projeto" value={p.name} onChange={e=>update({name:e.target.value},false)}/><span/>
<button title="Novo projeto" onClick={()=>load({...sample,name:'Novo sistema',nodes:[sample.nodes[0],sample.nodes.at(-1)],edges:[]})}><FilePlus2/>Novo</button>
<button title="Restaurar exemplo" onClick={()=>load(sample)}><RotateCcw/></button>
<button onClick={()=>document.querySelector('#file').click()}><Upload/>Abrir</button>
<input hidden id="file" type="file" accept=".json" onChange={async e=>{try{let x=JSON.parse(await e.target.files[0].text());if(!x.nodes?.every(n=>n.type==='unit'&&Number.isFinite(n.position.x)&&Number.isFinite(n.position.y)&&typeof n.data.name==='string')||!Array.isArray(x.edges)||typeof x.name!=='string')throw Error();if(!x.edges.every(a=>typeof a.id==='string'&&typeof a.source==='string'&&typeof a.target==='string'))throw Error();load(x)}catch{alert('Confira o JSON do RBD Studio e as conexões.')}e.target.value=''}}/>
<button onClick={()=>{let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(p,null,2)]));a.download=p.name+'.json';a.click()}}><Download/>Exportar</button><button onClick={()=>toggle(!help)}><CircleHelp/></button></header>
<main><section><nav><button onClick={()=>add('part')}><Plus/>Ativo</button><button onClick={()=>add('gate')}><Split/>Votação</button><span/><Field label="Missão (h)" value={p.h} change={h=>update({h})}/><Field label="Meta (%)" value={p.g} change={g=>update({g})}/><button className="primary" onClick={()=>run(true)}><Play/>Otimizar</button></nav>
<article><ReactFlow nodes={nodes.map(x=>({...x,selected:x.id===sel,deletable:!['s','t'].includes(x.id),data:{...x.data,n:edges.filter(e=>e.target===x.id).length,plan:list?.p[res.parts.indexOf(x)]}}))} edges={edges} nodeTypes={types} defaultEdgeOptions={{type:'smoothstep',style:{strokeWidth:2}}} fitView fitViewOptions={{padding:.1}} minZoom={.15} onPaneClick={()=>select(null)} onNodeClick={(_,x)=>select(x.id)} onNodesChange={a=>{let rm=a.find(c=>c.type==='remove');if(rm)del(rm.id);else update({nodes:applyNodeChanges(a,nodes)},false)}} onEdgesChange={a=>update({edges:applyEdgeChanges(a,edges)},a.some(c=>c.type==='remove'))} onConnect={e=>update({edges:addEdge(e,edges)})} deleteKeyCode={['Delete','Backspace']}><Background gap={19} color="#c2cedd"/><Controls showInteractive={false}/></ReactFlow>
{help&&<aside onClick={()=>toggle(false)}>Arraste do ponto direito de um bloco para o esquerdo de outro. Entradas múltiplas funcionam em paralelo. Use Votação para exigir k entradas. Selecione uma ligação e pressione Delete para removê-la. Use uma TAG por ativo físico. Exporte um JSON antes de sair. O editor aceita diagramas sem ciclos com até 12 ativos independentes, sem reparos durante a missão. Dados do exemplo simulados. Clique para fechar.</aside>}</article>
<footer><div className="line"><Activity/>{error|| (opt?res.best?'Plano de menor custo':'Meta inviável':'Confiabilidade da missão')}<span/>{res&&<small>{res.parts.length} ativos · {Math.pow(3,res.parts.length).toLocaleString('pt-BR')} combinações</small>}</div>
<div className="metrics">{[['Atual',pct(res?.base.r)],['Máxima',pct(res?.max.r)],['Após intervenção',pct(res?.best?.r)],['Investimento',res?.best?money(list.c):'—']].map(([a,b])=><div key={a}>{a}<strong>{b}</strong></div>)}</div>
{res?.best&&res.parts.map((x,i)=><button key={x.id} className="row" onClick={()=>select(x.id)}>{x.data.name}<span/>{list.p[i].a} · {money(list.p[i].c)}</button>)}</footer></section>
<aside><h3><Settings2/> Propriedades</h3>{d&&['part','gate'].includes(d.kind)?<>
<Field label="Identificação" str value={d.name} change={name=>edit({name})}/>
{d.kind==='part'?<><h4>Weibull condicional</h4>{[['age','Idade acumulada (h)'],['b','Forma β'],['e','Escala η (h)'],['rev','Revisão (R$)'],['q','Idade restante após revisão (%)'],['rep','Substituição (R$)']].map(([k,l])=><React.Fragment key={k}>{k==='rev'&&<h4>Intervenções</h4>}<Field label={l} value={d[k]} change={v=>edit({[k]:v})}/></React.Fragment>)}<p>Manter custa R$ 0. A troca zera a idade e conserva β e η.</p></>:<Field label="Entradas necessárias" value={d.k} change={k=>edit({k})}/>}
<button onClick={()=>del(sel)}><Trash2/>Excluir bloco</button></>:<p>Selecione um ativo ou uma votação. Para conectar, arraste do ponto direito até o ponto esquerdo do próximo bloco.</p>}</aside></main></>}
createRoot(document.getElementById('root')).render(<ReactFlowProvider><App/></ReactFlowProvider>)
