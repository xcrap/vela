const links=[...document.querySelectorAll('aside a[href^="#"]')];
const headings=links.map(link=>document.getElementById(decodeURIComponent(link.hash.slice(1))));
let current;
function markSection(){
 const index=headings.findLastIndex(h=>h && h.getBoundingClientRect().top<=150);
 if(index===current)return;
 links[current]?.removeAttribute('aria-current');
 links[index]?.setAttribute('aria-current','location');
 current=index;
}
markSection();
addEventListener('scroll',markSection,{passive:true});
document.querySelectorAll('.copyCode').forEach(button=>{
 const code=button.closest('.snippet').querySelector('code');
 let timer;
 button.addEventListener('click',async()=>{
   try{
    await navigator.clipboard.writeText(code.textContent);
    button.textContent='Copied';
   }catch{
    const range=document.createRange();range.selectNodeContents(code);
    const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
    button.textContent='Text selected';
   }
   button.classList.add('done');
   clearTimeout(timer);
   timer=setTimeout(()=>{button.classList.remove('done');button.textContent='Copy'},1600);
 });
});
