"""Gerencia uma única sessão Edge durante a vida do worker do painel."""

import io
import os
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import SessionNotCreatedException, WebDriverException
from selenium.webdriver.edge.service import Service
from webdriver_manager.microsoft import EdgeChromiumDriverManager


_DRIVER = None
URL_BASE_DRIVER_OFICIAL = "https://msedgedriver.microsoft.com"


def pasta_perfil_edge():
    perfil_da_sessao = os.environ.get("AUTOMATISEI_PROFILE_DIR")
    if perfil_da_sessao:
        perfil = Path(perfil_da_sessao)
        perfil.mkdir(parents=True, exist_ok=True)
        return perfil
    local_app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    perfil = local_app_data / "AutomatiSEI" / "EdgeProfile"
    perfil.mkdir(parents=True, exist_ok=True)
    return perfil


def pasta_cache_drivers():
    local_app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    pasta = local_app_data / "AutomatiSEI" / "drivers"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def criar_opcoes_edge():
    opcoes = webdriver.EdgeOptions()
    opcoes.add_argument(f"--user-data-dir={pasta_perfil_edge()}")
    pasta_download = Path.cwd() / "processos_mg" / "temporarios"
    pasta_download.mkdir(parents=True, exist_ok=True)
    opcoes.add_experimental_option("prefs", {
        "download.default_directory": str(pasta_download.resolve()),
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "plugins.always_open_pdf_externally": True,
        "profile.default_content_setting_values.automatic_downloads": 1,
        "safebrowsing.enabled": True,
    })
    return opcoes


