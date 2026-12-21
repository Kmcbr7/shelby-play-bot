"""Catálogo de testes Shelby TV. Não realiza chamadas ao fornecedor.

Somente as 4 modalidades aprovadas aparecem para o cliente. As modalidades
anteriores ficam preservadas em LEGACY_TRIAL_CATALOG (links guardados no
painel, fora da tela do cliente) para reativar depois sem perder configuração.
"""
TRIAL_CATALOG = [
 {'id':'adult','title':'TESTE COMPLETO C/ ADULTOS 🔞','provider':'SHELBY TV','supplier_title':'TESTE COMPLETO C/ ADULTOS 🔞 · SHELBY TV','note':'Opção ativa no listmenu. Mantém o link já cadastrado nesta modalidade; o cliente vê só SHELBY TV.'},
 {'id':'family','title':'TESTE COMPLETO S/ ADULTOS','provider':'SHELBY TV','supplier_title':'TESTE COMPLETO S/ ADULTOS · SHELBY TV','note':'Opção ativa no listmenu. Mantém o link já cadastrado nesta modalidade; o cliente vê só SHELBY TV.'},
 {'id':'p2p_adult','title':'P2P | TESTE COMPLETO C/ ADULTOS 🔞','provider':'SHELBY TV','supplier_title':'P2P | TESTE COMPLETO C/ ADULTOS 🔞 · SHELBY TV','note':'Opção ativa no listmenu. Cole aqui o link interno próprio do P2P com adultos; o cliente vê só SHELBY TV.'},
 {'id':'p2p_family','title':'P2P | TESTE COMPLETO S/ ADULTOS','provider':'SHELBY TV','supplier_title':'P2P | TESTE COMPLETO S/ ADULTOS · SHELBY TV','note':'Opção ativa no listmenu. Cole aqui o link interno próprio do P2P sem adultos; o cliente vê só SHELBY TV.'},
]
LEGACY_TRIAL_CATALOG = [
 {'id':'iptv_p2p','title':'IPTV + P2P · 3 horas','provider':'SHELBY TV','supplier_title':'IPTV + P2P · 3 horas','note':'Configuração anterior preservada, fora da tela do cliente. Link guardado para reativar depois.'},
 {'id':'xc','title':'Modelo XC','provider':'SHELBY TV','supplier_title':'Modelo XC','note':'Configuração anterior preservada, fora da tela do cliente. Link guardado para reativar depois.'},
 {'id':'smarters','title':'Smarters','provider':'SHELBY TV','supplier_title':'Smarters','note':'Configuração anterior preservada, fora da tela do cliente. Link guardado para reativar depois.'},
 {'id':'dual','title':'IPTV 2 telas + PixelP2 2 telas · 3 horas','provider':'SHELBY TV','supplier_title':'IPTV 2 telas + PixelP2 2 telas · 3 horas','note':'Configuração anterior preservada, fora da tela do cliente. Link guardado para reativar depois.'},
 {'id':'partners','title':'Aplicativos parceiros','provider':'SHELBY TV','supplier_title':'Aplicativos parceiros','note':'Configuração anterior preservada, fora da tela do cliente. Link guardado para reativar depois.'},
 {'id':'p2power','title':'P2Power','provider':'SHELBY TV','supplier_title':'P2Power','note':'Configuração anterior preservada, fora da tela do cliente. Link guardado para reativar depois.'},
 {'id':'pixelp2','title':'PixelP2 · 3 horas','provider':'SHELBY TV','supplier_title':'PixelP2 · 3 horas','note':'Configuração anterior preservada, fora da tela do cliente. Link guardado para reativar depois.'},
 {'id':'music','title':'Power Music · 12 horas','provider':'SHELBY TV','supplier_title':'Power Music · 12 horas','note':'Configuração anterior preservada, fora da tela do cliente. Link guardado para reativar depois.'},
]
KINDS = {item['id']:item['title'] for item in TRIAL_CATALOG + LEGACY_TRIAL_CATALOG}
