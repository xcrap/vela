'use strict';
const $=q=>document.querySelector(q);
const $$=q=>[...document.querySelectorAll(q)];
const digits=n=>String(n).padStart(2,'0');
const pressed=(button,active)=>button.setAttribute('aria-pressed',String(active));
const icon=name=>'<svg aria-hidden="true"><use href="#'+name+'"/></svg>';
const menu=$('.menu');
function toggleMenu(show){
  $('#nav').classList.toggle('open',show);
  menu.setAttribute('aria-expanded',String(show));
}
menu.onclick=()=>toggleMenu(!$('#nav').classList.contains('open'));
$$('#nav a').forEach(a=>a.onclick=()=>toggleMenu(false));
document.addEventListener('keydown',e=>{if(e.key==='Escape')toggleMenu(false)});
document.addEventListener('click',e=>{if(!e.target.closest('header'))toggleMenu(false)});
