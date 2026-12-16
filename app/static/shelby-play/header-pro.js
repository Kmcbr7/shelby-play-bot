/* SHELBY SYSTEMS — cabeçalho Opção 2: no computador o menu recolhe a barra
   lateral; no celular mantém o comportamento original (abre o menu). */
(function(){
  var toggle=document.getElementById('menu-toggle');
  if(!toggle)return;
  var desktop=window.matchMedia('(min-width:701px)');
  function sync(){
    var collapsed=document.body.classList.contains('sidebar-collapsed');
    toggle.setAttribute('aria-expanded',String(desktop.matches?!collapsed:document.body.classList.contains('mobile-nav-open')));
    toggle.setAttribute('aria-label',desktop.matches?(collapsed?'Mostrar menu':'Recolher menu'):'Abrir menu');
  }
  toggle.onclick=function(){
    if(desktop.matches){
      document.body.classList.toggle('sidebar-collapsed');
    }else if(document.body.classList.contains('mobile-nav-open')){
      if(window.closeMobileNav)window.closeMobileNav();
    }else if(window.openMobileNav){
      window.openMobileNav();
    }
    sync();
  };
  if(desktop.addEventListener)desktop.addEventListener('change',function(){
    if(!desktop.matches)document.body.classList.remove('sidebar-collapsed');
    sync();
  });
  sync();
})();
