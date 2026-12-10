"""
Sincronização de módulos em memória após deploy sem reinício do processo (Streamlit Cloud).

No Streamlit Community Cloud, um `git push` que não altera `requirements.txt` atualiza os arquivos
em `/mount/src/...` via `git pull` sem reiniciar o processo Python. Este módulo detecta, antes dos
imports das páginas, se `sys.modules` ainda contém pacotes namespace antigos ou módulos defasados
em relação ao disco e limpa apenas quando há defasagem real.
"""

import ast
import importlib
import pathlib
import sys
import threading
from typing import Dict, Optional, Set, Tuple

RAIZ = pathlib.Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

_PACOTES_PROJETO = ("domain", "services", "ui")
_PREFIXOS_PACOTES = ("domain.", "services.", "ui.")

_LOCK = threading.Lock()
_ASSINATURAS: Optional[Dict[str, Tuple[int, int]]] = None


def _mapear_arquivos_projeto() -> Dict[str, pathlib.Path]:
    """Retorna `{nome_modulo: caminho}` para `config.py`, `domain/*`, `services/*` e `ui/*`."""
    arquivos: Dict[str, pathlib.Path] = {}
    cfg = RAIZ / "config.py"
    if cfg.is_file():
        arquivos["config"] = cfg

    for pkg in _PACOTES_PROJETO:
        pasta = RAIZ / pkg
        if not pasta.is_dir():
            continue
        for arq in sorted(pasta.glob("*.py")):
            nome = pkg if arq.stem == "__init__" else f"{pkg}.{arq.stem}"
            arquivos[nome] = arq

    return arquivos


def _coletar_assinaturas(arquivos: Dict[str, pathlib.Path]) -> Dict[str, Tuple[int, int]]:
    assinaturas: Dict[str, Tuple[int, int]] = {}
    for nome, caminho in arquivos.items():
        try:
            st = caminho.stat()
            assinaturas[nome] = (int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            continue
    return assinaturas


def _simbolos_topo_arquivo(caminho: pathlib.Path) -> Set[str]:
    try:
        arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return set()

    simbolos: Set[str] = set()
    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            simbolos.add(no.name)
        elif isinstance(no, ast.Assign):
            for alvo in no.targets:
                if isinstance(alvo, ast.Name):
                    simbolos.add(alvo.id)
        elif isinstance(no, ast.AnnAssign) and isinstance(no.target, ast.Name):
            simbolos.add(no.target.id)
    return simbolos


def _modulos_em_memoria_defasados(arquivos: Dict[str, pathlib.Path]) -> bool:
    """
    Caso 1 (primeira execução após hot-deploy): verifica se algum pacote está como namespace
    antigo (sem `__file__`) ou se algum módulo já carregado perdeu símbolos novos do disco.
    """
    for pkg in _PACOTES_PROJETO:
        mod_pkg = sys.modules.get(pkg)
        if mod_pkg is not None and getattr(mod_pkg, "__file__", None) is None:
            return True

    for nome, caminho in arquivos.items():
        mod = sys.modules.get(nome)
        if mod is None:
            continue
        for simbolo in _simbolos_topo_arquivo(caminho):
            if not hasattr(mod, simbolo):
                return True

    return False


def _limpar_modulos_projeto() -> None:
    importlib.invalidate_caches()
    alvos_exatos = {"config", *_PACOTES_PROJETO}
    for chave in list(sys.modules.keys()):
        if chave in alvos_exatos or chave.startswith(_PREFIXOS_PACOTES):
            sys.modules.pop(chave, None)


def garantir_modulos_atualizados() -> bool:
    """
    Garante que `config`, `domain`, `services` e `ui` em `sys.modules` reflitam o código em disco.
    Retorna `True` se houve limpeza de módulos defasados, `False` caso contrário.
    """
    global _ASSINATURAS

    with _LOCK:
        if str(RAIZ) not in sys.path:
            sys.path.insert(0, str(RAIZ))

        arquivos = _mapear_arquivos_projeto()
        assinaturas_atuais = _coletar_assinaturas(arquivos)

        if _ASSINATURAS is None:
            defasado = _modulos_em_memoria_defasados(arquivos)
        else:
            defasado = assinaturas_atuais != _ASSINATURAS

        if defasado:
            _limpar_modulos_projeto()
            _ASSINATURAS = assinaturas_atuais
            return True

        _ASSINATURAS = assinaturas_atuais
        return False
