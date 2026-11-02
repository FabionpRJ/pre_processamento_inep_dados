"""Leitura do Dicionário de Variáveis do INEP (.xlsx).

Cada aba reconhecida vira uma `TabelaDicionario`. O layout esperado de uma aba:

    ... linhas de título ("Dicionário de Variáveis - Tabela de Escola")
    N | Nome da Variável | Descrição | Tipo | Tamanho | Categoria | Coleta por ano ... | Notas
      |                  |           |      |         |           | 19 | 20 | ... | 25 |
    1 | NU_ANO_CENSO     | ...

As colunas são achadas pelo TEXTO do cabeçalho (sem acento, caixa ou
pontuação: "Tam.(1)" e "Tamanho" equivalem), não pela posição. A posição do
layout de 2022-2025 fica como plano B, com aviso. A matriz "Coleta por ano"
vai da coluna "Coleta por ano" até a de notas, ou até a primeira célula da
linha de anos que não for um ano.
"""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from censo_etl.erros import EntradaInvalida
from censo_etl.nomes import identificar_tabela
from censo_etl.tabelas import CHAVES
from censo_etl.texto import espacos_normalizados, normalizar

log = logging.getLogger(__name__)

_CODIGO_RE = re.compile(r"^\s*(-?\d+)\s*-\s*(\S.*)$")         # "1 - Federal"
_NOTA_CATEGORIA_RE = re.compile(r"^\s*-\s+(\S.*)$")          # "- Não se aplica a ..."
# Nota que tem cara de código em outra notação ("1 = Federal", "2: Estadual"):
# provável formato novo de categoria, que viraria nota sem aviso.
_CODIGO_OUTRO_FORMATO_RE = re.compile(r"^\s*-?\d+\s*[=:.)–—]\s*\S")
TITULO_PADRAO = "Dicionário de Variáveis"
TIPOS_CONHECIDOS = frozenset({"Num", "Char", "Data"})
_LINHAS_PROCURA_CABECALHO = 30

# Coluna → teste sobre o texto normalizado do cabeçalho, e posição no layout
# 2022-2025 (plano B).
_COLUNAS: dict[str, tuple] = {
    "ordem":     (lambda t: t in {"n", "nº", "n º", "no", "n o", "numero", "ordem"}, 0),
    "nome":      (lambda t: t.startswith("nome"), 1),
    "descricao": (lambda t: t.startswith("descricao"), 2),
    "tipo":      (lambda t: t == "tipo" or t.startswith("tipo "), 3),
    "tamanho":   (lambda t: t.startswith("tam"), 4),
    "categoria": (lambda t: t.startswith("categoria"), 5),
    "anos":      (lambda t: t.startswith("coleta"), 6),
}
_ESSENCIAIS = ("ordem", "nome", "descricao")


@dataclass
class _Cabecalho:
    linha: int
    colunas: dict[str, int]
    notas: int | None                 # coluna de notas, se o cabeçalho a nomeia
    por_posicao: list[str]            # colunas que só se acharam pela posição


@dataclass
class Variavel:
    ordem: int
    nome: str
    descricao: str
    tipo: str                               # "Num", "Char" ou "Data"
    tamanho: int | float | None             # como veio da planilha
    rotulos_valor: dict = field(default_factory=dict)   # código → rótulo
    notas_aplicabilidade: list[str] = field(default_factory=list)
    anos_coleta: dict[str, str | None] = field(default_factory=dict)  # "2025" → "s"/"n"
    notas: str | None = None


@dataclass
class TabelaDicionario:
    chave: str
    titulo: str
    variaveis: list[Variavel]
    ano_dicionario: str | None   # última coluna de "Coleta por ano"
    aba: str = ""                # nome da aba como está na planilha
    alertas: list[str] = field(default_factory=list)   # verificações de plausibilidade


