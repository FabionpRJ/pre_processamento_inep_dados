# Identificação resiliente de insumos

Como o ETL reconhece dicionário, Caderno, questionários, abas e CSVs sem
depender da convenção de nomes do INEP, e o que mexer quando ela mudar.

## O problema

O INEP não mantém convenção entre publicações. Para o **mesmo ano de coleta**
já circularam:

| | publicação "Anexos" | publicação "ceb2025_CSV" |
|---|---|---|
| CSV | `Tabela_Escola_2025.csv` | `ceb2025_microdados_tabela_escola.csv` |
| questionário | `Escola 2025.pdf` | `ceb2025_quest_escola.pdf` |
| dicionário | `Anexos/ANEXO I - Dicionário de Dados/` | `dicionario de dados/` |
| Caderno | `leia-me/Caderno de Conceitos e Orientações…pdf` | `leiame/ceb2025_cadastro_de_conceitos_e_orientacoes_do_censo.pdf` |
| delimitador | `;` | `,` |
| codificação | iso-8859-1 | UTF-8 com BOM |

Mudou tudo: prefixo de edição, ano no meio do nome, abreviação nova (`quest`),
pastas, delimitador, codificação — e o Caderno saiu com **"cadastro" no lugar
de "caderno"**, erro de digitação da própria fonte. Casar por nome inteiro
reconhecia zero arquivos da segunda forma.

## Três camadas

Da mais barata para a mais definitiva; a primeira que decide, decide.

### 1. Nome como conjunto de tokens — `censo_etl/nomes.py`

`tokens_arquivo` quebra o nome em palavras e descarta acento, caixa,
separadores, **ano em qualquer posição** (`ceb2025` vira `ceb` + `2025`),
números soltos e as palavras de `TOKENS_RUIDO` (`tabela`, `microdados`,
`censo`, `quest`, `v2`, `retificado`…); plurais comuns são reduzidos. O
conjunto que sobra é pontuado contra a assinatura de cada tabela
(`Tabela.assinatura` e `Tabela.assinatura_questionario` em `tabelas.py`):

```
"Tabela_Escola_2025"                  →  {escola}                  →  escola
"ceb2025_microdados_tabela_escola"    →  {escola}                  →  escola
"Tabela_Escola_2025_retificada_V3"    →  {escola}                  →  escola
"Tabela_Gestor_Escolar_2025"          →  {gestor}                  →  gestor
"ceb2025_quest_profissional_escolar"  →  {profissional}            →  docente
"Tabela_Curso_Tecnico_2025_V2"        →  {curso, tecnico}          →  curso_tecnico
"Cadastro Escola Nova 2025"           →  {cadastro, escola, nova}  →  (nenhuma)
```

A pontuação penaliza os excedentes, `len(assinatura) / (len(assinatura) +
excedentes)`, com `LIMIAR_NOME = 0.50`. É o que distingue o nome que é a coisa
do nome que só a menciona: `quest_escola` → 1,00; `cadastro_escola_nova` → 0,33.
Empate vai para a assinatura mais específica; persistindo, para a tabela que
vem antes na ordem canônica.

As abas do dicionário passam pela mesma função. Os nomes que o próprio
pipeline gera também (`import`, `metadata`, `editor`, `sav`, `json` são ruído),
o que permite às ferramentas de `.sav` achar o JSON de uma tabela sem saber o
ano.

**Caderno.** `pontuar_caderno` soma pesos de `TOKENS_CADERNO` (`conceito` 0,6;
`orientacao` 0,2; `caderno` 0,15; `cadastro` 0,05) com `LIMIAR_CADERNO = 0.55`;
qualquer token de `TOKENS_NAO_CADERNO` (nota técnica, parecer, termo, RIP,
leia-me…) zera. "caderno" não é obrigatório.

**Dicionário.** Planilha com o token `dicionario` (+0,2 por `variavel`),
ignorando os temporários do Excel (`~$…`); se nenhuma se disser dicionário,
aceita a única planilha do pacote.

