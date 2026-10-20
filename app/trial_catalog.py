"""Catálogo administrativo de endpoints. Não realiza chamadas ao fornecedor."""
TRIAL_CATALOG = [
 {'id':'iptv_p2p','title':'IPTV + P2P · 3 horas','provider':'IPTV POWER','supplier_title':'⚡ IPTV + P2P - TESTE 3 HORAS','note':'Modalidade IPTV + P2P de 3 horas. Cadastre o link específico fornecido pelo painel.'},
 {'id':'adult','title':'Completo com adultos','provider':'IPTV POWER','supplier_title':'⚡ TESTE COMPLETO C/ ADULTO','note':'Teste completo com conteúdo adulto. Mantém o link já cadastrado nesta modalidade.'},
 {'id':'xc','title':'Modelo XC','provider':'IPTV POWER','supplier_title':'⚡ TESTE MODELO XC','note':'Endpoint próprio do modelo XC. Configure o link correspondente no fornecedor.'},
 {'id':'smarters','title':'Smarters','provider':'IPTV POWER','supplier_title':'⚡ TESTE SMARTERS','note':'Endpoint do teste Smarters. Mantenha separado do modelo XC.'},
 {'id':'dual','title':'IPTV 2 telas + PixelP2 2 telas · 3 horas','provider':'IPTV POWER','supplier_title':'⭐⭐ IPTV 2 TELAS + PIXELP2 2 TELAS ⭐⭐ - 3 HORAS','note':'Teste combinado de 3 horas. Confira os acessos e conexões retornados pelo fornecedor.'},
 {'id':'partners','title':'Aplicativos parceiros','provider':'IPTV POWER','supplier_title':'🤝 TESTE APLICATIVOS PARCEIROS 🤝','note':'Teste de aplicativos parceiros. Confirme compatibilidade e validade no fornecedor.'},
 {'id':'p2power','title':'P2Power','provider':'P2POWER','supplier_title':'🔥 P2POWER','note':'Link exclusivo do teste P2Power, independente do teste PixelP2.'},
 {'id':'pixelp2','title':'PixelP2 · 3 horas','provider':'PIXELP2','supplier_title':'🔥 PIXELP2 3H TESTE','note':'Teste PixelP2 de 3 horas, conforme modalidade do fornecedor.'},
 {'id':'music','title':'Power Music · 12 horas','provider':'POWER MUSIC','supplier_title':'🎵⚡ POWER MUSIC TESTE 12H','note':'Teste de música de 12 horas. Configure o respectivo endpoint do Power Music.'},
]
LEGACY_TRIAL_CATALOG = [
 {'id':'family','title':'Completo sem adultos · configuração anterior','provider':'IPTV POWER','supplier_title':'⚡ TESTE COMPLETO S/ ADULTO','note':'Link sem adultos preservado e disponível no fluxo de Smart TV quando configurado. Esta modalidade não corresponde a IPTV + P2P.'},
]
KINDS = {item['id']:item['title'] for item in TRIAL_CATALOG + LEGACY_TRIAL_CATALOG}