def parse_categoria(texto) -> tuple[dict[int, str], list[str]]:
    """Separa a célula de categorias em `{código: rótulo}` e notas de aplicabilidade.

    Linha sem padrão é continuação da anterior.
    """
    entradas: list[list] = []   # [tipo, código, texto]
    for linha in str(texto or "").split("\n"):
        linha = linha.rstrip()
        if not linha.strip():
            continue
        if m := _CODIGO_RE.match(linha):
            entradas.append(["codigo", int(m.group(1)), m.group(2).strip()])
        elif m := _NOTA_CATEGORIA_RE.match(linha):
            entradas.append(["nota", None, m.group(1).strip()])
        elif entradas:
            entradas[-1][2] = (entradas[-1][2] + " " + linha.strip()).strip()
        else:
            entradas.append(["nota", None, linha.strip()])
    rotulos = {codigo: txt for tipo, codigo, txt in entradas if tipo == "codigo"}
    notas = [txt for tipo, _, txt in entradas if tipo == "nota"]
    return rotulos, notas


def _texto_cabecalho(valor) -> str:
    return normalizar(str(valor)) if valor is not None else ""


def localizar_cabecalho(linhas: list[tuple]) -> _Cabecalho | None:
    """Linha de cabeçalho de uma aba de dicionário, ou None se a aba não tem uma.

    Vale a primeira linha que nomeie as colunas essenciais (nº, nome e
    descrição da variável); na falta, a primeira cuja 1ª célula é "N" (o layout
    antigo), com as colunas pelas posições conhecidas.
    """
    for i, linha in enumerate(linhas[:_LINHAS_PROCURA_CABECALHO]):
        textos = [_texto_cabecalho(v) for v in linha or ()]
        colunas: dict[str, int] = {}
        for coluna, (casa, _) in _COLUNAS.items():
            if (j := next((j for j, t in enumerate(textos) if t and casa(t)), None)) is not None:
                colunas[coluna] = j
        if not all(c in colunas for c in _ESSENCIAIS):
            continue
        por_posicao = [c for c in _COLUNAS if c not in colunas]
        for c in por_posicao:
            colunas[c] = _COLUNAS[c][1]
        notas = next((j for j, t in enumerate(textos) if t.startswith("nota")), None)
        return _Cabecalho(i, colunas, notas, por_posicao)
    for i, linha in enumerate(linhas):
        if linha and linha[0] == "N":
            return _Cabecalho(i, {c: pos for c, (_, pos) in _COLUNAS.items()}, None,
                              [c for c in _COLUNAS if c != "ordem"])
    return None


def _ano(valor) -> str | None:
    """Cabeçalho da matriz de anos: "07"/24 → "2007"/"2024"; "2024" fica; o resto não é ano."""
    texto = str(valor).strip() if valor is not None else ""
    if texto.isdigit() and len(texto) == 4:
        return texto
    if texto.isdigit() and len(texto) <= 2:
        return f"20{texto.zfill(2)}"
    return None


def _titulo(linhas: list[tuple]) -> str:
    for linha in linhas:
        for valor in linha or ():
            if valor and TITULO_PADRAO in str(valor):
                return espacos_normalizados(valor)
    return TITULO_PADRAO


def ler_aba(chave: str, planilha) -> TabelaDicionario:
    linhas = list(planilha.iter_rows(values_only=True))
    aba = str(planilha.title)
    cab = localizar_cabecalho(linhas)
    if cab is None:
        raise EntradaInvalida(
            f'Aba "{aba}" do dicionário: linha de cabeçalho não encontrada (esperada uma linha '
            'com "N", "Nome da Variável" e "Descrição da Variável").')
    col = cab.colunas
    alertas: list[str] = []
    if cab.por_posicao:
        alertas.append("coluna(s) sem cabeçalho reconhecível, lidas pela posição do layout "
                       f"2022-2025: {', '.join(cab.por_posicao)}")

    linha_anos = linhas[cab.linha + 1] if cab.linha + 1 < len(linhas) else ()
    colunas_ano: list[tuple[int, str]] = []
    j = col["anos"]
    while j < len(linha_anos) and (cab.notas is None or j < cab.notas) and (ano := _ano(linha_anos[j])):
        colunas_ano.append((j, ano))
        j += 1
    coluna_notas = cab.notas if cab.notas is not None else j
    if not colunas_ano:
        alertas.append('matriz "Coleta por ano" vazia ou ilegível; o universo e a descontinuidade '
                       "das variáveis ficam sem fonte")

    def celula(linha: tuple, coluna: str | int):
        i = col[coluna] if isinstance(coluna, str) else coluna
        return linha[i] if i < len(linha) else None

    variaveis = []
    for linha in linhas[cab.linha + 2:]:
        if not linha or not isinstance(celula(linha, "ordem"), (int, float)):
            continue
        nome = str(celula(linha, "nome") or "").strip()
        if not nome:
            continue
        rotulos, notas_aplicabilidade = parse_categoria(celula(linha, "categoria"))
        notas = celula(linha, coluna_notas)
        tipo, tamanho = celula(linha, "tipo"), celula(linha, "tamanho")
        variaveis.append(Variavel(
            ordem=int(celula(linha, "ordem")),
            nome=nome,
            descricao=espacos_normalizados(celula(linha, "descricao") or ""),
            tipo=str(tipo).strip() if tipo else "Num",
            tamanho=tamanho if isinstance(tamanho, (int, float)) else None,
            rotulos_valor=rotulos,
            notas_aplicabilidade=notas_aplicabilidade,
            anos_coleta={
                ano: (str(v).strip().lower() if (v := celula(linha, i)) is not None else None)
                for i, ano in colunas_ano
            },
            notas=(espacos_normalizados(notas) or None) if notas else None,
        ))

    tabela = TabelaDicionario(
        chave=chave,
        titulo=_titulo(linhas[:cab.linha]),
        variaveis=variaveis,
        ano_dicionario=colunas_ano[-1][1] if colunas_ano else None,
        aba=aba,
        alertas=alertas + verificar_plausibilidade(variaveis),
    )
    for alerta in tabela.alertas:
        log.warning('Aba "%s" do dicionário: %s.', aba.strip(), alerta)
    return tabela