### 2. Conteúdo

- **PDF**: se o nome não decidir o Caderno, o texto da 1ª página decide
  (`insumos.eh_caderno_pelo_texto`). Só nesse caso, porque abrir PDF é caro.
- **CSV** (só nas ferramentas de `.sav`): o cabeçalho é comparado com as
  variáveis que cada JSON declara (`leitura_csv.identificar_tabela_por_cabecalho`).
  Medido no insumo real:

  ```
                          escola  matricula  docente  turma  gestor  curso_tec
  escola.csv                1.00       0.09     0.09   0.09    0.09       0.09
  matricula.csv             0.10       1.00     0.10   0.10    0.10       0.10
  gestor_escolar.csv        0.28       0.28     0.28   0.28    1.00       0.28
  curso_tecnico.csv         0.51       0.51     0.51   0.51    0.51       1.00
  ```

  Exige `LIMIAR_COLUNAS = 0.60` e `MARGEM_COLUNAS = 0.15` sobre a segunda
  colocada (as seis tabelas compartilham as colunas geográficas). Pontua por
  *containment*: uma publicação pode omitir colunas que o dicionário lista
  (curso técnico: 20 de 31). Lê só o cabeçalho. CSVs chamados `arquivo_00.csv`
  são identificados corretamente.

### 3. Relatório

`leitura_csv.resolver_csvs` devolve, além do mapa tabela → CSV, por arquivo: a
camada que decidiu, a pontuação e se houve **conflito**. Nome e cabeçalho em
desacordo: vale o cabeçalho, e o conflito vira aviso.

## Localização no pacote — `censo_etl/insumos.py`

**Nada procura por nome de pasta.** `classificar_nomes` trabalha só sobre
strings (entradas do zip ou caminhos relativos) — é a mesma função da prévia do
zip na interface e da extração real. `localizar_insumos` aplica-a a uma árvore
extraída e deduz cada pasta de onde os arquivos reconhecidos caíram
(`pasta_dominante`: a que tem mais arquivos; empate, a mais rasa).
`localizar_questionario` escolhe, numa pasta, o PDF de maior pontuação para a
tabela.

O Caderno é escolhido pelo nome e, na falta, pelo texto da 1ª página
(`eh_caderno_pelo_texto`). O teste de texto **só vale para PDFs que o nome não
classificou**: ficam de fora os questionários e os que se dizem outro documento
(`nomes.nome_nao_e_caderno`: leia-me, nota técnica, parecer…). Sem essa
exclusão, nos pacotes de 2022 a 2024, que não têm Caderno, o formulário de Turma
passava no teste (fala em "conceito", "orientação" e "Censo Escolar").

Nomes de zip sem a marca de UTF-8 são decodificados como CP437 pelo `zipfile`.
Os pacotes de 2022 e 2023 foram gravados em CP850, e "Educação" aparecia como
"Educaç╞o". `insumos.nome_legivel` corrige o nome para exibição; a leitura
continua pelo nome original.

## Tabelas — `censo_etl/dicionario.py` e `censo_etl/tabelas.py`

**As tabelas de uma edição são as abas do seu dicionário**, não uma lista fixa.
`descobrir_abas` classifica cada aba:

| A aba | vira |
|---|---|
| tem cabeçalho de dicionário, variáveis e nome que casa com o registro | a tabela conhecida, com `fid`, nome de saída, questionário e seções do Caderno |
| idem, mas casa por **apelido** de publicação anterior | a tabela conhecida equivalente (`microdados_unidade_coleta` → Escola, F1) |
| tem cabeçalho e variáveis, mas não casa (ou a tabela já veio de outra aba) | **tabela nova**: chave do nome da aba (`Tabela_de_Avaliação` → `avaliacao`), rótulo do título, `fid` a partir de F7, sem questionário nem Caderno, com aviso |
| não tem cabeçalho de dicionário, ou não tem variáveis | fica de fora, com aviso |

