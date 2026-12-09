import csv
import os
import shutil
import sys
import time
from pathlib import Path

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import NoAlertPresentException, TimeoutException
from processos_csv import carregar_processos, nome_seguro
from sei_browser import criar_opcoes_edge, obter_driver_edge, liberar_controle_edge


# =====================================================
# CONFIGURAÇÕES
# =====================================================

URL_SEI = "https://www.sei.mg.gov.br/sei/"

FORMATO = "pdf"  # "zip" ou "pdf"

TITULOS_LINK = {
    "zip": "Gerar Arquivo ZIP do Processo",
    "pdf": "Gerar Arquivo PDF do Processo",
}

EXTENSOES = (".zip", ".pdf")

PASTA_BASE = Path(sys.argv[2]) if len(sys.argv) > 2 else Path.cwd() / "processos_mg"
PASTA_DOWNLOAD = PASTA_BASE / "temporarios"

ARQUIVO_CSV = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd() / "processos_bloco_mg.csv"
ARQUIVO_RELATORIO = PASTA_BASE / "relatorio_download.csv"
ARQUIVO_IGNORAR = os.environ.get("AUTOMATISEI_SKIP_FILE")


class ProcessoIgnoradoUsuario(Exception):
    """Sinaliza que o usuário pediu para ignorar o processo no painel."""


def processo_foi_ignorado(numero_processo):
    if not ARQUIVO_IGNORAR:
        return False
    caminho = Path(ARQUIVO_IGNORAR)
    if not caminho.is_file():
        return False
    try:
        linhas = caminho.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return False
    return numero_processo.strip() in {linha.strip() for linha in linhas if linha.strip()}


def verificar_ignorado(numero_processo):
    if processo_foi_ignorado(numero_processo):
        raise ProcessoIgnoradoUsuario("Ignorado pelo usuário")

TEMPO_MAXIMO_DOWNLOAD = 600

PASTA_BASE.mkdir(exist_ok=True)
PASTA_DOWNLOAD.mkdir(exist_ok=True)


# =====================================================
# CONFIGURAÇÃO DO MICROSOFT EDGE
# =====================================================

options = criar_opcoes_edge()

options.add_experimental_option("prefs", {
    "download.default_directory": str(PASTA_DOWNLOAD.resolve()),
    "download.prompt_for_download": False,
    "download.directory_upgrade": True,
    "plugins.always_open_pdf_externally": True,
    "profile.default_content_setting_values.automatic_downloads": 1,
    "safebrowsing.enabled": True,
})

print("Iniciando Microsoft Edge...")

driver = obter_driver_edge(options)

driver.execute_cdp_cmd("Browser.setDownloadBehavior", {
    "behavior": "allow",
    "downloadPath": str(PASTA_DOWNLOAD.resolve()),
})

driver.set_page_load_timeout(120)
driver.maximize_window()


# =====================================================
# FUNÇÕES AUXILIARES
# =====================================================

def listar_downloads():
    return {
        p for p in PASTA_DOWNLOAD.iterdir()
        if p.suffix.lower() in EXTENSOES
    }


def aguardar_download(arquivos_anteriores, numero_processo, timeout=TEMPO_MAXIMO_DOWNLOAD):
    inicio = time.time()
    tamanho_anterior = -1
    repeticoes = 0

    while time.time() - inicio < timeout:
        verificar_ignorado(numero_processo)
        verificar_erro_documentos_vazios()

        try:
            alerta = driver.switch_to.alert
            texto = alerta.text
            alerta.accept()
            raise Exception(f"Alerta SEI: {texto}")
        except NoAlertPresentException:
            pass

        novos = listar_downloads() - arquivos_anteriores
        pendentes = (
            list(PASTA_DOWNLOAD.glob("*.crdownload"))
            + list(PASTA_DOWNLOAD.glob("*.tmp"))
        )

        if novos and not pendentes:
            arquivo = max(novos, key=lambda p: p.stat().st_mtime)
            tamanho = arquivo.stat().st_size

            if tamanho > 0:
                repeticoes = repeticoes + 1 if tamanho == tamanho_anterior else 0
                tamanho_anterior = tamanho

                if repeticoes >= 2:
                    return arquivo

        time.sleep(1)

    raise TimeoutException("Tempo limite aguardando conclusão do download.")