def verificar_plausibilidade(variaveis: list[Variavel]) -> list[str]:
    """O que, numa aba lida sem erro, indica leitura errada ou formato novo."""
    alertas = []
    if not variaveis:
        alertas.append("nenhuma variável lida (aba vazia, truncada ou com layout novo)")
    contagem: dict[str, int] = {}
    for v in variaveis:
        contagem[v.nome] = contagem.get(v.nome, 0) + 1
    if duplicadas := sorted(n for n, k in contagem.items() if k > 1):
        alertas.append(f"{len(duplicadas)} nome(s) de variável repetido(s): {_amostra(duplicadas)}")
    if estranhos := sorted({v.tipo for v in variaveis} - TIPOS_CONHECIDOS):
        alertas.append(f"tipo(s) fora de {'/'.join(sorted(TIPOS_CONHECIDOS))}: {_amostra(estranhos)}")
    if suspeitas := [v.nome for v in variaveis
                     if any(_CODIGO_OUTRO_FORMATO_RE.match(n) for n in v.notas_aplicabilidade)]:
        alertas.append(f"{len(suspeitas)} variável(is) com categoria em formato não reconhecido "
                       f'(esperado "1 - Rótulo"), lida(s) como nota: {_amostra(suspeitas)}')
    return alertas


def _amostra(itens: list[str], n: int = 5) -> str:
    extra = len(itens) - n
    return ", ".join(itens[:n]) + (f" (+{extra})" if extra > 0 else "")


def ler_dicionario(caminho: Path) -> dict[str, TabelaDicionario]:
    """Todas as abas reconhecidas, na ordem canônica das tabelas.

    Abas não reconhecidas são avisadas e ignoradas.
    """
    import openpyxl

    wb = openpyxl.load_workbook(caminho, data_only=True)
    abas: dict[str, str] = {}
    for nome_aba in wb.sheetnames:
        if tabela := identificar_tabela(nome_aba.strip()):
            abas.setdefault(tabela, nome_aba)
        else:
            log.warning('Aba "%s" não reconhecida como tabela do Censo; ignorando.', nome_aba)
    return {chave: ler_aba(chave, wb[abas[chave]]) for chave in CHAVES if chave in abas}


def tabelas_do_dicionario(fonte) -> list[str]:
    """Tabelas com aba no dicionário, em ordem canônica, lendo só os nomes das abas.

    `fonte`: caminho, `bytes` ou file-like. Arquivo ilegível → lista vazia.
    """
    import openpyxl

    if isinstance(fonte, (bytes, bytearray, memoryview)):
        fonte = io.BytesIO(bytes(fonte))
    try:
        wb = openpyxl.load_workbook(fonte, read_only=True)
    except Exception:
        return []
    try:
        achadas = {t for aba in wb.sheetnames if (t := identificar_tabela(aba.strip()))}
    finally:
        wb.close()
    return [t for t in CHAVES if t in achadas]