`tabelas.py` deixou de ser a lista do que existe: descreve só o tratamento
próprio das seis tabelas conhecidas. Conhecidas saem na ordem canônica; novas,
depois, na ordem do dicionário.

**Equivalência entre modelos.** Até 2024 o INEP publicava uma tabela larga por
escola (`Cadastro_Escolas` em 2022, `microdados_unidade_coleta` em 2023-2024)
mais o suplemento de cursos técnicos. Desde 2025 publica seis tabelas, **todas
também no nível da escola**: cada uma traz os identificadores da escola e
contagens `QT_*` de um tema. Por decisão de produto, a tabela larga equivale a
Escola (F1) e o suplemento a Curso Técnico (F6), para a saída ser comparável
entre anos.

**Leitura de cada aba.** As colunas são achadas pelo texto normalizado do
cabeçalho (`Tam.(1)` e `Tamanho`, `N` e `Nº` equivalem), com a posição do
layout de 2022-2025 como plano B (com aviso). A matriz "Coleta por ano" aceita
`07`, `24` ou `2024`. Depois de ler, `verificar_plausibilidade` alerta para: aba
sem variáveis, nome repetido, tipo fora de `Num/Char/Data` e categoria em
notação nova (`1 = Sim`), que viraria nota calada.

O que medimos nos dicionários de 2022 a 2025:

- o layout das colunas é o mesmo; muda a linha do cabeçalho (6, ou 7 em Curso
  Técnico 2025), o título da coluna de notas e a largura da matriz de anos, que
  ganha uma coluna por ano (Gestor 2025 começa em 2019);
- no dicionário de 2023 a coluna `N` é **fórmula** (`=A10+1`): toda leitura usa
  `data_only=True`. A dimensão gravada no arquivo pode estar errada, e a
  leitura rápida (`read_only`) chama `reset_dimensions()`;
- a legenda "Alteração / Variável nova / Descontinuidade" é feita por **cor de
  célula**, mas as cores mudam a cada ano e não batem nem com a legenda do
  próprio arquivo (em 2024 as 18 variáveis novas estão numa cor que não está na
  legenda). Não lemos cor: a mesma informação está na matriz "Coleta por ano";
- de 2022 a 2024 só entram variáveis (89, depois 18); de 2024 para 2025 nenhuma
  variável em comum mudou de tipo, tamanho ou categorias;
- nas tabelas de 2025 que não são Escola, só 7 variáveis têm categorias (as de
  identificação da escola). É real: as demais são contagens; as poucas células
  de categoria preenchidas são notas de texto livre.

## Relatório de reconhecimento — `censo_etl/reconhecimento.py`

Antes de processar, diz o que cada planilha, aba, PDF e CSV do pacote virou e,
principalmente, **o que ficou de fora e por quê**. A interface o mostra antes
do botão Processar; a CLI o imprime:

```bash
python -m censo_etl reconhecer pacote.zip      # ou uma pasta extraída
```

Lê só os nomes, o dicionário e a **1ª linha de cada CSV** (de dentro do zip, sem
extrair: ~1 ms por arquivo). O cabeçalho é conferido com as variáveis da tabela
correspondente, achada pelo conteúdo. Só vira alerta o que a matriz "Coleta por
ano" não explica: variável dada como coletada no ano e ausente do CSV, coluna
do CSV ausente do dicionário, CSV sem tabela. Variáveis marcadas `n` no ano e
ausentes do CSV são as descontinuadas, e é esperado que não estejam nos dados.
No pacote de 2025 isso aponta duas divergências reais da publicação:
`NO/CO_REGIAO_ADMINISTRATIVA` (Escola) e `QT_MAT_MED_ARTI_IFTP_CT/QP`
(Matrícula).

## Formato dos CSVs — `censo_etl/leitura_csv.py`

- `detectar_encoding` valida o arquivo **inteiro** em `utf-8-sig`, `utf-8`,
  `cp1252` e cai para `latin-1` (que aceita qualquer byte). Amostrar não basta:
  um latin-1 cujo primeiro acento venha depois da amostra estouraria no meio da
  leitura. Custa ~0,45 s em 165 MB.