def aguardar_pos_gerar(arquivos_anteriores, numero_processo, espera=5):
    """Verifica alerta, erro de array vazio ou início do download logo após gerar()."""
    fim = time.time() + espera
    while time.time() < fim:
        verificar_ignorado(numero_processo)
        try:
            alerta = driver.switch_to.alert
            texto = alerta.text
            alerta.accept()
            raise Exception(f"Alerta SEI: {texto}")
        except NoAlertPresentException:
            pass

        verificar_erro_documentos_vazios()

        if (
            (listar_downloads() - arquivos_anteriores)
            or list(PASTA_DOWNLOAD.glob("*.crdownload"))
            or list(PASTA_DOWNLOAD.glob("*.tmp"))
        ):
            return
        time.sleep(0.3)


def registrar_resultado(bloco, processo, status, arquivo, mensagem):
    novo = not ARQUIVO_RELATORIO.exists()

    with open(ARQUIVO_RELATORIO, "a", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")

        if novo:
            escritor.writerow(["Bloco", "Processo", "Status", "Arquivo", "Mensagem"])

        escritor.writerow([bloco, processo, status, arquivo, mensagem])


def tratar_alerta(espera=5):
    """Retorna o texto do alerta, se houver, e o aceita."""
    try:
        alerta = WebDriverWait(driver, espera).until(EC.alert_is_present())
        texto = alerta.text
        alerta.accept()
        return texto
    except TimeoutException:
        return None


def mensagem_processamento(erro):
    """Traduz mensagens conhecidas do SEI para uma orientação útil no painel."""
    mensagem = str(erro)
    if "setdbliddocumento" in mensagem.lower() and "array vazio" in mensagem.lower():
        return (
            "ATENÇÃO: processo ignorado — sem documentos válidos para gerar "
            "(setDblIdDocumento: array vazio; confira se o processo está vazio ou "
            "se há apenas documentos sem assinatura/minutas)."
        )
    return mensagem


def texto_erro_documentos_vazios(navegador=None):
    alvo = navegador or driver
    try:
        texto = alvo.find_element(By.TAG_NAME, "body").text
    except Exception:
        return None
    normalizado = texto.lower()
    if "setdbliddocumento" in normalizado and "array vazio" in normalizado:
        return mensagem_processamento(texto)
    return None


def verificar_erro_documentos_vazios():
    erro = texto_erro_documentos_vazios()
    if erro:
        raise RuntimeError(erro)


def aguardar_tela_geracao(numero_processo, timeout=40):
    """Aguarda a tela de geração ou detecta imediatamente erro de array vazio no SEI."""
    def condicao(navegador):
        if processo_foi_ignorado(numero_processo):
            return ("IGNORADO", None)
        erro_vazio = texto_erro_documentos_vazios(navegador)
        if erro_vazio:
            return ("ERRO", erro_vazio)
        try:
            elementos = navegador.find_elements(By.ID, "optTodos")
        except Exception:
            return False
        if elementos:
            return ("OK", elementos[0])
        return False

    status, valor = WebDriverWait(driver, timeout).until(condicao)
    if status == "IGNORADO":
        raise ProcessoIgnoradoUsuario("Ignorado pelo usuário")
    if status == "ERRO":
        raise RuntimeError(valor)
    return valor


# =====================================================
# EXPORTAR PROCESSO
# =====================================================

def exportar_processo(numero_processo, bloco):
    verificar_ignorado(numero_processo)
    nome_base = numero_processo.replace("/", "_")
    pasta_bloco = PASTA_BASE / nome_seguro(bloco)
    pasta_bloco.mkdir(parents=True, exist_ok=True)
    destino = pasta_bloco / f"{nome_base}.{FORMATO}"

    if destino.exists() and destino.stat().st_size > 0:
        print("Arquivo já existe. Download ignorado.")
        return "IGNORADO"

    arquivos_anteriores = listar_downloads()

    # 1. Abrir SEI
    driver.switch_to.default_content()
    driver.get(URL_SEI)

    # 2. Pesquisa rápida
    campo = WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.ID, "txtPesquisaRapida"))
    )
    campo.clear()
    campo.send_keys(numero_processo)

    print("Enviando pesquisa...")
    driver.execute_script(
        "document.getElementById('frmProtocoloPesquisaRapida').submit();"
    )

    # 3. Frame do processo
    print("Aguardando abertura do processo...")
    frame = WebDriverWait(driver, 40).until(
        EC.presence_of_element_located((By.ID, "ifrConteudoVisualizacao"))
    )
    driver.switch_to.frame(frame)

    # 4. Link de geração (ZIP ou PDF)
    titulo = TITULOS_LINK[FORMATO]
    print(f"Procurando opção '{titulo}'...")

    link = WebDriverWait(driver, 30).until(
        EC.element_to_be_clickable(
            (By.XPATH, f"//a[.//img[@title='{titulo}']]")
        )
    )
    link.click()
    WebDriverWait(driver, 10).until(
        lambda navegador: navegador.find_elements(By.ID, "ifrVisualizacao")
        or "setdbliddocumento" in navegador.find_element(By.TAG_NAME, "body").text.lower()
    )
    verificar_erro_documentos_vazios()

    # 5. A tela "Gerar Arquivo" abre no iframe aninhado ifrVisualizacao,
    #    dentro de ifrConteudoVisualizacao. Entrar nele antes de buscar os controles.
    print("Aguardando tela de geração...")
    WebDriverWait(driver, 40).until(
        EC.frame_to_be_available_and_switch_to_it((By.ID, "ifrVisualizacao"))
    )
    verificar_erro_documentos_vazios()

    radio_todos = aguardar_tela_geracao(numero_processo, 40)

    if not radio_todos.is_selected():
        driver.execute_script("arguments[0].click();", radio_todos)

    WebDriverWait(driver, 10).until(
        lambda d: d.find_element(By.ID, "optTodos").is_selected()
    )
    print("Todos os documentos selecionados.")

    # 6. Validar função gerar() e botão
    if driver.execute_script("return typeof gerar;") != "function":
        raise Exception("Função gerar() não encontrada no frame atual.")

    habilitado = driver.execute_script(
        "var b = document.getElementsByName('btnGerar')[0];"
        "return !!b && !b.disabled;"
    )
    if not habilitado:
        raise Exception("Botão Gerar está desabilitado.")

    # 7. Executar gerar()
    print("Executando gerar()...")
    driver.execute_script("gerar();")

    aguardar_pos_gerar(arquivos_anteriores, numero_processo, espera=5)

    # 8. Aguardar download (mantendo o frame atual para detectar erro tardio do SEI)
    print("Aguardando conclusão do download...")
    arquivo = aguardar_download(arquivos_anteriores, numero_processo)

    driver.switch_to.default_content()

    # 9. Renomear e organizar
    final = pasta_bloco / f"{nome_base}{arquivo.suffix.lower()}"
    shutil.move(str(arquivo), str(final))

    print("Download concluído:", final.name)
    return "SUCESSO", final.name


