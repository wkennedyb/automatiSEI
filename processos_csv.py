"""Leitura de listas de processos, com suporte a CSV simples ou separado por bloco."""

import csv
import re
from pathlib import Path


def carregar_processos(caminho):
    """Retorna pares (bloco, processo). Aceita arquivo legado de uma coluna."""
    caminho = Path(caminho)
    with caminho.open("r", newline="", encoding="utf-8-sig") as arquivo:
        amostra = arquivo.read(4096)
        arquivo.seek(0)
        try:
            dialect = csv.Sniffer().sniff(amostra, delimiters=";,\t")
        except csv.Error:
            dialect = csv.excel
        linhas = list(csv.reader(arquivo, dialect))

    if not linhas:
        return []

    normalizar = lambda valor: re.sub(r"[^a-z0-9]", "", valor.strip().lower())
    cabecalho = [normalizar(c) for c in linhas[0]]
    aliases_processo = {"processo", "numeroprocesso", "numero", "nprocesso"}
    aliases_bloco = {"bloco", "nomebloco", "grupo"}
    indice_processo = next((i for i, c in enumerate(cabecalho) if c in aliases_processo), None)
    indice_bloco = next((i for i, c in enumerate(cabecalho) if c in aliases_bloco), None)
    tem_cabecalho = indice_processo is not None

    if not tem_cabecalho:
        indice_processo, indice_bloco = 0, None
    dados = linhas[1:] if tem_cabecalho else linhas

    resultado = []
    for linha in dados:
        if indice_processo >= len(linha):
            continue
        processo = linha[indice_processo].strip()
        if not processo:
            continue
        bloco = linha[indice_bloco].strip() if indice_bloco is not None and indice_bloco < len(linha) else "Sem bloco"
        resultado.append((bloco or "Sem bloco", processo))
    return resultado


def nome_seguro(texto):
    nome = re.sub(r'[<>:"/\\|?*]', "_", texto).strip(" .")
    return nome or "Sem bloco"
