export function solve({nodes,edges,h,g},opt){
 const ids=nodes.map(n=>n.id), parts=nodes.filter(n=>n.data.kind==='part')
 const by=id=>nodes.find(n=>n.id===id)
 if(!by('s')||!by('t')||new Set(ids).size!==ids.length||!parts.length||nodes.length>24||parts.length>12)throw Error('Use de 1 a 12 ativos e até 24 blocos.')
 if(!(h>0&&g>0&&g<=100))throw Error('Confira missão e meta.')
 if(new Set(parts.map(n=>n.data.name.trim().toUpperCase())).size!==parts.length)throw Error('Use uma TAG única por ativo.')
 const inputs=ids.map(id=>edges.filter(e=>e.target===id).map(e=>ids.indexOf(e.source)))
 for(const [i,n] of nodes.entries()){
 const k=n.data.kind
 if(!n.data.name.trim()||!['part','gate','start','end'].includes(k)||(k==='start')!==(n.id==='s')||(k==='end')!==(n.id==='t'))throw Error('Confira os blocos e nomes.')
 if(inputs[i].includes(-1)||new Set(inputs[i]).size!==inputs[i].length|| (n.id!=='s'&&!inputs[i].length)||(n.id!=='t'&&!edges.some(e=>e.source===n.id)))throw Error('Conecte todos os blocos da entrada até a saída.')
 if(k==='gate'&&!(Number.isInteger(n.data.k)&&n.data.k>=1&&n.data.k<=inputs[i].length))throw Error('Confira o número de entradas da votação.')
 }
 const order=[]
 while(order.length<nodes.length){
 let i=inputs.findIndex((a,i)=>!order.includes(i)&&a.every(j=>order.includes(j)))
 if(i<0)throw Error('Remova o ciclo no diagrama.')
 order.push(i)
 }
 const table=parts.map(({data:d})=>{
 if([d.age,d.b,d.e,d.q,d.rev,d.rep].some(x=>!Number.isFinite(x))||!(d.age>=0&&d.b>0&&d.e>0&&d.q>=0&&d.q<=100&&d.rev>=0&&d.rep>=0))throw Error('Confira os dados de '+d.name)
 return [1,d.q/100,0].map((q,j)=>{
 let v=q*d.age,r=Math.exp((v/d.e)**d.b-((v+h)/d.e)**d.b)
 if(!Number.isFinite(r))throw Error('Confira a escala Weibull.')
 return {r,c:[0,d.rev,d.rep][j],a:['Manter','Revisar','Trocar'][j]}
 })})
 const bits=nodes.map(n=>parts.indexOf(n)),bdd=[],unique=new Map()
 function build(i,mask){
 if(i===parts.length){
 let ok=[]
 for(let j of order)ok[j]=ids[j]==='s'||(inputs[j].filter(x=>ok[x]).length>=(nodes[j].data.kind==='gate'?nodes[j].data.k:1)&&(bits[j]<0||!!(mask&(1<<bits[j]))))
 return +ok[ids.indexOf('t')]
 }
 let a=build(i+1,mask),b=build(i+1,mask|(1<<i))
 if(a===b)return a
 let key=[i,a,b].join()
 if(!unique.has(key))unique.set(key,bdd.push([i,a,b])+1)
 return unique.get(key)
 }
 const root=build(0,0)
 function calc(p){
 let v=[0,1]
 for(let [i,a,b] of bdd)v.push(v[a]+p[i].r*(v[b]-v[a]))
 return {r:v[root],p,c:p.reduce((s,x)=>s+x.c,0)}
 }
 const base=calc(table.map(t=>t[0])),max=calc(table.map(t=>t.reduce((a,b)=>a.r>=b.r?a:b)))
 let best=null
 if(opt&&max.r>=g/100){
 if(bdd.length*3**parts.length>35000000)throw Error('Rede complexa demais para a busca local. Simplifique o diagrama.')
 for(let i=0;i<3**parts.length;i++){
 let k=i,x=calc(table.map(t=>{let a=t[k%3];k=Math.floor(k/3);return a}))
 if(x.r>=g/100&&(!best||x.c<best.c||x.c===best.c&&x.r>best.r))best=x
 }}
 return {base,max,best,parts}
}