- `detectar_delimitador` conta `;`, `,`, tab e `|` **fora de aspas** no
  cabeçalho (um rótulo `"Área, Curso"` não pode inverter a contagem).

## Como estender

| Mudança do INEP | Onde mexer |
|---|---|
| palavra de embalagem nova no nome (`"consolidado"`) | `nomes.TOKENS_RUIDO` |
| palavra identificadora nova de tabela | `Tabela.assinatura` em `tabelas.py` |
| aba com nome novo para uma tabela conhecida (`microdados_unidade_coleta`) | `Tabela.apelidos` em `tabelas.py` |
| aba nova, sem equivalente conhecido | nada: vira tabela nova (F7…) com aviso. Para dar a ela questionário e seções do Caderno, acrescente uma `Tabela` ao registro |
| tabela que passa a vir dividida em várias abas | as abas que não casam viram tabelas novas; decida se alguma deve ganhar um apelido |
| tabelas que passam a vir unificadas numa aba | apelido da aba para a tabela de mesma unidade (foi o caso da tabela larga → Escola) |
| questionário renomeado | `Tabela.assinatura_questionario` |
| questionário novo (`Escola Nova`) | nada: aparece no relatório como descartado, com o motivo |
| Caderno com outro título | `nomes.TOKENS_CADERNO` |
| delimitador novo | `leitura_csv.DELIMITADORES` |
| redação nova de código especial | `valores_especiais.MARCADORES_*` |
| coluna do dicionário renomeada ou movida | `dicionario._COLUNAS` (teste sobre o texto normalizado do cabeçalho) |
| categoria em notação nova (`1 = Sim`) | `dicionario._CODIGO_RE`; até lá, `verificar_plausibilidade` avisa |
| dicionário em `.xls` | não é lido: o relatório avisa para salvar como `.xlsx` |

Fixe o caso novo em `tests/test_identificacao.py`, `tests/test_dicionario.py`
ou `tests/test_valores_especiais.py`. Uma mudança de convenção que o sistema não
absorva deve quebrar ali, e não no meio de um processamento de 500 MB.

## Combinar insumos de anos diferentes

É possível processar um dicionário novo com o Caderno e os questionários de um
ano anterior, e misturar as duas convenções de nome. O ano da saída é o **do
dicionário**: dicionário 2026 + Caderno e questionários 2025 sai `ceb2026_*`.
Só se o dicionário não trouxer ano os demais insumos decidem — confira o
prefixo na saída.

## Chegou o pacote de um ano novo: o que conferir

1. Rode `python -m censo_etl reconhecer pacote.zip` (ou envie o zip na
   interface e abra "Reconhecimento do pacote" antes de processar).
2. **Edição**: o ano detectado é o do pacote? Se não, o dicionário não traz ano
   no nome; renomeie-o.
3. **Abas**: cada aba virou a tabela esperada? Tabela nova (F7…) é o sinal de
   mudança de modelo: decida se ela equivale a uma conhecida (apelido em
   `tabelas.py`) ou se é mesmo nova. Aba ignorada sem cabeçalho é normal
   (legendas); aba ignorada sem variáveis, não.
4. **Alertas do dicionário** (no log ou no relatório): coluna lida pela posição,
   categoria em formato novo, tipo desconhecido. Qualquer um deles pede olhar a
   planilha antes de publicar.
5. **Questionários**: todos os da edição serviram a alguma tabela? Os
   descartados aparecem com o motivo.
6. **CSVs**: divergência entre dicionário e dados que a matriz de anos não
   explica vira alerta. Ela é da publicação do INEP, não do ETL, mas o JSON vai
   carregá-la.
7. Processe, abra "Avisos do processamento" na tela de resultado e revise o
   relatório de casamento.
8. Rode `pytest -m insumos` com o pacote em `exemplo_input/` e acrescente-o a
   `_PACOTES` em `tests/test_dicionario.py`.
