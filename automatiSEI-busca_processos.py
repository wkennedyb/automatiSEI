"""Coleta automaticamente os processos de todos os Blocos Internos do SEI."""

import csv
import time
from pathlib import Path
from urllib.parse import urljoin

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.common.exceptions import NoSuchElementException, TimeoutException

from sei_browser import obter_driver_edge, liberar_controle_edge


ARQUIVO_CSV = Path.cwd() / "processos_bloco_mg.csv"
URL_SEI = "https://www.sei.mg.gov.br/sei/"


def salvar_cabecalho():
    with ARQUIVO_CSV.open("w", newline="", encoding="utf-8-sig") as arquivo:
        csv.writer(arquivo, delimiter=";").writerow(["Processo", "Anotação", "Bloco"])


def salvar_processos(linhas):
    with ARQUIVO_CSV.open("a", newline="", encoding="utf-8-sig") as arquivo:
        csv.writer(arquivo, delimiter=";").writerows(linhas)


def texto_celula(linha, rotulo):
    try:
        return linha.find_element(By.CSS_SELECTOR, f'td[data-label="{rotulo}"]').text.strip()
    except NoSuchElementException:
        return ""


def avancar_pagina(referencia):
    """Avança usando a paginação padrão do SEI e informa se havia outra página."""
    try:
        paginacao = Select(driver.find_element(By.ID, "selInfraPaginacaoSuperior"))
        if paginacao.first_selected_option.get_attribute("value") == paginacao.options[-1].get_attribute("value"):
            return False
    except NoSuchElementException:
        return False

    try:
        proxima = driver.find_element(By.ID, "lnkInfraProximaPaginaSuperior")
        driver.execute_script("arguments[0].click();", proxima)
    except NoSuchElementException:
        return False

    try:
        WebDriverWait(driver, 20).until(EC.staleness_of(referencia))
    except TimeoutException:
        time.sleep(2)
    return True


def abrir_lista_blocos():
    driver.get(URL_SEI)
    try:
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.ID, "txtPesquisaRapida"))
        )
    except TimeoutException as erro:
        raise RuntimeError("Sessão do SEI não ativa. Clique em 'Entrar no SEI' no painel e tente novamente.") from erro

    link = WebDriverWait(driver, 30).until(
        EC.presence_of_element_located(
            (By.CSS_SELECTOR, 'a[link="bloco_interno_listar"], a[href*="acao=bloco_interno_listar"]')
        )
    )
    driver.get(urljoin(driver.current_url, link.get_attribute("href")))
    WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.ID, "tblBlocos"))
    )


def listar_blocos():
    """Retorna todos os blocos visíveis na listagem, inclusive os paginados."""
    blocos = []
    vistos = set()
    pagina = 1

    while True:
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.ID, "tblBlocos"))
        )
        linhas = driver.find_elements(By.CSS_SELECTOR, "#tblBlocos tr")
        encontrados = 0
        for linha in linhas:
            try:
                link = linha.find_element(
                    By.CSS_SELECTOR,
                    'td[data-label="Número"] a[href*="acao=rel_bloco_protocolo_listar"]',
                )
            except NoSuchElementException:
                continue
            numero = link.text.strip()
            descricao = texto_celula(linha, "Descrição")
            chave = numero or link.get_attribute("href")
            if not chave or chave in vistos:
                continue
            vistos.add(chave)
            nome = f"{numero} - {descricao}" if descricao else numero
            blocos.append((nome, urljoin(driver.current_url, link.get_attribute("href"))))
            encontrados += 1

        print(f"Página de blocos {pagina}: {encontrados} blocos encontrados.")
        referencia = linhas[-1] if linhas else driver.find_element(By.ID, "tblBlocos")
        if not avancar_pagina(referencia):
            break
        pagina += 1

    return blocos


def coletar_processos_do_bloco(nome_bloco, endereco, vistos):
    driver.get(endereco)
    WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.ID, "tblProtocolosBlocos"))
    )

    total_bloco = 0
    while True:
        linhas = []
        tabela = driver.find_element(By.ID, "tblProtocolosBlocos")
        for linha in driver.find_elements(By.CSS_SELECTOR, "#tblProtocolosBlocos tr"):
            try:
                link = linha.find_element(
                    By.CSS_SELECTOR,
                    'td[data-label="Processo"] a[href*="procedimento_trabalhar"]',
                )
            except NoSuchElementException:
                continue
            numero = link.text.strip()
            anotacao = texto_celula(linha, "Anotações") or texto_celula(linha, "Anotação")
            chave = (nome_bloco, numero)
            if numero and chave not in vistos:
                vistos.add(chave)
                linhas.append([numero, anotacao, nome_bloco])

        salvar_processos(linhas)
        total_bloco += len(linhas)
        print(f"BLOCO: {nome_bloco}")
        print(f"Processos coletados nesta página: {len(linhas)}.")

        if not avancar_pagina(tabela):
            break

    return total_bloco


print("Conectando ao Edge com a sessão do SEI...")
driver = obter_driver_edge()
driver.set_page_load_timeout(120)

total_processos = 0
erros = 0

try:
    abrir_lista_blocos()
    blocos = listar_blocos()
    print(f"Foram encontrados {len(blocos)} blocos internos. Iniciando a coleta dos processos...")
    salvar_cabecalho()
    vistos_processos = set()

    for indice, (nome_bloco, endereco) in enumerate(blocos, start=1):
        try:
            print(f"\n[{indice}/{len(blocos)}] Coletando bloco: {nome_bloco}")
            total_processos += coletar_processos_do_bloco(nome_bloco, endereco, vistos_processos)
        except Exception as erro:
            erros += 1
            print(f"ATENÇÃO: não foi possível coletar o bloco '{nome_bloco}': {erro}")

finally:
    liberar_controle_edge(driver)

print(f"\nColeta finalizada: {total_processos} processos em '{ARQUIVO_CSV}'.")
if erros:
    print(f"Blocos com falha na coleta: {erros}.")
