"""Planejamento seguro de integração externa: nenhuma chamada remota neste módulo.

As App/Auth Keys do BotBot são emitidas por ele e não podem ser substituídas
por credenciais geradas localmente sem suporte explícito do fornecedor.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class BridgeStatus:
    configured: bool = False
    operational: bool = False
    reason: str = "Integração com fornecedor ainda não validada/documentada"

def status() -> BridgeStatus:
    """Não presume compatibilidade nem consome testes reais."""
    return BridgeStatus()
