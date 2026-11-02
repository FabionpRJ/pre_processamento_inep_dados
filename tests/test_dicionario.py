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
