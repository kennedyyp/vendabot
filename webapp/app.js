"use strict";
const tg=window.Telegram?.WebApp, root=document.querySelector("#app"), dialog=document.querySelector("#dialog");
try{tg?.ready();tg?.expand();tg?.setHeaderColor("#0b0b0d");}catch{}
let data=null, view="home", category=null, query="";
const money=c=>new Intl.NumberFormat("pt-BR",{style:"currency",currency:"BRL"}).format(c/100);
function el(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
function button(label,fn,cls="secondary"){const b=el("button",cls,label);b.type="button";b.addEventListener("click",fn);return b;}
function add(...nodes){root.append(...nodes);}
function bot(){if(data?.preview){show("Prévia",el("p","","Nenhuma compra ou recarga é realizada nesta demonstração."));return;}if(!data?.bot_username)return;const url="https://t.me/"+data.bot_username+"?start=miniapp";if(tg?.initData){tg.openTelegramLink(url);tg.close();}else location.href=url;}
function support(){if(!data?.support_username){bot();return;}const url="https://t.me/"+data.support_username;if(tg?.initData)tg.openTelegramLink(url);else location.href=url;}
const EBOOK_MESSAGE="Tenho interesse na compra de NF (e-book Noite Feliz).";
function ebookContact(){
 if(data?.preview){
  show("E-book Noite Feliz",el("p","","Prévia da mensagem que será preenchida na conversa:"),el("p","",EBOOK_MESSAGE));return;
 }
 const url="https://t.me/atentado77?text="+encodeURIComponent(EBOOK_MESSAGE);
 if(tg?.initData && typeof tg.openTelegramLink==="function"){tg.openTelegramLink(url);}
 else {location.href=url;}
}
function show(title,...nodes){document.querySelector("#dialog-title").textContent=title;document.querySelector("#dialog-body").replaceChildren(...nodes);if(!dialog.open)dialog.showModal();}
document.querySelector("#dismiss").onclick=()=>dialog.close();
function go(v){view=v;category=null;query="";render();window.scrollTo(0,0);}
function card(title,desc,fn,icon="▦",right="›"){const b=button("",fn,"card"), detail=el("div","details");detail.append(el("h3","",title));if(desc)detail.append(el("p","",desc));b.append(el("span","symbol",icon),detail,el("span",right==="›"?"arrow":"price",right));return b;}
function catCard(c){return card(c.name,c.description,()=>{view="catalog";category=c.id;query="";render();window.scrollTo(0,0);});}
function productCard(p){return card(p.name,p.stock>0?"Em estoque":"Esgotado",()=>show(p.name,el("p","",p.description),el("div","dialog-price",money(p.cents)),el("p",p.stock?"stock":"out",p.stock? p.stock+" em estoque":"Esgotado"),button("Abrir bot para comprar",bot,"primary")),"□",money(p.cents));}
function tile(icon,title,fn){const b=button("",fn,"shortcut");b.append(el("span","shortcut-icon",icon),el("span","shortcut-name",title));return b;}
function list(items){const d=el("div","list");d.append(...items);return d;}
function render(){
 root.replaceChildren();document.querySelectorAll("nav button").forEach(b=>{if(b.dataset.view===view)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");});
 if(!data){add(el("h1","","CNX Store"),el("p","","Abra o App da Loja na conversa do bot para acessar sua conta."));return;}
 if(data.preview)add(el("div","notice","Prévia local · dados fictícios, sem cobranças."));
 if(view==="home"){
  const hello=el("section","hello");hello.append(el("small","","BEM-VINDO À CNX"),el("h1","","Olá, "+data.name+" 👋"));add(hello);
  const wallet=el("section","balance");
  const walletTop=el("div","wallet-top");walletTop.append(el("small","","SALDO DISPONÍVEL"),el("span","wallet-icon","▱"));
  wallet.append(walletTop,el("strong","",money(data.balance)),button("＋ Adicionar saldo no bot",bot,"balance-action"));add(wallet);
  const shortcuts=el("section","shortcut-grid");
  shortcuts.setAttribute("aria-label","Atalhos da loja");
  shortcuts.append(tile("▦","Catálogo",()=>go("catalog")),tile("⌕","Buscar",()=>{go("catalog");root.querySelector(".search")?.focus();}),tile("▤","Meus pedidos",()=>go("orders")),tile("◎","Minha conta",()=>go("profile")),tile("◇","Revendedor",()=>go("reseller")),tile("?","Suporte",support),tile("▤","NF · E-book Noite Feliz",ebookContact));
  add(el("h2","section-title","Acesso rápido"),shortcuts);
  const cats=data.categories.filter(x=>x.parent_id===null);
  if(cats.length){const section=el("div","section-heading");section.append(el("h2","section-title","Categorias"),button("Ver todas",()=>go("catalog"),"text-link"));add(section,list(cats.slice(0,6).map(catCard)));}
  add(el("h2","section-title","Atendimento"),card("Suporte no Telegram","Fale com a equipe CNX",support,"?"),card("Conversa com o bot","Acesse a loja pelo Telegram",bot,"↗"));
 }else if(view==="catalog"){
  const current=data.categories.find(c=>c.id===category);
  if(current){const t=el("div","toolbar");t.append(button("‹ Voltar",()=>{category=current.parent_id;query="";render();},"back"),el("h1","",current.name));add(t);if(current.description)add(el("p","",current.description));}else add(el("h1","","Catálogo"));
  const input=el("input","search");input.type="search";input.placeholder="Buscar produtos";input.value=query;input.setAttribute("aria-label","Buscar produtos");add(input);const content=el("div");add(content);
  function results(){content.replaceChildren();const q=query.trim().toLocaleLowerCase("pt-BR");const cats=q?[]:data.categories.filter(x=>x.parent_id===category);const ps=data.products.filter(p=>q?(p.name+" "+p.description).toLocaleLowerCase("pt-BR").includes(q):p.category_id===category);if(cats.length)content.append(el("h2","","Categorias"),list(cats.map(catCard)));if(ps.length)content.append(el("h2","","Produtos"),list(ps.map(productCard)));if(!cats.length&&!ps.length)content.append(el("p","empty","Nenhum produto encontrado."));}
  input.addEventListener("input",()=>{query=input.value;results();});results();
 }else if(view==="orders"){
  add(el("h1","","Meus pedidos"),el("p","","Últimos pedidos da sua conta."),el("h2","","Histórico"));
  add(data.orders.length?list(data.orders.map(o=>card("#"+o.id+" · "+o.product_name,(o.fulfilled?"Entregue":"Aguardando entrega")+" · "+o.created_at,()=>show("Pedido #"+o.id,el("p","",o.product_name),el("div","dialog-price",money(o.cents)),el("p","",o.fulfilled?"Entregue":"Aguardando entrega"),button("Falar com suporte",support)),"▤",money(o.cents)))):el("p","empty","Você ainda não tem pedidos."));
 }else if(view==="reseller"){
  add(el("h1","","Revendedor"),el("p","","Status da sua conta"),el("div","card",data.reseller?"Acesso de revendedor ativo":"Conta de cliente"),el("p","muted","Os preços do catálogo são calculados pelo servidor conforme o tipo da sua conta."),button("Ver catálogo",()=>go("catalog"),"primary"),button("Consultar equipe",support));
 }else{
  add(el("h1","","Minha conta"),el("p","",data.name),el("h2","","Tipo de conta"),el("div","card",data.reseller?"Revendedor":"Cliente"),el("h2","","Meu saldo"),el("div","card",money(data.balance)),button("Adicionar saldo no bot",bot,"primary"),button("Atendimento",support),button("Voltar à conversa do bot",bot));
 }
}
async function load(){try{const headers={};if(tg?.initData)headers.Authorization="tma "+tg.initData;const response=await fetch("/api/store",{headers,cache:"no-store"});const result=await response.json();if(!response.ok)throw Error(result.error);data=result;if(category!==null&&!data.categories.some(c=>c.id===category)){category=null;query="";}render();}catch(e){data=null;render();add(el("p","error",e.message||"Não foi possível conectar."),button("Tentar novamente",load));}}
document.querySelector("#brand").onclick=()=>go("home");document.querySelector("#refresh").onclick=load;document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>go(b.dataset.view));load();
