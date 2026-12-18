"""Relatório de reconhecimento de um pacote de insumos, antes de processar.

Diz o que cada arquivo e cada aba do dicionário viraram e, principalmente, o
que ficou de fora e por quê. É o instrumento para conferir um pacote de um
ano novo: a interface o mostra antes do botão Processar, e a CLI o imprime
com `python -m censo_etl reconhecer`.

Lê só os nomes dos arquivos, o dicionário e a 1ª linha de cada CSV, que é
conferida com as variáveis do dicionário. PDFs não são abertos, então um
Caderno que só se reconhece pelo texto da 1ª página aparece aqui como
"não encontrado pelo nome" e é procurado de novo no processamento.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from censo_etl.dicionario import AbaDescoberta, abas_do_dicionario
from censo_etl.edicao import detectar_ano_em_cascata
from censo_etl.insumos import (
    EXTENSOES_DICIONARIO,
    classificar_nomes,
    ler_membro_zip,
    listar_zip,
    primeira_linha_zip,
)
from censo_etl.leitura_csv import cabecalho_de_bytes, identificar_tabela_por_cabecalho
from censo_etl.nomes import (
    ASSINATURA_QUESTIONARIO,
    identificar_tabela,
    melhor_assinatura,
    nome_nao_e_caderno,
    pontuar_caderno,
    pontuar_dicionario,
)
from censo_etl.tabelas import POR_CHAVE

DICIONARIO = "Dicionário"
ABA = "Aba do dicionário"
CADERNO = "Caderno de Conceitos"
QUESTIONARIO = "Questionário"
CSV = "CSV de dados"
OUTRO = "Outro arquivo"


@dataclass
class Item:
    tipo: str
    nome: str                   # como o usuário o reconhece (caminho legível no pacote)
    destino: str                # o que virou, ou "—"
    usado: bool
    motivo: str
    pontos: float | None = None


@dataclass
class Reconhecimento:
    itens: list[Item] = field(default_factory=list)
    ano: str | None = None
    alertas: list[str] = field(default_factory=list)   # problemas do pacote como um todo
    notas: list[str] = field(default_factory=list)     # informação, sem problema

    @property
    def ignorados(self) -> list[Item]:
        return [i for i in self.itens if not i.usado]

    @property
    def tabelas_novas(self) -> list[Item]:
        return [i for i in self.itens if i.tipo == ABA and i.usado and "tabela nova" in i.motivo]

    def como_texto(self) -> str:
        linhas = [f"Edição: {self.ano or 'não determinada'}"]
        linhas += [f"[aviso] {a}" for a in self.alertas]
        linhas += [f"[info] {n}" for n in self.notas]
        tipo_atual = None
        for i in self.itens:
            if i.tipo != tipo_atual:
                tipo_atual = i.tipo
                linhas.append(f"\n{i.tipo}:")
            marca = "usado   " if i.usado else "ignorado"
            pontos = f" [{i.pontos:.2f}]" if i.pontos is not None else ""
            destino = f" → {i.destino}" if i.destino != "—" else ""
            linhas.append(f"  {marca}  {i.nome}{destino}{pontos} — {i.motivo}")
        return "\n".join(linhas)


def reconhecer_zip(arquivo, abas: list[AbaDescoberta] | None = None) -> Reconhecimento | None:
    """Relatório de um .zip (caminho ou file-like). None se o zip for ilegível."""
    nomes = listar_zip(arquivo)
    if nomes is None:
        return None
    pacote = Path(str(getattr(arquivo, "name", arquivo))).name
    return reconhecer_nomes(nomes, lambda n: ler_membro_zip(arquivo, n), pacote, abas,
                            primeira_linha=lambda n: primeira_linha_zip(arquivo, n))


def reconhecer_pasta(raiz: Path, abas: list[AbaDescoberta] | None = None) -> Reconhecimento:
    """Relatório de uma árvore de arquivos já extraída."""
    relativos = {str(p.relative_to(raiz)): str(p.relative_to(raiz))
                 for p in sorted(raiz.rglob("*")) if p.is_file()}
    def primeira_linha(nome: str) -> bytes:
        with open(raiz / nome, "rb") as fh:
            return fh.readline(1 << 20)

    return reconhecer_nomes(relativos, lambda n: (raiz / n).read_bytes(), raiz.name, abas,
                            primeira_linha=primeira_linha)


def reconhecer_nomes(
    nomes: dict[str, str] | list[str],
    ler: Callable[[str], bytes | None],
    pacote: str | None = None,
    abas: list[AbaDescoberta] | None = None,
    *,
    julgar_caderno: bool = True,
    primeira_linha: Callable[[str], bytes | None] | None = None,
) -> Reconhecimento:
    """Núcleo do relatório.

    `nomes`: nomes internos (lista) ou `{interno: legível}`; `ler` devolve os
    bytes de um nome interno; `abas`, se já calculadas, evitam reler o dicionário.
    `julgar_caderno=False` quando o Caderno foi indicado à mão (arquivos separados).
    `primeira_linha` devolve a 1ª linha de um CSV; sem ela, os CSVs não são conferidos.
    """
    legivel = nomes if isinstance(nomes, dict) else {n: n for n in nomes}
    achados = classificar_nomes(list(legivel))
    r = Reconhecimento()

    _planilhas(r, legivel, achados.dicionario)
    abas = _abas(r, achados.dicionario, ler, abas)
    if julgar_caderno:
        _caderno(r, legivel, achados)
    _questionarios(r, legivel, achados.questionarios, {d.chave: d.rotulo for d in abas if d.chave})
    _conferir_csvs(r, legivel, achados.csvs, abas, primeira_linha)
    usados = {achados.dicionario, achados.caderno, *achados.questionarios}
    for interno, nome in legivel.items():
        if interno in usados or interno.lower().endswith((*EXTENSOES_DICIONARIO, ".pdf", ".csv")):
            continue
        r.itens.append(Item(OUTRO, nome, "—", False, "não é insumo do serviço"))

    if achados.dicionario:
        outros = [achados.caderno, *achados.questionarios, pacote]
        r.ano = detectar_ano_em_cascata(Path(achados.dicionario), [n for n in outros if n])
        for d in abas:
            if d.chave and r.ano and d.ano_matriz and d.ano_matriz != r.ano:
                r.alertas.append(f'Aba "{d.aba.strip()}": a matriz "Coleta por ano" termina em '
                                 f"{d.ano_matriz}, mas o pacote parece ser de {r.ano}.")
    ordem = [DICIONARIO, ABA, CADERNO, QUESTIONARIO, CSV, OUTRO]
    r.itens.sort(key=lambda i: (ordem.index(i.tipo), not i.usado))
    return r


def _planilhas(r: Reconhecimento, legivel: dict[str, str], dicionario: str | None) -> None:
    for interno, nome in legivel.items():
        if not interno.lower().endswith(EXTENSOES_DICIONARIO):
            continue
        if interno == dicionario:
            pontos = pontuar_dicionario(interno)
            motivo = ('nome contém "dicionário"' if pontos else
                      "única planilha do pacote (nenhuma se diz dicionário)")
            r.itens.append(Item(DICIONARIO, nome, "dicionário de variáveis", True, motivo, pontos or None))
            if interno.lower().endswith(".xls"):
                r.alertas.append(f'O dicionário "{Path(nome).name}" está no formato .xls, que não é '
                                 "lido: abra no Excel e salve como .xlsx.")
        elif Path(interno).name.startswith("~$"):
            r.itens.append(Item(DICIONARIO, nome, "—", False, "arquivo temporário do Excel (~$)"))
        else:
            r.itens.append(Item(DICIONARIO, nome, "—", False,
                                f'outra planilha; o dicionário escolhido é "{Path(legivel[dicionario]).name}"'
                                if dicionario else "planilha não reconhecida como dicionário"))
    if dicionario is None:
        r.alertas.append("Nenhum dicionário encontrado: é esperado um .xlsx com \"dicionário\" no "
                         "nome, ou um único .xlsx no pacote. Sem ele não há o que processar.")


def _abas(r: Reconhecimento, dicionario: str | None, ler, abas) -> list[AbaDescoberta]:
    """Itens das abas; devolve as abas descobertas ([] sem dicionário legível)."""
    if dicionario is None:
        return []
    if abas is None:
        conteudo = ler(dicionario)
        abas = abas_do_dicionario(conteudo) if conteudo is not None else None
    if abas is None:
        r.alertas.append("O dicionário não pôde ser lido (arquivo corrompido ou não é .xlsx).")
        return []
    for d in abas:
        if d.chave is None:
            r.itens.append(Item(ABA, d.aba.strip(), "—", False, d.motivo))
            continue
        motivo = f"{d.motivo}; {d.n_variaveis} variável(is)"
        if not d.conhecida:
            motivo += ("; tabela nova, sem questionário nem seções do Caderno associados "
                       "(acrescente um apelido em censo_etl/tabelas.py se ela equivaler a uma conhecida)")
        r.itens.append(Item(ABA, d.aba.strip(), f"{d.rotulo} ({d.fid})", True, motivo))
    if not any(d.chave for d in abas):
        r.alertas.append("Nenhuma aba do dicionário tem o layout de dicionário de variáveis "
                         "(linha com N, Nome da Variável e Descrição).")
    return abas


def _caderno(r: Reconhecimento, legivel: dict[str, str], achados) -> None:
    """O Caderno, os PDFs que não são Caderno nem questionário e o alerta de ausência."""
    outros = [n for n in legivel if n.lower().endswith(".pdf")
              and n not in achados.questionarios and n != achados.caderno]
    for n in outros:
        motivo = ("documento complementar ou leia-me (pelo nome)" if nome_nao_e_caderno(n)
                  else "nome não indica Caderno nem questionário")
        r.itens.append(Item(OUTRO, legivel[n], "—", False, motivo))
    if achados.caderno:
        r.itens.append(Item(CADERNO, legivel[achados.caderno], "Caderno de Conceitos", True,
                            "nome indica o Caderno de Conceitos", pontuar_caderno(achados.caderno)))
        return
    candidatos = [n for n in outros if not nome_nao_e_caderno(n)]
    if candidatos:
        r.alertas.append("Caderno de Conceitos não encontrado pelo nome. No processamento, a 1ª "
                         f"página de {len(candidatos)} PDF(s) não classificado(s) será conferida; "
                         "se nenhum for o Caderno, var_concept, var_txt e var_qstn_ivuinstr ficam vazios.")
    else:
        r.alertas.append("Caderno de Conceitos ausente: var_concept, var_txt e var_qstn_ivuinstr "
                         "ficarão vazios.")


def _questionarios(r: Reconhecimento, legivel: dict[str, str], pdfs: list[str], tabelas: dict[str, str]) -> None:
    """O PDF de maior pontuação de cada tabela é o usado (como em localizar_questionario).

    `tabelas`: chave → nome da tabela no dicionário desta edição."""
    melhor: dict[str, tuple[str, float]] = {}
    pontos_de: dict[str, tuple[str, float]] = {}
    for pdf in pdfs:
        for chave, assinatura in ASSINATURA_QUESTIONARIO.items():
            _, p = melhor_assinatura(Path(pdf).name, {chave: assinatura})
            if p and p > melhor.get(chave, ("", 0.0))[1]:
                melhor[chave] = (pdf, p)
        pontos_de[pdf] = melhor_assinatura(Path(pdf).name, ASSINATURA_QUESTIONARIO)
    for pdf in pdfs:
        servidas = [c for c, (p, _) in melhor.items() if p == pdf]
        com_tabela = [c for c in servidas if c in tabelas]
        chave, pontos = pontos_de[pdf]
        if com_tabela:
            r.itens.append(Item(QUESTIONARIO, legivel[pdf], ", ".join(tabelas[c] for c in com_tabela),
                                True, "nome casa com o questionário da tabela", pontos))
        elif servidas:
            rotulos = ", ".join(POR_CHAVE[c].rotulo for c in servidas)
            r.itens.append(Item(QUESTIONARIO, legivel[pdf], "—", False,
                                f"questionário de {rotulos}, mas o dicionário desta edição não tem essa tabela",
                                pontos))
        else:
            vencedor, p_vencedor = melhor[chave]
            r.itens.append(Item(QUESTIONARIO, legivel[pdf], "—", False,
                                f'o questionário de {POR_CHAVE[chave].rotulo} é "{Path(legivel[vencedor]).name}" '
                                f"({p_vencedor:.2f} contra {pontos:.2f})", pontos))


def _conferir_csvs(r: Reconhecimento, legivel: dict[str, str], csvs: list[str],
                   abas: list[AbaDescoberta], primeira_linha) -> None:
    """Cabeçalho de cada CSV contra as variáveis da tabela correspondente.

    Variável do dicionário ausente do CSV só é alerta se a matriz "Coleta por
    ano" a dá como coletada no ano: as marcadas "n" estão descontinuadas, e é
    esperado que não estejam nos dados.
    """
    if not csvs:
        r.notas.append("O pacote não traz CSVs de dados: a conferência do dicionário com os "
                       "dados não foi feita.")
        return
    tabelas = {d.chave: d for d in abas if d.chave}
    variaveis = {c: {v.upper() for v in d.variaveis} for c, d in tabelas.items()}
    conferidas: set[str] = set()
    for interno in csvs:
        nome, arquivo = legivel[interno], Path(legivel[interno]).name
        linha = primeira_linha(interno) if primeira_linha and tabelas else None
        colunas = cabecalho_de_bytes(linha) if linha else []
        if not colunas:
            motivo = "microdados não são lidos pelo serviço"
            if primeira_linha and tabelas:
                motivo += "; cabeçalho vazio ou ilegível"
            r.itens.append(Item(CSV, nome, "—", False, motivo))
            continue
        por_conteudo, pontos = identificar_tabela_por_cabecalho(colunas, variaveis)
        por_nome = identificar_tabela(arquivo)
        chave = por_conteudo or (por_nome if por_nome in tabelas else None)
        if chave is None:
            r.itens.append(Item(CSV, nome, "—", False, f"cabeçalho de {len(colunas)} coluna(s) não "
                                                       "corresponde a nenhuma tabela do dicionário"))
            r.alertas.append(f'O CSV "{arquivo}" não corresponde a nenhuma tabela do dicionário: '
                             "os dados dele ficariam sem metadado.")
            continue
        d = tabelas[chave]
        conferidas.add(chave)
        cols = set(colunas)
        faltam = [v for v in d.variaveis if v.upper() not in cols]
        coletadas = [v for v in faltam if d.variaveis[v] == "s"]
        sobram = sorted(cols - variaveis[chave])
        partes = [f"só o cabeçalho é lido, para conferir o dicionário: {len(cols)} coluna(s)"]
        if faltam:
            partes.append(f"{len(faltam)} variável(is) do dicionário fora do CSV, "
                          f"{len(faltam) - len(coletadas)} delas não coletada(s) em {d.ano_matriz}")
        if sobram:
            partes.append(f"{len(sobram)} coluna(s) fora do dicionário")
        r.itens.append(Item(CSV, nome, d.rotulo, False, "; ".join(partes),
                            round(pontos, 2) if por_conteudo else None))
        if coletadas:
            r.alertas.append(f"{d.rotulo}: {len(coletadas)} variável(is) que o dicionário dá como "
                             f'coletada(s) em {d.ano_matriz} não está(ão) no CSV "{arquivo}": '
                             f"{_amostra(coletadas)}. O JSON vai descrevê-las, mas os dados não as trazem.")
        if sobram:
            r.alertas.append(f'{d.rotulo}: {len(sobram)} coluna(s) do CSV "{arquivo}" não está(ão) no '
                             f"dicionário: {_amostra(sobram)}. Elas ficariam sem metadado.")
    if primeira_linha is not None:
        for c, d in tabelas.items():
            if c not in conferidas:
                r.notas.append(f"{d.rotulo}: nenhum CSV do pacote corresponde a esta tabela; a "
                               "conferência com os dados não foi feita.")


def _amostra(itens: list[str], n: int = 5) -> str:
    extra = len(itens) - n
    return ", ".join(itens[:n]) + (f" (+{extra})" if extra > 0 else "")
