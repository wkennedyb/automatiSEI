# AutomatiSEI

Painel gráfico em Python para coletar listas de processos do **SEI-MG** (por **Blocos Internos** ou **Acompanhamento Especial**) e exportar os processos em **ZIP** ou **PDF**, organizados automaticamente por bloco ou grupo.

## Funcionalidades

- **Sessão única e isolada do Microsoft Edge**: o login é feito manualmente no navegador, sem armazenamento de senha, e a mesma sessão autenticada é reutilizada nas coletas e downloads seguintes.
- **Coleta automática de listas**:
  - **Blocos Internos**: percorre a paginação de todos os blocos internos da unidade e gera `processos_bloco_mg.csv`.
  - **Acompanhamento Especial**: seleciona **Todos**, percorre todas as páginas e gera `processos_acompanhamento.csv`.
- **Exportação em lote (ZIP ou PDF)**:
  - Organiza os arquivos em subpastas por nome do Bloco ou Grupo (por padrão em `processos_mg`, podendo escolher outra pasta no painel).
  - Ignora automaticamente arquivos ZIP/PDF já existentes e válidos, permitindo retomar downloads interrompidos.
  - Gera um resumo da execução em `relatorio_download.csv` dentro da pasta de downloads.
- **Controle em tempo real pelo painel**:
  - Acompanhamento visual por processo: concluído (verde), em andamento/atenção (amarelo), falha (vermelho) e ignorado (cinza).
  - Opção de **Ignorar selecionado** caso um processo trave e **Baixar selecionado novamente** (ou duplo clique na linha) para repetir apenas falhas.
- **Resolução automática de driver do Edge**: procura drivers locais (`drivers/<versao>/msedgedriver.exe` ou ao lado do executável), tenta download oficial em `msedgedriver.microsoft.com`, e usa `webdriver-manager` / Selenium Manager como fallback.

## Pré-requisitos

- Windows com **Microsoft Edge** instalado
- **Python 3.10+** (com `tkinter`, incluído na instalação padrão do Python no Windows)

## Instalação

Clone o repositório e instale as dependências:

```powershell
git clone <URL_DO_REPOSITORIO>
cd automatiSEI-main
python -m pip install -r requirements.txt
```

> Caso o painel detecte que `selenium` ou `webdriver-manager` não estão instalados, ele pode oferecer a instalação automática usando o mesmo Python.

## Como usar

Inicie o painel gráfico:

```powershell
python automatiSEI_gui.py
```

1. **Entrar no SEI**: clique em **Entrar no SEI**. O Edge abrirá na tela de login do SEI-MG para você informar usuário, senha e órgão manualmente. Aguarde o painel indicar conclusão e **não feche a janela do Edge**.
2. **Coletar a lista de processos**:
   - Clique em **Coletar todos os blocos internos** ou **Coletar Acompanhamento Especial**.
   - Ao final, o CSV gerado já fica selecionado automaticamente no campo **Lista de processos** (você também pode selecionar outro arquivo clicando em **Escolher CSV…**).
3. **Baixar os processos**:
   - (Opcional) Altere a pasta de destino em **Salvar downloads em**.
   - Clique em **Baixar processos em ZIP** ou **Baixar processos em PDF**.
   - Use **Ignorar selecionado** se precisar pular um processo específico, ou **Baixar selecionado novamente** (ou duplo clique) para reprocessar itens com falha.
   - Clique em **Abrir pasta dos downloads** para acessar os arquivos baixados e o `relatorio_download.csv`.

## Formatos de CSV aceitos

- **Bloco Interno** (`processos_bloco_mg.csv`):
  ```csv
  Processo;Anotação;Bloco
  XXXX.XX.000XXXX/XXXX-XX;XXXXXXXXXXXX - XXXXXXXXXXXXXXX XX XXXX;XXXXXX
  ```
- **Acompanhamento Especial** (`processos_acompanhamento.csv`):
  ```csv
  Processo;Grupo;Observação
  ```
- **Formatos legados**: também aceita CSV simples com um número de processo por linha, separado por `;`, `,` ou tabulação.

## Uso offline ou em redes restritas (EdgeDriver)

Se o ambiente bloquear o download automático do driver do Edge, baixe o `msedgedriver.exe` compatível com a versão instalada do Microsoft Edge e coloque-o:

- na pasta `drivers/<versao>/msedgedriver.exe`, ou
- na mesma pasta do `AutomatiSEI.exe` / dos scripts.

## Gerar executável portátil no Windows (PyInstaller)

Na raiz do projeto:

```powershell
python -m pip install pyinstaller
pyinstaller --clean AutomatiSEI.spec
```

O executável portátil será gerado em `dist/AutomatiSEI.exe`. Se houver arquivos `msedgedriver.exe` dentro de `drivers/`, o `AutomatiSEI.spec` os embutirá automaticamente no executável.

## Estrutura do projeto

```text
.
├── automatiSEI_gui.py                    # Interface gráfica (Tkinter) e orquestração das tarefas
├── sei_browser.py                        # Gerenciamento da sessão do Edge e resolução do msedgedriver
├── processos_csv.py                      # Leitura/normalização dos CSVs de processos
├── automatiSEI-login.py                  # Abertura do SEI-MG e detecção de login manual
├── automatiSEI-busca_processos.py        # Coleta de processos dos Blocos Internos
├── automatiSEI-busca_acompanhamento.py   # Coleta de processos do Acompanhamento Especial
├── automatiSEI-download_zip.py           # Download de processos em ZIP
├── automatiSEI-download_pdf.py           # Download de processos em PDF
├── AutomatiSEI.spec                      # Configuração de empacotamento PyInstaller
└── requirements.txt                      # Dependências Python
```

## Limites conhecidos e privacidade

- Os seletores e nomes de controles podem variar entre versões ou instâncias do SEI (configurado para o SEI-MG). Faça um teste com uma lista pequena antes de processar grandes volumes.
- A ferramenta **não armazena nem envia** credenciais do SEI.
- O `.gitignore` está configurado para impedir o versionamento acidental de processos baixados (`processos_mg/`), planilhas geradas (`processos_*.csv`, `relatorio_download.csv`), executáveis e drivers locais.