def detectar_versao_edge():
    """Detecta a versão instalada do Microsoft Edge no Windows (ex.: '126.0.2592.56')."""
    padrao = re.compile(r"^\d+\.\d+\.\d+\.\d+$")
    if os.name == "nt":
        try:
            import winreg

            chaves = [
                (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Edge\BLBeacon", "version"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{56EB18F8-B008-4CBD-B6D2-8C97FE7E9062}", "pv"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{56EB18F8-B008-4CBD-B6D2-8C97FE7E9062}", "pv"),
            ]
            for hive, subkey, valor in chaves:
                try:
                    with winreg.OpenKey(hive, subkey) as chave:
                        versao, _ = winreg.QueryValueEx(chave, valor)
                        versao = str(versao).strip()
                        if padrao.match(versao):
                            return versao
                except OSError:
                    continue
        except Exception:
            pass

        for base in (
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application",
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application",
        ):
            if base.is_dir():
                versoes = [p.name for p in base.iterdir() if p.is_dir() and padrao.match(p.name)]
                if versoes:
                    versoes.sort(key=lambda v: tuple(int(x) for x in v.split(".")), reverse=True)
                    return versoes[0]
    return None


def candidatos_driver_local(versao_edge=None):
    """Retorna caminhos locais de msedgedriver.exe em ordem de prioridade."""
    candidatos = []
    vistos = set()

    def adicionar(caminho):
        if not caminho:
            return
        try:
            p = Path(caminho).resolve()
        except OSError:
            return
        chave = str(p).lower()
        if p.is_file() and chave not in vistos:
            vistos.add(chave)
            candidatos.append(p)

    def adicionar_pasta_drivers(pasta):
        if not pasta or not pasta.is_dir():
            return
        encontrados = sorted(
            pasta.rglob("msedgedriver.exe"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for item in encontrados:
            adicionar(item)

    base_app = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent

    # 1. Ao lado do executável (ou do script) e pasta drivers/
    adicionar(base_app / "msedgedriver.exe")
    adicionar_pasta_drivers(base_app / "drivers")
    adicionar(Path.cwd() / "msedgedriver.exe")
    adicionar_pasta_drivers(Path.cwd() / "drivers")

    # 2. Embutido no pacote PyInstaller (--onefile)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        pasta_mei = Path(meipass)
        adicionar_pasta_drivers(pasta_mei / "drivers")
        adicionar(pasta_mei / "msedgedriver.exe")

    # 3. Cache local do AutomatiSEI, PATH, webdriver-manager e Selenium Manager
    adicionar_pasta_drivers(pasta_cache_drivers())
    no_path = shutil.which("msedgedriver")
    if no_path:
        adicionar(no_path)
    for raiz in (
        Path.home() / ".wdm" / "drivers" / "edgedriver",
        Path.home() / ".cache" / "selenium" / "msedgedriver",
    ):
        adicionar_pasta_drivers(raiz)

    if versao_edge:
        major = versao_edge.split(".")[0]

        def prioridade(caminho):
            partes = [parte.lower() for parte in caminho.parts]
            texto = str(caminho).lower()
            if versao_edge.lower() in texto:
                return 0
            if major in partes or f"_{major}" in texto or f"-{major}" in texto:
                return 1
            return 2

        candidatos.sort(key=prioridade)

    return candidatos


def _baixar_zip_driver(versao):
    url = f"{URL_BASE_DRIVER_OFICIAL}/{versao}/edgedriver_win64.zip"
    req = urllib.request.Request(url, headers={"User-Agent": "AutomatiSEI"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        dados = resp.read()
    destino_dir = pasta_cache_drivers() / versao
    destino_dir.mkdir(parents=True, exist_ok=True)
    destino_exe = destino_dir / "msedgedriver.exe"
    with zipfile.ZipFile(io.BytesIO(dados)) as arquivo_zip:
        for nome in arquivo_zip.namelist():
            if nome.lower().endswith("msedgedriver.exe"):
                with arquivo_zip.open(nome) as origem, destino_exe.open("wb") as saida:
                    shutil.copyfileobj(origem, saida)
                return destino_exe
    raise RuntimeError(f"msedgedriver.exe não encontrado no ZIP de {url}")


def baixar_driver_oficial(versao_edge):
    """Baixa o msedgedriver diretamente do domínio oficial msedgedriver.microsoft.com."""
    if not versao_edge:
        return None
    try:
        return _baixar_zip_driver(versao_edge)
    except Exception:
        pass

    major = versao_edge.split(".")[0]
    url_latest = f"{URL_BASE_DRIVER_OFICIAL}/LATEST_RELEASE_{major}_WINDOWS"
    req = urllib.request.Request(url_latest, headers={"User-Agent": "AutomatiSEI"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        bruto = resp.read()
    for codificacao in ("utf-16", "utf-8-sig", "utf-8", "latin-1"):
        try:
            versao_resolvida = bruto.decode(codificacao).strip().replace("\x00", "")
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", versao_resolvida):
                return _baixar_zip_driver(versao_resolvida)
        except Exception:
            continue
    return None


def _iniciar_edge(opcoes):
    erros = []
    versao_edge = detectar_versao_edge()

    # 1. Tenta primeiro todos os drivers locais (priorizando a versão instalada do Edge)
    for caminho in candidatos_driver_local(versao_edge):
        try:
            return webdriver.Edge(service=Service(str(caminho)), options=opcoes)
        except (SessionNotCreatedException, WebDriverException, OSError) as erro:
            erros.append(f"{caminho}: {erro}")

    # 2. Fallback online: servidor oficial atual da Microsoft (msedgedriver.microsoft.com)
    if versao_edge:
        try:
            baixado_oficial = baixar_driver_oficial(versao_edge)
            if baixado_oficial:
                return webdriver.Edge(service=Service(str(baixado_oficial)), options=opcoes)
        except Exception as erro:
            erros.append(f"msedgedriver.microsoft.com ({versao_edge}): {erro}")

    # 3. Fallback online: webdriver-manager
    try:
        baixado = EdgeChromiumDriverManager().install()
        return webdriver.Edge(service=Service(baixado), options=opcoes)
    except Exception as erro:
        erros.append(f"webdriver-manager: {erro}")

    # 4. Último fallback: Selenium Manager nativo
    try:
        return webdriver.Edge(options=opcoes)
    except Exception as erro:
        erros.append(f"selenium-manager: {erro}")

    dica_url = (
        f"\nLink oficial para a versão detectada ({versao_edge}): "
        f"{URL_BASE_DRIVER_OFICIAL}/{versao_edge}/edgedriver_win64.zip"
        if versao_edge
        else ""
    )
    detalhes = "\n".join(erros[-3:])
    raise RuntimeError(
        "Não foi possível iniciar o Microsoft Edge com um driver compatível.\n"
        "Se a internet desta máquina bloquear o download automático, coloque o arquivo "
        "'msedgedriver.exe' compatível com a versão do Edge desta máquina na mesma pasta do AutomatiSEI.exe"
        " (ou em drivers\\<versao>\\msedgedriver.exe)."
        f"{dica_url}\n"
        f"Detalhes:\n{detalhes}"
    )


def obter_driver_edge(opcoes=None):
    """Retorna o mesmo WebDriver para todas as tarefas do worker persistente."""
    global _DRIVER
    if _DRIVER is not None:
        try:
            handles = _DRIVER.window_handles
            if handles:
                return _DRIVER
        except Exception:
            pass
        try:
            _DRIVER.quit()
        except Exception:
            pass
        _DRIVER = None

    _DRIVER = _iniciar_edge(opcoes or criar_opcoes_edge())
    return _DRIVER


def liberar_controle_edge(driver):
    """Mantém a sessão aberta entre tarefas; o worker encerra o driver ao sair."""
    return None


def fechar_driver_edge():
    global _DRIVER
    if _DRIVER is not None:
        try:
            _DRIVER.quit()
        finally:
            _DRIVER = None
