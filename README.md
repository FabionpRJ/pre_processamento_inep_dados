# ETL do Censo Escolar

Transforma os insumos oficiais do INEP nos metadados consumidos pelo
**World Bank Metadata Editor**.

> **Sucessor.** O desenvolvimento continua no
> [ETL_2.0](https://github.com/FabionpRJ/ETL-METADADOS-MICRODADOS-CENSO-EDUCACAO),
> que estende este ETL a outras pesquisas e torna configurável o que aqui é
> fixo no código. Com a configuração padrão, a saída do 2.0 para o Censo
> Escolar é idêntica, byte a byte, à desta versão.

```
dicionário .xlsx  (obrigatório) ─┐
Caderno de Conceitos .pdf (opc.) ├─► ETL ─► json/ceb2025_microdados_tabela_<t>_import_metadata_editor.json
questionários .pdf (opcionais)  ─┘          ceb2025_censo.html          (glossário navegável)
                                            ceb2025_relatorio_casamento.csv  (auditoria)
```

- **Só o dicionário de variáveis é obrigatório.** Caderno e questionários
  preenchem `var_concept`, `var_txt` e `var_qstn_qstnlit`; sem eles, esses
  campos ficam vazios.
- **Os microdados não são lidos.** Do ZIP oficial só saem o dicionário e os
  PDFs; por isso `case_count` sai 0.
- A saída segue a convenção do INEP (`ceb2025_…`), qualquer que seja o formato
  do insumo. O ano vem do nome do dicionário (ou, na falta, dos demais insumos);
  sem ano, sai `ceb_…` com aviso.
- **Revise o relatório de casamento antes de publicar**: boa parte dos
  metadados semânticos vem de casamento por similaridade.

## Instalação

Python 3.13. As versões em `requirements.txt` são fixadas, inclusive algumas
dependências indiretas. A Starlette fica na 1.7.0 porque a 1.8.0 quebra o
download no Streamlit 1.58 (ver [docs/historico.md](docs/historico.md), §8.14).
Só suba a Starlette junto com um Streamlit que trate a mudança.

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt          # requirements-dev.txt para testes
```

## Instalação no servidor

Roteiro para servidor Linux com systemd. Os caminhos (`/opt/censo-etl`), o
usuário (`censo`) e a porta (`8501`) são sugestões; ajuste ao padrão da casa.

### Dimensionamento

Medido com o pacote completo do INEP de 2025 (ZIP de 75 MB, as seis tabelas,
com Caderno, questionários e `censo.html`), que é o caso mais pesado da
interface, num Intel Core i5-1135G7:

| Medida | Valor |
|---|---|
| Tempo de um processamento | ~36 s |
| CPU | 1 núcleo (o código não paraleliza) |
| Pico de RAM do processo durante um processamento | ~290 MB |
| RAM do Streamlit ocioso | ~60 MB |
| Disco temporário por processamento | ~30 MB extraídos + o upload |
| Ambiente Python instalado (`venv`) | ~0,5 GB |

O Streamlit atende todos os usuários num único processo. Processamentos
simultâneos somam memória (~230 MB cada) e disputam praticamente um núcleo,
porque a leitura dos PDFs é Python puro (GIL). Mais núcleos não aceleram um
processamento nem paralelizam vários.

| Recurso | Mínimo | Recomendado (2–3 usos simultâneos) |
|---|---|---|
| vCPU | 1 | 2 |
| RAM | 1 GB | 2 GB |
| Disco | 5 GB | 10 GB |
| GPU | não usa | não usa |

- O disco cobre o sistema, o `venv`, o código e o `/tmp`. Nada é gravado de
  forma permanente: cada processamento usa uma pasta temporária, apagada ao
  final.
- Não há banco de dados nem serviço externo. Só a instalação (`pip`, `git`)
  precisa de internet; em operação, o app não faz chamadas para fora.
- O `censo.html` gerado pede as fontes ao Google Fonts quando é aberto no
  navegador. Sem acesso à internet, a página funciona igual, com as fontes do
  sistema.

### 1. Pré-requisitos

- **Arquitetura: x86_64 (Intel/AMD) ou ARM64 (aarch64).** Não é preciso ARM;
  todas as dependências fixadas em `requirements.txt` têm pacotes binários
  prontos para as duas arquiteturas, e nada é compilado na instalação. Outras
  arquiteturas (32 bits, ppc64le, s390x) não foram verificadas.
- **Linux com glibc 2.28 ou mais nova** (`ldd --version`): RHEL/Rocky/Alma 8+,
  Debian 10+, Ubuntu 20.04+. Distribuições com musl (Alpine) não têm esses
  pacotes binários e exigiriam compilação.
- **Python 3.13** com `venv` (`python3.13 --version`). Se a distribuição não
  trouxer o 3.13, instale-o pelo gerenciador de pacotes, pelo `uv` ou compilado.
- `git` e acesso de leitura ao repositório.

### 2. Usuário e código

```bash
sudo useradd --system --create-home --home-dir /opt/censo-etl --shell /usr/sbin/nologin censo
sudo -u censo git clone https://github.com/FabionpRJ/pre_processamento_inep_dados.git /opt/censo-etl/app
cd /opt/censo-etl/app
sudo -u censo git checkout main        # ou a tag/branch homologada
```

### 3. Ambiente Python

```bash
sudo -u censo python3.13 -m venv /opt/censo-etl/venv
sudo -u censo /opt/censo-etl/venv/bin/pip install --upgrade pip
sudo -u censo /opt/censo-etl/venv/bin/pip install -r /opt/censo-etl/app/requirements.txt
```

Atrás de proxy corporativo, exporte `HTTPS_PROXY` antes do `pip` (ou use
`pip --proxy`).

Teste rápido, ainda sem serviço:

```bash
sudo -u censo /opt/censo-etl/venv/bin/python -m censo_etl --help
```

### 4. Configuração do Streamlit

Crie `/opt/censo-etl/app/.streamlit/config.toml`:

```toml
[server]
headless = true
address = "127.0.0.1"     # só o proxy reverso acessa; use "0.0.0.0" se não houver proxy
port = 8501
maxUploadSize = 1024      # MB; o padrão (200) não comporta o ZIP completo do INEP

[browser]
gatherUsageStats = false
```

### 5. Serviço systemd

Crie `/etc/systemd/system/censo-etl.service`:

```ini
[Unit]
Description=Censo Escolar - gerador de metadados (Streamlit)
After=network.target

[Service]
User=censo
Group=censo
WorkingDirectory=/opt/censo-etl/app
ExecStart=/opt/censo-etl/venv/bin/streamlit run app.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now censo-etl
sudo systemctl status censo-etl
curl -s http://127.0.0.1:8501/_stcore/health    # deve responder "ok"
```

Logs: `journalctl -u censo-etl -f`.

### 6. Proxy reverso (nginx)

O Streamlit usa WebSocket; o proxy precisa repassar o `Upgrade` e aceitar
uploads do mesmo tamanho de `maxUploadSize`. Exemplo de `server` do nginx:

```nginx
server {
    listen 443 ssl;
    server_name censo-etl.empresa.local;
    # ssl_certificate / ssl_certificate_key conforme o padrão da casa

    client_max_body_size 1024m;

    location / {
        proxy_pass http://127.0.0.1:8501;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s;    # processamentos com o Caderno levam minutos
        proxy_send_timeout 3600s;
    }
}
```

Para publicar sob um subcaminho (ex.: `https://intranet/censo-etl/`), use
`location /censo-etl/` e acrescente `baseUrlPath = "censo-etl"` em `[server]`
no `config.toml`.

**O app não tem autenticação.** Restrinja o acesso pela rede interna, pelo
proxy (`auth_basic`, SSO) ou pelo firewall.

### 7. Atualização

```bash
cd /opt/censo-etl/app
sudo -u censo git pull
sudo -u censo /opt/censo-etl/venv/bin/pip install -r requirements.txt
sudo systemctl restart censo-etl
```

Ao trocar a versão do Python, recrie o `venv` (passo 3).

## Streamlit Community Cloud

- **Dependências:** só `requirements.txt`. Não há `pyproject.toml`; a
  configuração de pytest e ruff fica em `pytest.ini` e `ruff.toml`.
- **Python:** escolha **3.13** em *Advanced settings* ao criar o app. O Cloud
  não lê a versão do repositório, e ela só muda apagando e recriando o app.
- **Memória:** um processamento completo ocupa ~290 MB, dentro do limite de
  ~1 GB, mas processamentos simultâneos somam memória (~230 MB cada).

## Uso

```bash
streamlit run app.py
```

A interface aceita o ZIP oficial do INEP ou os arquivos separados (útil para
combinar um dicionário novo com o Caderno e os questionários de um ano
anterior), mostra antes de processar quais campos serão preenchidos e devolve
um `.zip` com os metadados.

Pela linha de comando (`python -m censo_etl <subcomando> --help` lista as
opções):

```bash
# o que o pacote traz e o que fica de fora, sem processar
python -m censo_etl reconhecer pacote.zip

# metadados: o mesmo que a interface
python -m censo_etl gerar dicionario.xlsx pasta_saida pasta_questionarios caderno.pdf
python -m censo_etl gerar dicionario.xlsx saida --tabelas escola turma --ano 2025

# .sav, fora do serviço: partem dos JSONs acima
python -m censo_etl criar-sav-vazio pasta_json [pasta_saida] --tabelas escola turma
python -m censo_etl popular-sav pasta_csv pasta_json --modo 1 --tabelas escola turma
```

`popular-sav` é o único caminho que preenche `case_count`. Os scripts
`gerar_json_metadata_editor.py`, `criar_sav_vazio.py` e `popular_sav.py` da
raiz aceitam os mesmos argumentos: são atalhos para os subcomandos acima.

## Testes

```bash
pip install -r requirements-dev.txt
ruff check .
pytest              # ~3 s
```

Os testes marcados `insumos` (`pytest -m insumos`) leem os pacotes oficiais em
`exemplo_input/`, pasta que não é versionada; sem ela, são pulados.

## Estrutura

```
app.py                     interface Streamlit
censo_etl/
  pipeline.py              orquestração: gerar_metadados(...) -> ResultadoExecucao
  tabelas.py               tratamento próprio das tabelas conhecidas (fid, apelidos, questionário)
  nomes.py, insumos.py     identificação de arquivos e abas; pacote zip
  edicao.py                ano da edição e nomes de saída
  dicionario.py            leitura do dicionário .xlsx e descoberta das tabelas pelas abas
  valores_especiais.py     códigos que não são categoria (88888, 9, …)
  pdf/                     questionários e Caderno de Conceitos
  casamento.py             similaridade entre variáveis e textos dos PDFs
  metadata_editor.py       JSON de importação
  relatorio.py, censo_html.py, cache.py, formato.py
  servico.py               lógica da interface independente do Streamlit
  reconhecimento.py        relatório do pacote: o que cada arquivo e aba virou
  sav/                     ferramentas standalone de .sav
  cli.py                   python -m censo_etl
tests/                     pytest
docs/                      documentação
```

## Documentação

- [docs/especificacao.md](docs/especificacao.md) — entradas, saídas e a regra
  de cada campo.
- [docs/identificacao.md](docs/identificacao.md) — como os insumos e as
  tabelas são reconhecidos, o que mexer quando o INEP mudar a convenção e o
  que conferir quando chegar o pacote de um ano novo.
- [docs/decisoes.md](docs/decisoes.md) — decisões de domínio (inclusive as
  pendentes de validação).
- [docs/operacao.md](docs/operacao.md) — bytes vs. caracteres no SPSS e
  pontos de atenção na operação.
- [docs/historico.md](docs/historico.md) — cada mudança, com diagnóstico e
  números medidos.
- [CHANGELOG.md](CHANGELOG.md) — versões.

## Licença

MIT — ver [LICENSE](LICENSE).
