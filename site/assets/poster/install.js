'use strict';
(()=>{
  const tabs=$$('.os-tabs [role="tab"]');
  const platform=navigator.userAgentData?.platform || navigator.platform || navigator.userAgent;
  const windows=/^win|Windows/i.test(platform);
  $('#wsl').hidden=!windows;
  function selectOS(tab){
    for(const item of tabs){
      const active=item===tab;
      item.tabIndex=active?0:-1;
      item.setAttribute('aria-selected',String(active));
      document.getElementById(item.getAttribute('aria-controls')).setAttribute('aria-hidden',String(!active));
    }
    const mac=tab.id==='os-mac';
    $('#shell-file').textContent=mac?'~/.zshrc':'~/.bashrc';
    $('#shell-kind').textContent=mac?'for Zsh':'for Bash';
  }
  for(const [index,tab] of tabs.entries()){
    tab.addEventListener('click',()=>selectOS(tab));
    tab.addEventListener('keydown',event=>{
      const target={ArrowRight:index+1,ArrowLeft:index-1,Home:0,End:tabs.length-1}[event.key];
      if(target===undefined)return;
      event.preventDefault();
      const next=tabs[(target+tabs.length)%tabs.length];
      selectOS(next);
      next.focus();
    });
  }
  for(const link of $$('[data-install-for]')){
    link.addEventListener('click',()=>selectOS($('#os-'+link.dataset.installFor)));
  }
  selectOS(windows || /linux/i.test(platform)?$('#os-linux'):$('#os-mac'));
})();
