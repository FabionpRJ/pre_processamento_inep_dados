import pytest

from censo_etl.dicionario import ler_dicionario, parse_categoria, tabelas_do_dicionario


def test_parse_categoria():
    rotulos, notas = parse_categoria(
        "1 - Federal\n2 - Estadual\n  e Municipal\n- Não se aplica a extintas\n-1 - Negativo\n\n")
    assert rotulos == {1: "Federal", 2: "Estadual e Municipal", -1: "Negativo"}
    assert notas == ["Não se aplica a extintas"]


def test_parse_categoria_texto_solto_vira_nota():
    assert parse_categoria("Texto livre\ncontinua") == ({}, ["Texto livre continua"])
    assert parse_categoria(None) == ({}, [])


def test_ler_dicionario(dicionario_minimo, caplog):
    tabelas = ler_dicionario(dicionario_minimo)
    assert list(tabelas) == ["escola"]
    assert "Legenda" in caplog.text
    escola = tabelas["escola"]
    assert escola.titulo == "Dicionário de Variáveis - Tabela de Escola"
    assert escola.ano_dicionario == "2025"
    nomes = [v.nome for v in escola.variaveis]
    assert nomes == ["NU_ANO_CENSO", "TP_DEPENDENCIA", "DS_ENDERECO", "LATITUDE"]
    tp = escola.variaveis[1]
    assert tp.descricao == "Dependência"
    assert tp.rotulos_valor == {1: "Federal", 2: "Estadual continuação", 9: "Não informado"}
    assert tp.anos_coleta == {"2024": "s", "2025": "s"}
    assert tp.notas == "Nota importante"
    assert escola.variaveis[0].descricao == "Ano do Censo"
    assert escola.variaveis[2].notas_aplicabilidade == ["Não se aplica a escolas extintas"]
    assert escola.variaveis[3].anos_coleta == {"2024": None, "2025": "s"}


def test_tabelas_do_dicionario(dicionario_minimo):
    assert tabelas_do_dicionario(dicionario_minimo) == ["escola"]
    assert tabelas_do_dicionario(dicionario_minimo.read_bytes()) == ["escola"]
    with open(dicionario_minimo, "rb") as fh:
        assert tabelas_do_dicionario(fh) == ["escola"]
    assert tabelas_do_dicionario(b"isto nao e um xlsx") == []


def _aba(linhas, titulo="Tabela_de_Escola"):
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = titulo
    for linha in linhas:
        ws.append(linha)
    return ws


def test_colunas_pelo_cabecalho_em_outra_linha_e_ordem():
    """Cabeçalho mais abaixo, colunas trocadas, nomes alternativos e anos com 4 dígitos."""
    from censo_etl.dicionario import ler_aba

    ws = _aba([
        ["Legenda"], [], [], [], [], [], [], [],
        ["Nome da Variável", "Nº", "Tipo", "Descrição", "Categorias", "Tamanho",
         "Coleta por ano", None, "Notas Importantes"],
        [None, None, None, None, None, None, "2024", "2025", None],
        ["TP_X", 1, "Num", "Tipo de X", "1 - Sim\n0 - Não", 1, "s", "s", "nota"],
    ])
    t = ler_aba("escola", ws)
    v = t.variaveis[0]
    assert (v.ordem, v.nome, v.descricao, v.tipo, v.tamanho) == (1, "TP_X", "Tipo de X", "Num", 1)
    assert v.rotulos_valor == {1: "Sim", 0: "Não"}
    assert v.anos_coleta == {"2024": "s", "2025": "s"}
    assert v.notas == "nota"
    assert t.ano_dicionario == "2025" and t.alertas == []


