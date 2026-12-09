"""Abre o SEI para login manual e mantém o navegador disponível para as tarefas."""

import sys
import time

from selenium.common.exceptions import (
    InvalidSessionIdException,
    NoAlertPresentException,
    NoSuchElementException,
    NoSuchWindowException,
    UnexpectedAlertPresentException,
)
from selenium.webdriver.common.by import By

from sei_browser import obter_driver_edge, liberar_controle_edge


URL_SEI = "https://www.sei.mg.gov.br/sei/"
TIMEOUT_LOGIN = 300


def descrever_alerta_login(texto_alerta):
    texto = (texto_alerta or "").strip()
    normalizado = texto.lower()
    if ("usu" in normalizado or "senha" in normalizado) and "inv" in normalizado:
        return "ATENÇÃO: Usuário ou senha incorretos. Verifique seus dados e tente fazer login novamente no Edge."
    if texto:
        return f"ATENÇÃO: O SEI exibiu o alerta '{texto}'. Verifique os dados e tente fazer login novamente no Edge."
    return "ATENÇÃO: Usuário ou senha incorretos ou dados de login inválidos. Tente fazer login novamente no Edge."


def aguardar_login(driver, timeout=TIMEOUT_LOGIN):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        try:
            alerta = driver.switch_to.alert
            texto = alerta.text
            alerta.accept()
            print(descrever_alerta_login(texto), flush=True)
            time.sleep(0.5)
            continue
        except NoAlertPresentException:
            pass
        except (NoSuchWindowException, InvalidSessionIdException):
            print("A janela do Edge foi fechada antes da conclusão do login.", flush=True)
            return False

        try:
            if driver.find_elements(By.ID, "txtPesquisaRapida"):
                return True
        except UnexpectedAlertPresentException as erro:
            texto = getattr(erro, "alert_text", "") or ""
            try:
                driver.switch_to.alert.accept()
            except Exception:
                pass
            print(descrever_alerta_login(texto), flush=True)
            time.sleep(0.5)
            continue
        except NoSuchElementException:
            pass
        except (NoSuchWindowException, InvalidSessionIdException):
            print("A janela do Edge foi fechada antes da conclusão do login.", flush=True)
            return False

        time.sleep(0.5)

    print("Tempo limite de login esgotado. Clique em 'Entrar no SEI' novamente para tentar outra vez.", flush=True)
    return False


driver = obter_driver_edge()

try:
    driver.get(URL_SEI)
    print(
        "Faça login no SEI na janela do Edge. O navegador permanecerá aberto para as próximas tarefas.",
        flush=True,
    )
    if aguardar_login(driver):
        print(
            "Login detectado. A sessão do Edge permanece aberta e poderá ser usada nos downloads.",
            flush=True,
        )
    else:
        sys.exit(1)
finally:
    liberar_controle_edge(driver)
