import csv
import time
from pathlib import Path
from urllib.parse import urljoin

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from sei_browser import obter_driver_edge, liberar_controle_edge


URL_SEI = "https://www.sei.mg.gov.br/sei/"
ARQUIVO_CSV = Path.cwd() / "processos_acompanhamento.csv"


def gravar_linhas(linhas, modo):
    with ARQUIVO_CSV.open(modo, newline="", encoding="utf-8-sig") as arquivo:
        csv.writer(arquivo, delimiter=";").writerows(linhas)


print("Conectando ao Edge com a sessão do SEI...")
driver = obter_driver_edge()
driver.set_page_load_timeout(120)
vistos = set()
total = 0

try:
    driver.get(URL_SEI)
    try:
        WebDriverWait(driver, 5).until(
            EC.presence_of_element_located((By.ID, "tblAcompanhamentos"))
        )
    except TimeoutException:
        print("Abrindo Acompanhamento Especial no menu do SEI...")
        link_acompanhamento = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, 'a[link="acompanhamento_listar"], a[href*="acao=acompanhamento_listar"]')
            )
        )
        destino = urljoin(driver.current_url, link_acompanhamento.get_attribute("href"))
        # Navegar pelo href preserva o hash de sessão/unidade gerado pelo SEI
        # e funciona mesmo quando o menu lateral está recolhido.
        driver.get(destino)
        try:
            WebDriverWait(driver, 45).until(
                EC.presence_of_element_located((By.ID, "tblAcompanhamentos"))
            )
        except TimeoutException as erro:
            raise RuntimeError(
                "O SEI abriu o endereço de Acompanhamento Especial, mas a tabela não apareceu. "
                f"Página atual: {driver.current_url}"
            ) from erro

    try:
        grupo_filtro = Select(driver.find_element(By.ID, "selGrupoAcompanhamento"))
        if grupo_filtro.first_selected_option.text.strip().lower() != "todos":
            pagina_anterior = driver.find_element(By.ID, "tblAcompanhamentos")
            grupo_filtro.select_by_value("")
            try:
                WebDriverWait(driver, 20).until(EC.staleness_of(pagina_anterior))
            except TimeoutException:
                time.sleep(2)
            WebDriverWait(driver, 30).until(
                EC.presence_of_element_located((By.ID, "tblAcompanhamentos"))
            )
    except NoSuchElementException:
        pass

    gravar_linhas([["Processo", "Grupo", "Observação"]], "w")

    while True:
        tabela = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.ID, "tblAcompanhamentos"))
        )
        linhas = []
        for linha in driver.find_elements(By.CSS_SELECTOR, "#tblAcompanhamentos tr"):
            try:
                numero = linha.find_element(
                    By.CSS_SELECTOR, 'td[data-label="Processo"] a[href*="procedimento_trabalhar"]'
                ).text.strip()
            except NoSuchElementException:
                continue

            def texto_coluna(rotulo):
                try:
                    return linha.find_element(
                        By.CSS_SELECTOR, f'td[data-label="{rotulo}"]'
                    ).text.strip()
                except NoSuchElementException:
                    return ""

            grupo = texto_coluna("Grupo")
            observacao = texto_coluna("Observação")
            chave = (numero, grupo, observacao)
            if numero and chave not in vistos:
                vistos.add(chave)
                linhas.append([numero, grupo, observacao])

        gravar_linhas(linhas, "a")
        total += len(linhas)
        print(f"Página coletada: {len(linhas)} processos (total: {total}).")

        try:
            paginacao = Select(driver.find_element(By.ID, "selInfraPaginacaoSuperior"))
            if not paginacao.options:
                break
            pagina_atual = paginacao.first_selected_option.get_attribute("value")
            ultima_pagina = paginacao.options[-1].get_attribute("value")
            if pagina_atual == ultima_pagina:
                break
        except NoSuchElementException:
            # Quando todos os processos cabem em uma única página, o SEI não exibe o seletor de paginação.
            break

        try:
            proxima = driver.find_element(By.ID, "lnkInfraProximaPaginaSuperior")
            driver.execute_script("arguments[0].click();", proxima)
        except NoSuchElementException:
            break
        try:
            WebDriverWait(driver, 20).until(EC.staleness_of(tabela))
        except TimeoutException:
            time.sleep(2)

finally:
    liberar_controle_edge(driver)

print(f"\nColeta finalizada: {total} registros em '{ARQUIVO_CSV}'.")