def test_coluna_sem_cabecalho_reconhecivel_e_lida_pela_posicao_com_alerta(caplog):
    from censo_etl.dicionario import ler_aba

    ws = _aba([
        ["N", "Nome da Variável", "Descrição", "Tipo", "Tam.(1)", "Valores possíveis", "Coleta por ano"],
        [None, None, None, None, None, None, 25],
        [1, "TP_X", "Tipo de X", "Num", 1, "1 - Sim", "s"],
    ])
    t = ler_aba("escola", ws)
    assert t.variaveis[0].rotulos_valor == {1: "Sim"}
    assert t.alertas == ["coluna(s) sem cabeçalho reconhecível, lidas pela posição do layout "
                         "2022-2025: categoria"]
    assert 'Aba "Tabela_de_Escola" do dicionário: coluna(s) sem cabeçalho' in caplog.text


def test_alertas_de_plausibilidade():
    from censo_etl.dicionario import ler_aba

    cab = ["N", "Nome da Variável", "Descrição", "Tipo", "Tam.(1)", "Categoria", "Coleta por ano"]
    ws = _aba([
        cab, [None] * 6 + [25],
        [1, "A", "a", "Num", 1, "1 = Sim\n2 = Não", "s"],
        [2, "A", "a de novo", "Inteiro", 1, None, "s"],
    ])
    alertas = ler_aba("escola", ws).alertas
    assert alertas == [
        "1 nome(s) de variável repetido(s): A",
        "tipo(s) fora de Char/Data/Num: Inteiro",
        '1 variável(is) com categoria em formato não reconhecido (esperado "1 - Rótulo"), '
        "lida(s) como nota: A",
    ]
    assert ler_aba("escola", _aba([cab, [None] * 6 + [25]])).alertas == [
        "nenhuma variável lida (aba vazia, truncada ou com layout novo)"]


def test_aba_sem_cabecalho_diz_qual_aba():
    import pytest

    from censo_etl.dicionario import ler_aba
    from censo_etl.erros import EntradaInvalida

    with pytest.raises(EntradaInvalida, match='Aba "Notas" do dicionário: linha de cabeçalho'):
        ler_aba("escola", _aba([["texto solto"], [1, 2, 3]], titulo="Notas"))


_CAB = ["N", "Nome da Variável", "Descrição", "Tipo", "Tam.(1)", "Categoria", "Coleta por ano"]


def _planilha(caminho, abas: dict[str, list]):
    import openpyxl

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for titulo, linhas in abas.items():
        ws = wb.create_sheet(titulo)
        for linha in linhas:
            ws.append(linha)
    wb.save(caminho)
    return caminho


def _tabela(titulo: str, *nomes: str) -> list:
    return [[titulo], _CAB, [None] * 6 + [26],
            *[[i, n, f"desc {n}", "Num", 1, None, "s"] for i, n in enumerate(nomes, start=1)]]


def test_tabelas_descobertas_pelo_dicionario(tmp_path, caplog):
    """Aba que não casa com o registro vira tabela nova; a que não é tabela fica de fora."""
    from censo_etl.dicionario import abas_do_dicionario, ler_dicionario, tabelas_do_dicionario

    caminho = _planilha(tmp_path / "dicionario_2026.xlsx", {
        "Legenda": [["Variável nova"], ["Descontinuidade"]],
        "Tabela_de_Avaliação": _tabela("Dicionário de Variáveis - Tabela de Avaliação", "NOTA"),
        "Tabela_de_Escola": _tabela("Dicionário de Variáveis - Tabela de Escola", "CO_ENTIDADE"),
        "microdados_unidade_coleta": _tabela("", "CO_ENTIDADE", "QT_X"),
        "Vazia": [_CAB, [None] * 6 + [26]],
    })
    tabelas = ler_dicionario(caminho)
    assert [(c, t.fid, t.rotulo, len(t.variaveis)) for c, t in tabelas.items()] == [
        ("escola", "F1", "Tabela de Escola", 1),          # conhecidas primeiro; nome = aba
        ("avaliacao", "F7", "Tabela de Avaliação", 1),             # novas na ordem do dicionário
        ("unidade_coleta", "F8", "microdados unidade coleta", 2),    # apelido de Escola, mas Escola já veio
    ]
    assert tabelas_do_dicionario(caminho) == list(tabelas)
    assert 'Aba "Legenda" do dicionário ignorada: sem linha de cabeçalho' in caplog.text
    assert 'Aba "Vazia" do dicionário ignorada: cabeçalho de dicionário, mas nenhuma variável' in caplog.text
    assert 'vira a tabela nova "avaliacao"' in caplog.text
    motivos = {d.aba: d.motivo for d in abas_do_dicionario(caminho)}
    assert motivos["microdados_unidade_coleta"] == 'a tabela Escola já veio da aba "Tabela_de_Escola"'


