"""Relatório de reconhecimento do pacote: o que cada arquivo e aba virou, e o que ficou de fora."""
import io
import zipfile

import openpyxl

from censo_etl.insumos import nome_legivel
from censo_etl.reconhecimento import (
    ABA,
    CADERNO,
    CSV,
    DICIONARIO,
    OUTRO,
    QUESTIONARIO,
    reconhecer_nomes,
    reconhecer_zip,
)

_CAB = ["N", "Nome da Variável", "Descrição", "Tipo", "Tam.(1)", "Categoria", "Coleta por ano"]


def _dicionario(abas: dict[str, int], ano_matriz: int = 26) -> bytes:
    """Planilha com `abas` → nº de variáveis (0 = aba sem cabeçalho)."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for titulo, n in abas.items():
        ws = wb.create_sheet(titulo)
        if n:
            ws.append(_CAB)
            ws.append([None] * 6 + [ano_matriz])
            for i in range(1, n + 1):
                ws.append([i, f"V{i}", "d", "Num", 1, None, "s"])
        else:
            ws.append(["Legenda"])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _zip(arquivos: dict[str, bytes]) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for nome, conteudo in arquivos.items():
            zf.writestr(nome, conteudo)
    buffer.seek(0)
    buffer.name = "pacote_2026.zip"
    return buffer


def _por_nome(relatorio):
    return {i.nome: i for i in relatorio.itens}


def test_pacote_de_ano_novo():
    pacote = _zip({
        "dicionario/dicionario_dados_2026.xlsx": _dicionario(
            {"Tabela_de_Escola": 3, "Tabela_de_Avaliação": 2, "Legenda": 0}),
        "dicionario/~$dicionario_dados_2026.xlsx": b"",
        "leiame/caderno_de_conceitos_2026.pdf": b"",
        "leiame/leia-me.pdf": b"",
        "quest/Escola 2026.pdf": b"",
        "quest/Escola Nova 2026.pdf": b"",
        "quest/Aluno 2026.pdf": b"",
        "dados/tabela_escola_2026.csv": b"",
        "dados/md5.txt": b"",
    })
    r = reconhecer_zip(pacote)
    assert r.ano == "2026" and r.alertas == []
    itens = _por_nome(r)

    assert itens["dicionario/dicionario_dados_2026.xlsx"].usado
    assert itens["dicionario/~$dicionario_dados_2026.xlsx"].motivo == "arquivo temporário do Excel (~$)"
    assert (itens["Tabela_de_Escola"].destino, itens["Tabela_de_Escola"].usado) == ("Tabela de Escola (F1)", True)
    assert itens["Tabela_de_Avaliação"].destino == "Tabela de Avaliação (F7)"
    assert [i.nome for i in r.tabelas_novas] == ["Tabela_de_Avaliação"]
    assert itens["Legenda"].motivo == "sem linha de cabeçalho de dicionário" and not itens["Legenda"].usado
    assert itens["leiame/caderno_de_conceitos_2026.pdf"].tipo == CADERNO
    assert itens["leiame/leia-me.pdf"].motivo == "documento complementar ou leia-me (pelo nome)"
    assert itens["quest/Escola 2026.pdf"].destino == "Tabela de Escola"
    assert itens["quest/Escola Nova 2026.pdf"].motivo == (
        'o questionário de Escola é "Escola 2026.pdf" (1.00 contra 0.50)')
    assert itens["quest/Aluno 2026.pdf"].motivo == (
        "questionário de Matrícula, mas o dicionário desta edição não tem essa tabela")
    assert itens["dados/tabela_escola_2026.csv"].tipo == CSV
    assert itens["dados/md5.txt"].tipo == OUTRO
    # Ordem de leitura: por tipo, usados antes dos ignorados.
    assert [i.tipo for i in r.itens][:4] == [DICIONARIO, DICIONARIO, ABA, ABA]
    assert r.itens[-1].tipo == OUTRO and QUESTIONARIO in [i.tipo for i in r.itens]
    assert "ignorado  quest/Escola Nova 2026.pdf" in r.como_texto()


def test_alertas_do_pacote():
    sem_dicionario = reconhecer_zip(_zip({"a.pdf": b""}))
    assert sem_dicionario.alertas[0].startswith("Nenhum dicionário encontrado")

    sem_caderno = reconhecer_zip(_zip({"dicionario_2026.xlsx": _dicionario({"Tabela_de_Escola": 1}),
                                       "Escola 2026.pdf": b"", "leia-me.pdf": b""}))
    assert sem_caderno.alertas == [
        "Caderno de Conceitos ausente: var_concept, var_txt e var_qstn_ivuinstr ficarão vazios."]

    pdf_sem_nome_claro = reconhecer_zip(_zip({"dicionario_2026.xlsx": _dicionario({"Tabela_de_Escola": 1}),
                                              "documento.pdf": b""}))
    assert pdf_sem_nome_claro.alertas[0].startswith("Caderno de Conceitos não encontrado pelo nome")

    matriz_velha = reconhecer_zip(_zip({"dicionario_2026.xlsx": _dicionario({"Tabela_de_Escola": 1}, 25),
                                        "caderno_de_conceitos.pdf": b""}))
    assert matriz_velha.alertas == ['Aba "Tabela_de_Escola": a matriz "Coleta por ano" termina em 2025, '
                                    "mas o pacote parece ser de 2026."]

    so_legenda = reconhecer_zip(_zip({"dicionario.xlsx": _dicionario({"Legenda": 0}),
                                      "caderno_de_conceitos.pdf": b""}))
    assert so_legenda.alertas[0].startswith("Nenhuma aba do dicionário tem o layout")

    assert reconhecer_zip(io.BytesIO(b"lixo")) is None


def test_caderno_indicado_a_mao_nao_e_julgado():
    conteudo = _dicionario({"Tabela_de_Escola": 1})
    r = reconhecer_nomes(["meu_dicionario.xlsx"], lambda nome: conteudo, julgar_caderno=False)
    assert r.alertas == [] and [i.tipo for i in r.itens] == [DICIONARIO, ABA]


def test_nome_cp850_sem_marca_de_utf8_fica_legivel():
    """Pacotes de 2022 e 2023: "Educação" gravado em CP850 aparecia como "Educaç╞o"."""
    info = zipfile.ZipInfo("Educação Básica/dicionário.xlsx".encode("cp850").decode("cp437"))
    info.flag_bits = 0
    assert info.filename == "Educaç╞o Bísica/dicion╡rio.xlsx" or "╞" in info.filename
    assert nome_legivel(info) == "Educação Básica/dicionário.xlsx"
    utf8 = zipfile.ZipInfo("Educação.xlsx")
    utf8.flag_bits = 0x800
    assert nome_legivel(utf8) == "Educação.xlsx"


def test_csv_conferido_com_o_dicionario():
    """Só divergência que a matriz de anos não explica vira alerta."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tabela_de_Escola"
    ws.append(_CAB)
    ws.append([None] * 6 + [25, 26])
    for i, (nome, situacao) in enumerate([("CO_ENTIDADE", "s"), ("IN_AGUA", "s"),
                                          ("IN_ANTIGA", "n"), ("IN_SUMIU", "s")], start=1):
        ws.append([i, nome, "d", "Num", 1, None, "s", situacao])
    planilha = io.BytesIO()
    wb.save(planilha)
    pacote = _zip({
        "dicionario_2026.xlsx": planilha.getvalue(),
        "caderno_de_conceitos.pdf": b"",
        "dados/escola_2026.csv": b'"CO_ENTIDADE";"IN_AGUA";"IN_NOVA"\r\n1;0;1\r\n',
        "dados/outra_coisa.csv": b"X,Y,Z\n1,2,3\n",
    })
    r = reconhecer_zip(pacote)
    assert r.alertas == [
        'Tabela de Escola: 1 variável(is) que o dicionário dá como coletada(s) em 2026 não está(ão) no CSV '
        '"escola_2026.csv": IN_SUMIU. O JSON vai descrevê-las, mas os dados não as trazem.',
        'Tabela de Escola: 1 coluna(s) do CSV "escola_2026.csv" não está(ão) no dicionário: IN_NOVA. '
        "Elas ficariam sem metadado.",
        'O CSV "outra_coisa.csv" não corresponde a nenhuma tabela do dicionário: os dados dele '
        "ficariam sem metadado.",
    ]
    item = _por_nome(r)["dados/escola_2026.csv"]
    assert (item.destino, item.usado) == ("Tabela de Escola", False)
    assert item.motivo == ("só o cabeçalho é lido, para conferir o dicionário: 3 coluna(s); 2 variável(is) "
                           "do dicionário fora do CSV, 1 delas não coletada(s) em 2026; "
                           "1 coluna(s) fora do dicionário")


def test_conferencia_pulada_sem_csv_ou_sem_correspondente():
    sem_csv = reconhecer_zip(_zip({"dicionario_2026.xlsx": _dicionario({"Tabela_de_Escola": 1}),
                                   "caderno_de_conceitos.pdf": b""}))
    assert sem_csv.notas == ["O pacote não traz CSVs de dados: a conferência do dicionário com os "
                             "dados não foi feita."]
    so_um = reconhecer_zip(_zip({
        "dicionario_2026.xlsx": _dicionario({"Tabela_de_Escola": 2, "Tabela_de_Turma": 1}),
        "caderno_de_conceitos.pdf": b"",
        "escola.csv": b"V1;V2\n"}))
    assert so_um.alertas == []
    assert so_um.notas == ["Tabela de Turma: nenhum CSV do pacote corresponde a esta tabela; a conferência "
                           "com os dados não foi feita."]
