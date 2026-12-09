"""Painel gráfico para iniciar e acompanhar os utilitários AutomatiSEI."""

import os
import csv
import importlib.util
import json
import queue
import re
import runpy
import subprocess
import sys
import threading
import traceback
import uuid
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from processos_csv import carregar_processos


FROZEN = getattr(sys, "frozen", False)
BASE_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
OUTPUT_DIR = BASE_DIR / "processos_mg"
CSV_DEFAULT = BASE_DIR / "processos_bloco_mg.csv"
TASKS = {
    "login": ("Entrar no SEI", "automatiSEI-login.py"),
    "coletar": ("Coletar todos os blocos internos", "automatiSEI-busca_processos.py"),
    "acompanhamento": ("Coletar Acompanhamento Especial", "automatiSEI-busca_acompanhamento.py"),
    "zip": ("Baixar processos em ZIP", "automatiSEI-download_zip.py"),
    "pdf": ("Baixar processos em PDF", "automatiSEI-download_pdf.py"),
}
CSV_ACOMPANHAMENTO = BASE_DIR / "processos_acompanhamento.csv"


def worker_main():
    if len(sys.argv) > 1 and sys.argv[1] == "--worker-daemon":
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace", line_buffering=True)
        while True:
            linha = sys.stdin.readline()
            if not linha:
                break
            try:
                comando = json.loads(linha)
            except json.JSONDecodeError:
                continue
            task = comando.get("task")
            if task == "__quit__":
                try:
                    from sei_browser import fechar_driver_edge
                    fechar_driver_edge()
                except Exception:
                    traceback.print_exc()
                return True
            if task not in TASKS:
                print(f"Tarefa desconhecida: {task}", flush=True)
                print("__AUTOMATISEI_DONE__:1", flush=True)
                continue
            script_path = RESOURCE_DIR / TASKS[task][1]
            sys.argv = [str(script_path)] + comando.get("args", [])
            codigo = 0
            try:
                runpy.run_path(str(script_path), run_name="__main__")
            except SystemExit as erro:
                codigo = erro.code if isinstance(erro.code, int) else (1 if erro.code else 0)
            except BaseException:
                traceback.print_exc()
                codigo = 1
            finally:
                sys.argv = [str(Path(__file__).resolve()), "--worker-daemon"]
            print(f"__AUTOMATISEI_DONE__:{codigo}", flush=True)
        return True

    if len(sys.argv) > 2 and sys.argv[1] == "--worker":
        task = sys.argv[2]
        script = TASKS[task][1]
        script_path = RESOURCE_DIR / script
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace", line_buffering=True)
        sys.argv = [str(script_path)] + sys.argv[3:]
        runpy.run_path(str(script_path), run_name="__main__")
        return True
    return False


class AutomatiSEIApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AutomatiSEI | Painel de downloads")
        self.geometry("960x760")
        self.minsize(760, 600)
        self.configure(padx=18, pady=16)
        self.csv_path = tk.StringVar(value=str(CSV_DEFAULT))
        self.output_path = tk.StringVar(value=str(OUTPUT_DIR))
        self.status = tk.StringVar(value="Pronto")
        self.download_summary = tk.StringVar()
        self.messages = queue.Queue()
        self.process = None
        self.worker_daemon = False
        self.task_running = False
        self.awaiting_continue = False
        self.current_bloco = None
        self.current_processo = None
        self.last_download_task = None
        self.block_nodes = {}
        self.process_nodes = {}
        local_app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        self.edge_profile_dir = local_app_data / "AutomatiSEI" / "Sessoes" / uuid.uuid4().hex
        self.skip_file = self.edge_profile_dir / "ignorar_processos.txt"
        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.close_app)
        self.refresh_summary()
        self.after(150, self.poll_messages)

    def build_ui(self):
        ttk.Label(self, text="AutomatiSEI", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(
            self,
            text="Use 'Entrar no SEI' para abrir o navegador e faça o login manualmente. A coleta percorre todos os Blocos Internos e a sessão fica aberta para os downloads.",
        ).pack(anchor="w", pady=(2, 14))

        file_row = ttk.Frame(self)
        file_row.pack(fill="x", pady=(0, 12))
        ttk.Label(file_row, text="Lista de processos:").pack(side="left")
        ttk.Entry(file_row, textvariable=self.csv_path).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(file_row, text="Escolher CSV…", command=self.choose_csv).pack(side="right")

        output_row = ttk.Frame(self)
        output_row.pack(fill="x", pady=(0, 12))
        ttk.Label(output_row, text="Salvar downloads em:").pack(side="left")
        ttk.Entry(output_row, textvariable=self.output_path).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(output_row, text="Escolher pasta…", command=self.choose_output_dir).pack(side="right")

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(0, 12))
        for index, task in enumerate(("login", "coletar", "acompanhamento", "zip", "pdf")):
            ttk.Button(
                actions,
                text=TASKS[task][0],
                command=lambda t=task: self.start_task(t),
            ).grid(row=index // 2, column=index % 2, sticky="ew", padx=4, pady=4, ipady=5)
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)

        status_row = ttk.Frame(self)
        status_row.pack(fill="x", pady=(0, 8))
        ttk.Label(status_row, textvariable=self.status).pack(side="left")
        self.continue_button = ttk.Button(
            status_row, text="Continuar", command=self.continue_task, state="disabled"
        )
        self.continue_button.pack(side="right")

        ttk.Label(self, textvariable=self.download_summary).pack(anchor="w", pady=(0, 8))
        self.build_process_list()
        ttk.Label(self, text="Andamento").pack(anchor="w")
        self.log = tk.Text(self, height=10, wrap="word", state="disabled", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, pady=(4, 8))

        footer = ttk.Frame(self)
        footer.pack(fill="x")
        ttk.Button(footer, text="Atualizar histórico", command=self.refresh_summary).pack(side="left")
        ttk.Button(footer, text="Abrir pasta dos downloads", command=self.open_output).pack(side="right")

    def build_process_list(self):
        frame = ttk.LabelFrame(self, text="Processos para download")
        frame.pack(fill="both", expand=False, pady=(0, 8))
        self.process_tree = ttk.Treeview(
            frame,
            columns=("processo", "situacao"),
            show="tree headings",
            height=9,
        )
        self.process_tree.heading("#0", text="Bloco")
        self.process_tree.heading("processo", text="Processo")
        self.process_tree.heading("situacao", text="Situação")
        self.process_tree.column("#0", width=260, stretch=True)
        self.process_tree.column("processo", width=220, stretch=False)
        self.process_tree.column("situacao", width=380, stretch=True)
        self.process_tree.tag_configure("sucesso", foreground="#16803c")
        self.process_tree.tag_configure("falha", foreground="#b42318")
        self.process_tree.tag_configure("atencao", foreground="#9a6700")
        self.process_tree.tag_configure("andamento", foreground="#9a6700")
        self.process_tree.tag_configure("ignorado", foreground="#667085")
        barra = ttk.Scrollbar(frame, orient="vertical", command=self.process_tree.yview)
        self.process_tree.configure(yscrollcommand=barra.set)
        self.process_tree.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=5)
        barra.pack(side="right", fill="y", padx=(0, 6), pady=5)
        self.process_tree.bind("<<TreeviewSelect>>", self.update_retry_button)
        self.process_tree.bind("<Double-1>", self.retry_selected)
        tree_actions = ttk.Frame(self)
        tree_actions.pack(fill="x", pady=(0, 8))
        self.retry_button = ttk.Button(
            tree_actions,
            text="Baixar selecionado novamente",
            command=self.retry_selected,
            state="disabled",
        )
        self.retry_button.pack(side="right")
        self.ignore_button = ttk.Button(
            tree_actions,
            text="Ignorar selecionado",
            command=self.ignore_selected,
            state="disabled",
        )
        self.ignore_button.pack(side="right", padx=(0, 8))

    def choose_csv(self):
        filename = filedialog.askopenfilename(
            title="Selecione a lista de processos",
            initialdir=str(Path(self.csv_path.get()).parent),
            filetypes=[("Planilhas CSV", "*.csv"), ("Todos os arquivos", "*.*")],
        )
        if filename:
            self.csv_path.set(filename)

    def choose_output_dir(self):
        folder = filedialog.askdirectory(
            title="Selecione onde salvar ZIPs e PDFs",
            initialdir=self.output_path.get(),
        )
        if folder:
            self.output_path.set(folder)
            self.refresh_summary()

    def load_download_list(self, caminho):
        self.process_tree.delete(*self.process_tree.get_children())
        self.block_nodes.clear()
        self.process_nodes.clear()
        try:
            processos = carregar_processos(caminho)
        except Exception as error:
            self.append_log(f"Não foi possível ler a lista de processos: {error}")
            return
        for bloco, processo in processos:
            self.ensure_process_row(bloco, processo, "Aguardando download", "")

    def ensure_process_row(self, bloco, processo, situacao, tag):
        chave_bloco = bloco.strip() or "Sem bloco"
        chave = (chave_bloco, processo)
        parent = self.block_nodes.get(chave_bloco)
        if parent is None:
            parent = self.process_tree.insert("", "end", text=chave_bloco, open=True, values=("", ""))
            self.block_nodes[chave_bloco] = parent
        item = self.process_nodes.get(chave)
        if item is None:
            item = self.process_tree.insert(parent, "end", text="", values=(processo, situacao), tags=(tag,) if tag else ())
            self.process_nodes[chave] = item
        else:
            self.process_tree.item(item, values=(processo, situacao), tags=(tag,) if tag else ())
        return item

    def update_process_status(self, bloco, processo, situacao, tag):
        if not processo:
            return
        item = self.ensure_process_row(bloco or "Sem bloco", processo, situacao, tag)
        self.process_tree.see(item)

    def update_retry_button(self, _event=None):
        selecionados = self.process_tree.selection()
        habilitar_retry = False
        habilitar_ignore = False
        if selecionados:
            item = selecionados[0]
            tags = set(self.process_tree.item(item, "tags"))
            eh_processo = bool(self.process_tree.parent(item))
            if tags & {"falha", "atencao"}:
                habilitar_retry = self.last_download_task in ("zip", "pdf") and not self.task_running
            if eh_processo and not (tags & {"sucesso", "ignorado"}):
                habilitar_ignore = True
        self.retry_button.configure(state="normal" if habilitar_retry else "disabled")
        self.ignore_button.configure(state="normal" if habilitar_ignore else "disabled")

    def ignore_selected(self):
        selecionados = self.process_tree.selection()
        if not selecionados:
            return
        item = selecionados[0]
        parent = self.process_tree.parent(item)
        if not parent:
            return
        processo, _situacao = self.process_tree.item(item, "values")
        bloco = self.process_tree.item(parent, "text") or "Sem bloco"
        try:
            self.skip_file.parent.mkdir(parents=True, exist_ok=True)
            with self.skip_file.open("a", encoding="utf-8") as arquivo:
                arquivo.write(f"{processo.strip()}\n")
        except OSError as error:
            messagebox.showerror("Falha ao ignorar processo", str(error))
            return
        self.update_process_status(bloco, processo, "Ignorado pelo usuário", "ignorado")
        self.append_log(f"Processo ignorado manualmente: {processo}")
        self.update_retry_button()

    def retry_selected(self, _event=None):
        selecionados = self.process_tree.selection()
        if not selecionados or self.task_running or self.last_download_task not in ("zip", "pdf"):
            return
        item = selecionados[0]
        if not (set(self.process_tree.item(item, "tags")) & {"falha", "atencao"}):
            return
        processo, _situacao = self.process_tree.item(item, "values")
        parent = self.process_tree.parent(item)
        bloco = self.process_tree.item(parent, "text") if parent else "Sem bloco"
        arquivo_retry = BASE_DIR / "processo_para_retentativa.csv"
        try:
            with arquivo_retry.open("w", newline="", encoding="utf-8-sig") as arquivo:
                csv.writer(arquivo, delimiter=";").writerows([
                    ["Bloco", "Processo"],
                    [bloco, processo],
                ])
        except OSError as error:
            messagebox.showerror("Falha ao preparar nova tentativa", str(error))
            return
        self.update_process_status(bloco, processo, "Aguardando nova tentativa", "andamento")
        self.start_task(self.last_download_task, arquivo_retry)

    def append_log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def start_task(self, task, source_path=None):
        if self.task_running:
            return
        if self.process and self.process.poll() is None and not self.worker_daemon:
            return
        if not FROZEN:
            missing = [
                module for module in ("selenium", "webdriver_manager")
                if importlib.util.find_spec(module) is None
            ]
            if missing:
                requirements_file = BASE_DIR / "requirements.txt"
                instalar = messagebox.askyesno(
                    "Dependências não instaladas",
                    "O painel não encontrou: " + ", ".join(missing) + ".\n\n"
                    "Deseja instalar agora usando o mesmo Python? É necessário acesso à internet.",
                )
                if instalar:
                    self.install_dependencies(task, requirements_file)
                return
        caminho_lista = Path(source_path or self.csv_path.get())
        pasta_saida = Path(self.output_path.get())
        if task in ("zip", "pdf") and not caminho_lista.is_file():
            messagebox.showerror("CSV não encontrado", "Escolha um arquivo CSV de processos antes de baixar.")
            return
        if task in ("zip", "pdf"):
            self.last_download_task = task
            self.current_bloco = None
            self.current_processo = None
            try:
                if self.skip_file.exists():
                    self.skip_file.unlink()
            except OSError:
                pass
            if source_path is None:
                self.load_download_list(caminho_lista)

        iniciar_worker = not (
            self.process and self.process.poll() is None and self.worker_daemon
        )
        if iniciar_worker:
            command = [sys.executable]
            if not FROZEN:
                command.append(str(Path(__file__).resolve()))
            command.append("--worker-daemon")
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            ambiente_worker = os.environ.copy()
            ambiente_worker["AUTOMATISEI_PROFILE_DIR"] = str(self.edge_profile_dir)
            ambiente_worker["AUTOMATISEI_SKIP_FILE"] = str(self.skip_file)
            try:
                self.process = subprocess.Popen(
                    command,
                    cwd=str(BASE_DIR),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=creationflags,
                    env=ambiente_worker,
                )
            except Exception as error:
                messagebox.showerror("Falha ao iniciar", str(error))
                return
            self.worker_daemon = True
            threading.Thread(target=self.read_output, daemon=True).start()

        argumentos = [str(caminho_lista), str(pasta_saida)] if task in ("zip", "pdf") else []
        try:
            self.process.stdin.write(json.dumps({"task": task, "args": argumentos}) + "\n")
            self.process.stdin.flush()
        except Exception as error:
            messagebox.showerror("Falha ao enviar tarefa", str(error))
            self.worker_daemon = False
            return

        self.task_running = True
        self.update_retry_button()
        self.awaiting_continue = False
        self.active_task = task
        self.continue_button.configure(state="disabled")
        self.status.set(f"Executando: {TASKS[task][0]}")
        self.append_log(f"\n--- {TASKS[task][0]} ---")

    def install_dependencies(self, resume_task, requirements_file):
        command = [sys.executable, "-m", "pip", "install", "-r", str(requirements_file)]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.process = subprocess.Popen(
                command,
                cwd=str(BASE_DIR),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
        except Exception as error:
            messagebox.showerror("Falha ao instalar dependências", str(error))
            return

        self.active_task = "install_dependencies"
        self.worker_daemon = False
        self.resume_task = resume_task
        self.status.set("Instalando dependências…")
        self.append_log("\n--- Instalação das dependências ---")
        threading.Thread(target=self.read_output, daemon=True).start()

    def read_output(self):
        process = self.process
        if not process or not process.stdout:
            return
        encontrou_fim = False
        for line in process.stdout:
            limpa = line.rstrip()
            if limpa.startswith("__AUTOMATISEI_DONE__:"):
                encontrou_fim = True
                try:
                    codigo = int(limpa.partition(":")[2])
                except ValueError:
                    codigo = 1
                self.messages.put(("done", codigo))
            else:
                self.messages.put(("line", limpa))
        codigo = process.wait()
        if not encontrou_fim:
            self.messages.put(("done", codigo if codigo is not None else 1))

    def process_download_log(self, linha):
        bloco = re.match(r"^BLOCO:\s*(.+)$", linha)
        if bloco:
            self.current_bloco = bloco.group(1).strip() or "Sem bloco"
            return
        processo = re.match(r"^PROCESSO:\s*(.+)$", linha)
        if processo:
            self.current_processo = processo.group(1).strip()
            self.update_process_status(self.current_bloco, self.current_processo, "Em andamento", "andamento")
            return
        if not self.current_processo:
            return
        if linha.startswith("Arquivo já existe") or linha.startswith("Download concluído:"):
            self.update_process_status(self.current_bloco, self.current_processo, "Baixado", "sucesso")
        elif linha.startswith("PROCESSO IGNORADO PELO USUÁRIO:"):
            self.update_process_status(self.current_bloco, self.current_processo, "Ignorado pelo usuário", "ignorado")
        elif linha.startswith("PROCESSO IGNORADO:"):
            self.update_process_status(self.current_bloco, self.current_processo, "Ignorado", "atencao")
        elif linha.startswith("ERRO AO PROCESSAR:") or linha.startswith("Detalhe:"):
            detalhe = linha.partition(":")[2].strip()
            if "setdbliddocumento" in detalhe.lower() and "array vazio" in detalhe.lower():
                detalhe = (
                    "ATENÇÃO: processo ignorado — sem documentos válidos para gerar "
                    "(setDblIdDocumento: array vazio; confira se o processo está vazio ou "
                    "se há apenas documentos sem assinatura/minutas)."
                )
            if detalhe.upper().startswith("ATENÇÃO:"):
                self.update_process_status(self.current_bloco, self.current_processo, detalhe, "atencao")
                return
            situacao = "Falhou" if not detalhe else f"Falhou: {detalhe}"
            self.update_process_status(self.current_bloco, self.current_processo, situacao, "falha")

    def poll_messages(self):
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "line":
                    self.append_log(value)
                    if getattr(self, "active_task", None) in ("zip", "pdf"):
                        self.process_download_log(value)
                    elif getattr(self, "active_task", None) == "login" and value.startswith("ATENÇÃO:"):
                        mensagem = value.partition(":")[2].strip()
                        self.status.set("Usuário ou senha incorretos. Tente novamente no Edge.")
                        self.after(
                            10,
                            lambda msg=mensagem: messagebox.showwarning("Erro no login do SEI", msg),
                        )
                    lowered = value.lower()
                    if (
                        "pressione enter" in lowered
                        or "clique em continuar" in lowered
                        or "continuar no painel" in lowered
                        or "confirme para continuar" in lowered
                    ):
                        self.awaiting_continue = True
                        self.continue_button.configure(state="normal")
                        self.status.set("Faça a etapa solicitada no Edge e clique em Continuar")
                else:
                    if value != 0 and getattr(self, "active_task", None) in ("zip", "pdf") and self.current_processo:
                        self.update_process_status(
                            self.current_bloco,
                            self.current_processo,
                            "Falhou: a automação foi interrompida",
                            "falha",
                        )
                    self.task_running = False
                    if self.process and self.process.poll() is not None:
                        self.worker_daemon = False
                    self.awaiting_continue = False
                    self.continue_button.configure(state="disabled")
                    self.status.set("Concluído" if value == 0 else f"Finalizado com código {value}")
                    if value == 0 and getattr(self, "active_task", None) == "acompanhamento":
                        self.csv_path.set(str(CSV_ACOMPANHAMENTO))
                    elif value == 0 and getattr(self, "active_task", None) == "coletar":
                        self.csv_path.set(str(CSV_DEFAULT))
                    self.refresh_summary()
                    self.update_retry_button()
                    if getattr(self, "active_task", None) == "install_dependencies":
                        task = self.resume_task if value == 0 else None
                        self.resume_task = None
                        if task:
                            self.status.set("Dependências instaladas; iniciando a tarefa…")
                            self.after(400, lambda pending=task: self.start_task(pending))
        except queue.Empty:
            pass
        self.after(150, self.poll_messages)

    def continue_task(self):
        if self.process and self.awaiting_continue and self.process.stdin:
            self.process.stdin.write("\n")
            self.process.stdin.flush()
            self.awaiting_continue = False
            self.continue_button.configure(state="disabled")
            self.status.set("Continuando automação…")

    def close_app(self):
        if self.worker_daemon and self.process and self.process.poll() is None:
            try:
                if self.task_running:
                    self.process.terminate()
                else:
                    self.process.stdin.write(json.dumps({"task": "__quit__"}) + "\n")
                    self.process.stdin.flush()
            except Exception:
                self.process.terminate()
        self.destroy()

    def refresh_summary(self):
        output_dir = Path(self.output_path.get())
        zip_count = sum(1 for _ in output_dir.rglob("*.zip")) if output_dir.exists() else 0
        pdf_count = sum(1 for _ in output_dir.rglob("*.pdf")) if output_dir.exists() else 0
        self.download_summary.set(
            f"Arquivos já baixados: {zip_count} ZIP · {pdf_count} PDF. "
            "Ao repetir a execução, os arquivos existentes são ignorados."
        )

    def open_output(self):
        output_dir = Path(self.output_path.get())
        output_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(output_dir))
        else:
            messagebox.showinfo("Pasta de downloads", str(output_dir))


if __name__ == "__main__":
    if not worker_main():
        AutomatiSEIApp().mainloop()
