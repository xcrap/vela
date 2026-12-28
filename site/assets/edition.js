/* Each row is the eight bits of a byte in Vela's Hello output, in source order. */
(()=>{
 const grid=one('#keys'),letters=one('#letters');
 const text=VELA_DATA.examples[0].output,bytes=new TextEncoder().encode(text);
 let column=7;
 const rows=[],buttons=[],format=n=>n.toString(2).padStart(8,'0');
 function choose(i){
   column=i;
   buttons.forEach((b,j)=>b.setAttribute('aria-pressed',j===i));
   rows.forEach((r,j)=>r.classList.toggle('printByte',j===i));
   one('#bitValue').textContent=(text[i]===' '?'Space':text[i])+'   /   '+bytes[i]+'   /   '+format(bytes[i]);
 }
 for(const [i,n] of bytes.entries()){
   const row=document.createElementNS(grid.namespaceURI,'g');
   row.setAttribute('transform','translate('+(339+i*39)+' '+(51+i*18)+')');
   let bits='';
   Array.from(format(n)).forEach((value,k)=>{
    const on=Number(value)>0, height=on?37:9;
    bits+='<g transform="translate('+(-39*k)+' '+(18*k)+')"><g class="bitTile '+(on?'up':'down')+'" style="--delay:'+((i+k)*24)+'ms">'+
      '<path d="M-36 0 0 16.7V'+(16.7-height)+'L-36 '+(-height)+'Z" class="west"/>'+
      '<path d="M0 16.7 36 0V'+(-height)+'L0 '+(16.7-height)+'Z" class="east"/>'+
      '<path d="M-36 0 0 -16.7 36 0 0 16.7Z" class="bitCap" transform="translate(0 '+(-height)+')"/></g></g>';
   });
   row.innerHTML=bits;
   row.classList.add('byteRow');grid.appendChild(row);rows.push(row);
   const name=text[i]===' '?'Space':text[i];
   const button=document.createElement('button');button.textContent=name==='Space'?'␣':name;
   button.setAttribute('aria-label',name+', byte '+(i+1));
   for(const node of [button,row]){
    node.addEventListener('pointerenter',e=>{if(e.pointerType==='mouse')choose(i)});
    node.addEventListener('click',()=>choose(i));
   }
   button.addEventListener('keydown',e=>{
    if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
    e.preventDefault();choose((column+(e.key==='ArrowRight'?1:-1)+bytes.length)%bytes.length);buttons[column].focus()
   });
   button.addEventListener('focus',()=>choose(i));
   buttons.push(button);letters.appendChild(button);
 }
 choose(column);
 const calm=matchMedia('(prefers-reduced-motion: reduce)');
 const io=new IntersectionObserver(([e])=>{
   if(!e.isIntersecting)return;
   if(!calm.matches)grid.classList.add('dropBits');
   io.disconnect();
 },{threshold:.31});
 io.observe(one('#bits'));
})();
