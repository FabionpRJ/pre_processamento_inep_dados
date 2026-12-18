"""Tabelas do Censo Escolar que pedem tratamento próprio.

Não é a lista do que existe: as tabelas de uma edição são as abas do seu
dicionário (`dicionario.descobrir_abas`). Este registro só dá, às tabelas que
já conhecemos, o `fid`, o questionário e as seções do Caderno. Uma aba que
não casa com nenhuma vira tabela nova, sem eles.

O NOME da tabela (exibição e arquivos de saída) é o nome da aba, não o daqui:
"Cadastro_Escolas" em 2022 sai "Cadastro Escolas" / `cadastro_escolas`.
`rotulo` e `base_saida` só valem para uma TabelaDicionario montada à mão e
para as mensagens que citam a tabela sem ter o dicionário.

A ordem de `TABELAS` é a ordem canônica: define a ordem das abas lidas, dos
JSONs gerados e o desempate da identificação por nome. Tabelas novas vêm
depois, na ordem do dicionário.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tabela:
    chave: str
    fid: str                                # file_id no Metadata Editor
    rotulo: str                             # nome de exibição (sem dicionário)
    base_saida: str                         # ceb<ano>_microdados_<base_saida> (sem dicionário)
    assinatura: frozenset[str]              # tokens que identificam CSV/aba
    assinatura_questionario: frozenset[str] # tokens que identificam o PDF
    secoes_caderno: tuple[str, ...]         # seções do Caderno de Conceitos
    # Nomes de aba/arquivo de outras publicações que equivalem a esta tabela.
    apelidos: tuple[frozenset[str], ...] = ()


TABELAS: tuple[Tabela, ...] = (
    # Até 2024 o INEP publicava uma tabela larga por escola ("microdados_unidade_coleta",
    # "Cadastro_Escolas") em vez das seis; ela equivale a Escola, que tem a mesma unidade.
    Tabela("escola", "F1", "Escola", "tabela_escola",
           frozenset({"escola"}), frozenset({"escola"}), ("escola",),
           apelidos=(frozenset({"unidade", "coleta"}),)),
    Tabela("matricula", "F2", "Matrícula", "tabela_matricula",
           frozenset({"matricula"}), frozenset({"aluno"}), ("pessoa_fisica",)),
    Tabela("docente", "F3", "Docente", "tabela_docente",
           frozenset({"docente"}), frozenset({"profissional"}), ("pessoa_fisica",)),
    Tabela("turma", "F4", "Turma", "tabela_turma",
           frozenset({"turma"}), frozenset({"turma"}), ("turma",)),
    # Grafia do INEP nos arquivos: "gestor_escolar", não "gestor".
    Tabela("gestor", "F5", "Gestor Escolar", "tabela_gestor_escolar",
           frozenset({"gestor"}), frozenset({"gestor"}), ("pessoa_fisica",)),
    # Exige os dois tokens (não casa "Curso Superior") e usa o questionário de Turma.
    Tabela("curso_tecnico", "F6", "Curso Técnico", "tabela_curso_tecnico",
           frozenset({"curso", "tecnico"}), frozenset({"turma"}), ("turma",)),
)

POR_CHAVE: dict[str, Tabela] = {t.chave: t for t in TABELAS}
CHAVES: tuple[str, ...] = tuple(POR_CHAVE)
# fid das tabelas novas: F7, F8, … na ordem do dicionário.
PRIMEIRO_FID_NOVO = len(TABELAS) + 1


def rotulo(chave: str) -> str:
    return POR_CHAVE[chave].rotulo if chave in POR_CHAVE else chave