def test_tabela_larga_de_publicacoes_anteriores_equivale_a_escola(tmp_path):
    """Escolha do produto: até 2024 a tabela larga equivale a Escola (F1) e o
    suplemento a Curso Técnico (F6), para a saída ser comparável entre anos."""
    from censo_etl.dicionario import abas_do_dicionario

    caminho = _planilha(tmp_path / "d.xlsx", {
        "microdados_unidade_coleta": _tabela("Dicionário de Variáveis - Tabela de Escolas", "A"),
        "suplemento_cursos_tecnicos": _tabela("Dicionário de Variáveis - Tabela de Cursos Técnicos", "B"),
    })
    assert [(d.chave, d.fid, d.motivo) for d in abas_do_dicionario(caminho)] == [
        ("escola", "F1", "equivale, em publicação anterior, à tabela Escola"),
        ("curso_tecnico", "F6", "nome casa com a tabela Curso Técnico"),
    ]


def test_tabela_nova_gera_json(tmp_path):
    import json

    from censo_etl.pipeline import gerar_metadados

    caminho = _planilha(tmp_path / "dicionario_2026.xlsx", {
        "Tabela_de_Avaliação": _tabela("Dicionário de Variáveis - Tabela de Avaliação", "NOTA", "PESO")})
    resultado = gerar_metadados(caminho, tmp_path / "saida", ano="2026", gerar_html=False)
    [arquivo] = resultado.jsons
    assert arquivo.name == "ceb2026_microdados_tabela_de_avaliacao_import_metadata_editor.json"
    datafile = json.loads(arquivo.read_text(encoding="utf-8"))["datafile"]
    assert (datafile["fid"], datafile["var_count"]) == ("F7", 2)
    assert any("Tabela de Avaliação: nenhuma questão disponível" in a for a in resultado.avisos)


_PACOTES = {
    "ceb2025_CSV.zip": [("escola", 370), ("matricula", 267), ("docente", 186), ("turma", 220),
                        ("gestor", 88), ("curso_tecnico", 49)],
    "microdados_censo_escolar_2022.zip": [("escola", 385)],
    "microdados_censo_escolar_2023.zip": [("escola", 458), ("curso_tecnico", 29)],
    "microdados_censo_escolar_2024.zip": [("escola", 476), ("curso_tecnico", 29)],
}


@pytest.mark.insumos
@pytest.mark.parametrize("pacote", sorted(_PACOTES))
def test_pacotes_reais(pacote):
    from censo_etl.dicionario import abas_do_dicionario, tabelas_em_ordem
    from censo_etl.insumos import inspecionar_zip, ler_membro_zip
    from conftest import RAIZ

    caminho = RAIZ / "exemplo_input" / pacote
    if not caminho.is_file():
        pytest.skip(f"{pacote} ausente")
    abas = abas_do_dicionario(ler_membro_zip(caminho, inspecionar_zip(caminho).dicionario))
    assert [(d.chave, d.n_variaveis) for d in tabelas_em_ordem(abas)] == _PACOTES[pacote]


def test_nome_da_tabela_e_o_nome_da_aba(tmp_path):
    """Dicionário de 2022: a aba "Cadastro_Escolas" é Escola (F1), mas se chama "Cadastro Escolas"."""
    caminho = _planilha(tmp_path / "dicionario_2022.xlsx", {
        "Cadastro_Escolas": _tabela("Dicionário de Variáveis - Tabela de Escolas", "CO_ENTIDADE")})
    [tabela] = ler_dicionario(caminho).values()
    assert (tabela.chave, tabela.fid, tabela.rotulo, tabela.base_saida) == (
        "escola", "F1", "Cadastro Escolas", "cadastro_escolas")
