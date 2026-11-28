"""
Servidor MCP del agente de despacho (fase F9) — opcional.

Expone a un LLM (p. ej. Claude Desktop) SOLO tres herramientas, que llaman a la
API del aplicativo con un token de alcance «agente» (mínimo privilegio):
  * inventario_fefo(producto)   → lectura
  * pedidos_pendientes()        → lectura
  * proponer_despacho(pedido)   → crea una propuesta PENDIENTE (no despacha)
No existe herramienta para aprobar: eso solo lo hace una persona en el aplicativo.

Instalación:  pip install "mcp[cli]" requests
Ejecución:    URL_APP=http://127.0.0.1:8000 TOKEN_AGENTE=<clave> python agente_mcp/servidor_mcp.py
"""
import os

import requests
from mcp.server.fastmcp import FastMCP

URL = os.environ.get("URL_APP", "http://127.0.0.1:8000").rstrip("/")
CAB = {"Authorization": f"Token {os.environ.get('TOKEN_AGENTE', '')}"}
mcp = FastMCP("lacteos-upec-despacho")


@mcp.tool()
def inventario_fefo(producto: str) -> dict:
    """Lotes con stock de un producto (LP1L, YG1L, QF500) ordenados por vida restante (FEFO dinámico)."""
    return requests.get(f"{URL}/api/agente/inventario/", params={"producto": producto}, headers=CAB, timeout=20).json()


@mcp.tool()
def pedidos_pendientes() -> dict:
    """Pedidos pendientes con su cliente, vida mínima exigida y líneas."""
    return requests.get(f"{URL}/api/agente/pedidos/", headers=CAB, timeout=20).json()


@mcp.tool()
def proponer_despacho(pedido: str) -> dict:
    """Genera una propuesta de despacho por FEFO dinámico. Queda PENDIENTE de aprobación humana."""
    return requests.post(f"{URL}/api/agente/propuestas/", json={"pedido": pedido}, headers=CAB, timeout=60).json()


if __name__ == "__main__":
    mcp.run()