# =====================================================
# EXECUÇÃO PRINCIPAL
# =====================================================

try:
    driver.get(URL_SEI)

    print("\n====================================")
    print("AUTOMAÇÃO DE DOWNLOAD SEI-MG")
    print("====================================")

    try:
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.ID, "txtPesquisaRapida"))
        )
    except TimeoutException as erro:
        raise RuntimeError("Sessão do SEI não ativa. Clique em 'Entrar no SEI' no painel e tente novamente.") from erro

    for bloco, numero in carregar_processos(ARQUIVO_CSV):

            print("\n====================================")
            print("BLOCO:", bloco)
            print("PROCESSO:", numero)
            print("====================================")

            try:
                resultado = exportar_processo(numero, bloco)

                if resultado == "IGNORADO":
                    registrar_resultado(bloco, numero, "IGNORADO", "", "Arquivo já existente")
                else:
                    _, nome_final = resultado
                    registrar_resultado(bloco, numero, "SUCESSO", nome_final, "Download concluído")

            except ProcessoIgnoradoUsuario:
                print("\nPROCESSO IGNORADO PELO USUÁRIO:", numero)
                registrar_resultado(bloco, numero, "IGNORADO", "", "Ignorado pelo usuário")

                try:
                    driver.switch_to.default_content()
                    tratar_alerta(1)
                except Exception:
                    pass

            except Exception as erro:
                detalhe = mensagem_processamento(erro)
                if detalhe.upper().startswith("ATENÇÃO:"):
                    print("\nPROCESSO IGNORADO:", numero)
                    print("Detalhe:", detalhe)
                    registrar_resultado(bloco, numero, "IGNORADO", "", detalhe)
                else:
                    print("\nERRO AO PROCESSAR:", numero)
                    print("Detalhe:", detalhe)
                    registrar_resultado(bloco, numero, "ERRO", "", detalhe)

                try:
                    driver.switch_to.default_content()
                    tratar_alerta(1)
                except Exception:
                    pass

                time.sleep(3)

finally:
    liberar_controle_edge(driver)

    print("\n====================================")
    print("PROCESSAMENTO FINALIZADO")
    print("====================================")
    print("Pasta:", PASTA_BASE)
    print("Relatório:", ARQUIVO_RELATORIO)
