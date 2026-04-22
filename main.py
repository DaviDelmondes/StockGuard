import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import traceback
import os
import sys
import webbrowser
from datetime import datetime

if getattr(sys, 'frozen', False):
    os.chdir(os.path.dirname(sys.executable))
    # No exe --windowed o stdout/stderr usam CP1252 e crasham com Unicode.
    # Redireciona para devnull com UTF-8 para eliminar o problema de vez.
    import io
    sys.stdout = io.TextIOWrapper(open(os.devnull, "wb"), encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(open(os.devnull, "wb"), encoding="utf-8", errors="replace")
else:
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    # Em desenvolvimento, garante UTF-8 no terminal
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

for _pasta in ("dados", "relatorios", "etiquetas"):
    os.makedirs(_pasta, exist_ok=True)

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

import funcao1_ruptura
import funcao2_despesas
import funcao3_etiquetas

try:
    from tkinterweb import HtmlFrame
    _WEB = "tkinterweb"
except ImportError:
    try:
        from tkhtmlview import HTMLLabel
        _WEB = "tkhtmlview"
    except ImportError:
        _WEB = None

try:
    import webview as _pywebview
    _HAS_PYWEBVIEW = True
except ImportError:
    _pywebview = None
    _HAS_PYWEBVIEW = False

# ── PALETA PREMIUM DARK ──────────────────────────────────────────────────────
BG_MAIN    = "#0F172A"
BG_CARD    = "#1E293B"
BG_DARK    = "#0B1222"
BG_INPUT   = "#1B3358"
BG_HOVER   = "#263352"

C_BLUE     = "#3B82F6"
C_GREEN    = "#10B981"
C_ORANGE   = "#F59E0B"
C_RED      = "#EF4444"
C_PURPLE   = "#8B5CF6"

C_BLUE_H   = "#60A5FA"
C_GREEN_H  = "#34D399"
C_ORANGE_H = "#FCD34D"
C_RED_H    = "#F87171"
C_PURPLE_H = "#A78BFA"

TEXT_WHITE = "#F8FAFC"
TEXT_DIM   = "#94A3B8"
TEXT_MUTED = "#475569"

VERMELHO   = "#EF4444"
AMARELO    = "#F59E0B"
VERDE      = "#10B981"

DEV_LINKEDIN = "https://www.linkedin.com/in/davidelmondes/"

FNT_TITLE = ("Arial", 15, "bold")
FNT_HEAD  = ("Arial", 11, "bold")
FNT_BODY  = ("Arial", 10)
FNT_SMALL = ("Arial", 9)
FNT_BTN   = ("Arial", 10, "bold")
FNT_TAB   = ("Arial", 10, "bold")
FNT_MONO  = ("Courier", 10)

plt.rcParams.update({
    "figure.facecolor": BG_CARD,
    "axes.facecolor":   BG_DARK,
    "text.color":       TEXT_WHITE,
    "axes.labelcolor":  TEXT_WHITE,
    "xtick.color":      TEXT_DIM,
    "ytick.color":      TEXT_DIM,
    "axes.edgecolor":   "#2C3E50",
    "axes.titlecolor":  TEXT_WHITE,
})


# ============================================================================
# Utilitarios
# ============================================================================

def _scrollframe(parent, bg=BG_MAIN):
    outer = tk.Frame(parent, bg=bg)
    vsb   = ttk.Scrollbar(outer, orient="vertical")
    cv    = tk.Canvas(outer, yscrollcommand=vsb.set, highlightthickness=0, bg=bg)
    vsb.config(command=cv.yview)
    vsb.pack(side="right", fill="y")
    cv.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(cv, bg=bg)
    wid   = cv.create_window((0, 0), window=inner, anchor="nw")
    cv.bind("<Configure>", lambda e: cv.itemconfig(wid, width=e.width))
    inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
    cv.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-1*(e.delta/120)), "units"))
    inner.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-1*(e.delta/120)), "units"))
    return outer, cv, inner


def _embed_fig(fig: Figure, parent: tk.Widget):
    for w in parent.winfo_children():
        w.destroy()
    fc = FigureCanvasTkAgg(fig, master=parent)
    fc.draw()
    fc.get_tk_widget().pack(fill="both", expand=True)
    return fc


# ============================================================================
# Botao com hover
# ============================================================================

class HoverButton(tk.Button):
    def __init__(self, master, bg_n, bg_h, **kw):
        kw.setdefault("relief", "flat")
        kw.setdefault("bd", 0)
        kw.setdefault("cursor", "hand2")
        kw.setdefault("fg", TEXT_WHITE)
        kw.setdefault("activeforeground", TEXT_WHITE)
        kw.setdefault("font", FNT_BTN)
        kw.setdefault("padx", 18)
        kw.setdefault("pady", 9)
        super().__init__(master, bg=bg_n, activebackground=bg_h, **kw)
        self._n = bg_n
        self._h = bg_h
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _on_enter(self, _=None):
        if str(self["state"]) != "disabled":
            self.config(bg=self._h)

    def _on_leave(self, _=None):
        if str(self["state"]) != "disabled":
            self.config(bg=self._n)

    def disable(self):
        self.config(state="disabled", bg=BG_CARD, fg=TEXT_MUTED)

    def enable(self):
        self.config(state="normal", bg=self._n, fg=TEXT_WHITE)


# ============================================================================
# Splash Screen — fade-in + barra pulsante + 3 segundos
# ============================================================================

class SplashScreen(tk.Toplevel):
    _MSGS = [
        (0,  "Inicializando StockGuard..."),
        (22, "Carregando modulos de analise..."),
        (52, "Preparando interface grafica..."),
        (78, "Verificando dependencias..."),
        (95, "Tudo pronto!"),
    ]
    _GLOW = ["#3B82F6", "#60A5FA", "#93C5FD", "#BFDBFE", "#93C5FD", "#60A5FA"]

    def __init__(self, parent, callback):
        super().__init__(parent)
        self._cb     = callback
        self._prog   = 0.0
        self._glow_i = 0
        self.overrideredirect(True)
        W, H = 580, 340
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.geometry(f"{W}x{H}+{(sw-W)//2}+{(sh-H)//2}")
        self.configure(bg=BG_DARK)
        self.attributes("-alpha", 0.0)

        # Barras de acento coloridas
        tk.Frame(self, bg=C_BLUE,  height=4).place(x=0, y=0, relwidth=1)
        tk.Frame(self, bg=C_GREEN, height=2).place(x=0, y=H-2, relwidth=1)

        # Logo
        lf = tk.Frame(self, bg=BG_DARK)
        lf.place(relx=0.5, y=66, anchor="n")
        tk.Label(lf, text="STOCK", bg=BG_DARK, fg=TEXT_WHITE,
                 font=("Arial", 54, "bold")).pack(side="left")
        tk.Label(lf, text="GUARD", bg=BG_DARK, fg=C_BLUE,
                 font=("Arial", 54, "bold")).pack(side="left")

        tk.Label(self, text="Sistema Inteligente de Gestao de Supermercado",
                 bg=BG_DARK, fg=TEXT_DIM, font=("Arial", 10)).place(relx=0.5, y=168, anchor="n")

        # Separador
        tk.Frame(self, bg="#1E293B", height=1).place(x=60, y=210, width=W-120)

        # Trilha da barra
        tk.Frame(self, bg="#1E293B", height=8).place(x=60, y=248, width=W-120)
        self._bar = tk.Frame(self, bg=C_BLUE, height=8)
        self._bar.place(x=60, y=248, width=2)

        # Status
        self._lbl = tk.Label(self, text="", bg=BG_DARK, fg=TEXT_MUTED, font=("Arial", 9))
        self._lbl.place(relx=0.5, y=272, anchor="n")

        # Rodape
        tk.Label(self, text="v1.0  |  2026  |  TI Loja 060 - Guaianases",
                 bg=BG_DARK, fg="#1E3A5F", font=("Arial", 8)).place(relx=0.5, y=H-20, anchor="n")

        self._fade_in()

    def _fade_in(self, alpha=0.0):
        alpha = min(alpha + 0.07, 1.0)
        self.attributes("-alpha", alpha)
        if alpha < 1.0:
            self.after(18, lambda: self._fade_in(alpha))
        else:
            self._tick()
            self._pulse()

    def _pulse(self):
        if self._prog < 100:
            self._bar.config(bg=self._GLOW[self._glow_i % len(self._GLOW)])
            self._glow_i += 1
            self.after(160, self._pulse)
        else:
            self._bar.config(bg=C_BLUE)

    def _tick(self):
        self._prog = min(100.0, self._prog + 1.0)
        w = max(2, int(self._prog / 100 * (580 - 120)))
        self._bar.place(x=60, y=248, width=w)
        for thr, msg in reversed(self._MSGS):
            if self._prog >= thr:
                self._lbl.config(text=msg)
                break
        if self._prog < 100:
            self.after(25, self._tick)
        else:
            self.after(500, self._finish)

    def _finish(self):
        self.destroy()
        self._cb()


# ============================================================================
# Aplicacao principal
# ============================================================================

class StockGuardApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.withdraw()
        self.title("StockGuard - Sistema de Gestao Inteligente")
        self.geometry("1080x740")
        self.minsize(940, 660)
        self.configure(bg=BG_MAIN)
        self._setup_theme()
        self._colaboradores  = []
        self._selecionados   = []
        self._pages          = {}
        self._tab_btns       = {}
        self._tab_indicators = {}
        self._build_ui()
        SplashScreen(self, self._on_ready)

    # ── tema ttk ────────────────────────────────────────────────────────────
    def _setup_theme(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=BG_MAIN, foreground=TEXT_WHITE,
                    fieldbackground=BG_INPUT, insertcolor=TEXT_WHITE)
        s.configure("TFrame",     background=BG_MAIN)
        s.configure("TLabel",     background=BG_MAIN, foreground=TEXT_WHITE, font=FNT_BODY)
        s.configure("TScrollbar", background=BG_CARD, troughcolor=BG_DARK,
                    arrowcolor=TEXT_DIM, bordercolor=BG_DARK, gripcount=0)
        s.map("TScrollbar", background=[("active", BG_CARD)])

    def _on_ready(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    # ── construcao da UI ─────────────────────────────────────────────────────
    def _build_ui(self):
        # Cabecalho
        hdr = tk.Frame(self, bg=BG_DARK, height=60)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text="STOCK", bg=BG_DARK, fg=TEXT_WHITE,
                 font=("Arial", 22, "bold")).pack(side="left", padx=(18, 0), pady=10)
        tk.Label(hdr, text="GUARD", bg=BG_DARK, fg=C_BLUE,
                 font=("Arial", 22, "bold")).pack(side="left", pady=10)
        tk.Label(hdr, text="  Sistema de Gestao Inteligente",
                 bg=BG_DARK, fg=TEXT_MUTED, font=("Arial", 9)).pack(side="left", pady=16)
        date_str = datetime.now().strftime("%d/%m/%Y")
        tk.Label(hdr, text=date_str,
                 bg=BG_DARK, fg=TEXT_DIM, font=("Arial", 9)).pack(side="right", padx=18)

        tk.Frame(self, bg=C_BLUE, height=2).pack(fill="x")

        # Barra de abas
        tbar = tk.Frame(self, bg=BG_DARK)
        tbar.pack(fill="x")

        defs = [
            ("home",      "  Inicio  ",               C_ORANGE,  C_ORANGE_H),
            ("ruptura",   "  Ruptura de Estoque  ",   C_BLUE,    C_BLUE_H),
            ("despesas",  "  Analise de Despesas  ",  C_GREEN,   C_GREEN_H),
            ("etiquetas", "  Etiquetas RH  ",         C_PURPLE,  C_PURPLE_H),
        ]
        for key, label, color, hover in defs:
            wrap = tk.Frame(tbar, bg=BG_DARK)
            wrap.pack(side="left")
            btn = tk.Button(
                wrap, text=label, bg=BG_DARK, fg=TEXT_MUTED,
                relief="flat", bd=0, cursor="hand2", font=FNT_TAB, padx=8, pady=10,
                activebackground=color, activeforeground=TEXT_WHITE,
                command=lambda k=key, c=color: self._switch(k, c),
            )
            btn.pack(fill="x")
            ind = tk.Frame(wrap, bg=BG_DARK, height=3)
            ind.pack(fill="x")
            btn._accent = color
            self._tab_btns[key]       = btn
            self._tab_indicators[key] = ind

        tk.Frame(tbar, bg=BG_DARK).pack(side="left", fill="x", expand=True)
        tk.Frame(self, bg="#1E2D45", height=1).pack(fill="x")

        # Conteudo
        self._content = tk.Frame(self, bg=BG_MAIN)
        self._content.pack(fill="both", expand=True)

        self._pages["home"]      = self._build_home()
        self._pages["ruptura"]   = self._build_ruptura()
        self._pages["despesas"]  = self._build_despesas()
        self._pages["etiquetas"] = self._build_etiquetas()

        self._switch("home", C_ORANGE)

    def _switch(self, key, color):
        for k, btn in self._tab_btns.items():
            c = btn._accent
            if k == key:
                btn.config(bg=BG_DARK, fg=TEXT_WHITE)
                btn.bind("<Enter>", lambda e: None)
                btn.bind("<Leave>", lambda e, b=btn: b.config(bg=BG_DARK))
            else:
                btn.config(bg=BG_DARK, fg=TEXT_MUTED)
                btn.bind("<Enter>", lambda e, b=btn, ac=c: b.config(bg=BG_HOVER, fg=TEXT_WHITE))
                btn.bind("<Leave>", lambda e, b=btn: b.config(bg=BG_DARK, fg=TEXT_MUTED))
        for k, ind in self._tab_indicators.items():
            ind.config(bg=self._tab_btns[k]._accent if k == key else BG_DARK)
        for k, page in self._pages.items():
            page.pack_forget()
        self._pages[key].pack(fill="both", expand=True)

    # =========================================================================
    # HOME — tela inicial redesenhada
    # =========================================================================
    def _build_home(self):
        page = tk.Frame(self._content, bg=BG_MAIN)

        # ── Hero ────────────────────────────────────────────────────────────
        hero = tk.Frame(page, bg=BG_DARK)
        hero.pack(fill="x")
        tk.Frame(hero, bg=C_BLUE, height=1).pack(fill="x")

        hero_inner = tk.Frame(hero, bg=BG_DARK, pady=22)
        hero_inner.pack()

        lf = tk.Frame(hero_inner, bg=BG_DARK)
        lf.pack()
        tk.Label(lf, text="STOCK", bg=BG_DARK, fg=TEXT_WHITE,
                 font=("Arial", 44, "bold")).pack(side="left")
        tk.Label(lf, text="GUARD", bg=BG_DARK, fg=C_BLUE,
                 font=("Arial", 44, "bold")).pack(side="left")

        tag_row = tk.Frame(hero_inner, bg=BG_DARK)
        tag_row.pack(pady=(8, 0))
        for txt, cor in [("Ruptura de Estoque", C_BLUE), ("  |  ", TEXT_MUTED),
                         ("Analise de Despesas", C_GREEN), ("  |  ", TEXT_MUTED),
                         ("Etiquetas RH", C_PURPLE)]:
            tk.Label(tag_row, text=txt, bg=BG_DARK, fg=cor, font=("Arial", 9)).pack(side="left")

        tk.Frame(hero, bg="#1E2D45", height=1).pack(fill="x")

        # ── Cards ────────────────────────────────────────────────────────────
        mid = tk.Frame(page, bg=BG_MAIN)
        mid.pack(fill="both", expand=True, pady=30)

        cards_row = tk.Frame(mid, bg=BG_MAIN)
        cards_row.pack(expand=True)

        cards_data = [
            ("EST", "Ruptura de Estoque",
             "Classifica produtos em VERMELHO,\nAMARELO e VERDE.\nIA filtra uso interno automaticamente.",
             C_BLUE, C_BLUE_H, "ruptura", "11.114 produtos"),
            ("R$", "Analise de Despesas",
             "Dashboard com graficos, deteccao\nde anomalias e traducao de\nlancamentos via IA (Groq).",
             C_GREEN, C_GREEN_H, "despesas", "46.959 lancamentos"),
            ("RH", "Etiquetas RH",
             "Busca colaboradores e gera\netiquetas PDF 4,5x1,1cm\nprontas para impressao.",
             C_PURPLE, C_PURPLE_H, "etiquetas", "282 colaboradores"),
        ]
        for icon, title, desc, color, hover, key, meta in cards_data:
            self._card(cards_row, icon, title, desc, color, hover, meta,
                       lambda k=key, c=color: self._switch(k, c))

        # ── Rodape do desenvolvedor ──────────────────────────────────────────
        footer = tk.Frame(page, bg=BG_DARK)
        footer.pack(fill="x", side="bottom")
        tk.Frame(footer, bg=C_BLUE, height=1).pack(fill="x")

        fi = tk.Frame(footer, bg=BG_DARK, pady=12)
        fi.pack()

        tk.Label(fi, text="Desenvolvido por Davi Delmondes  |  TI Loja 060 - Guaianases",
                 bg=BG_DARK, fg=TEXT_DIM, font=("Arial", 9, "bold")).pack()

        li_btn = tk.Button(
            fi,
            text="LinkedIn: linkedin.com/in/davidelmondes",
            bg=BG_DARK, fg=C_BLUE, relief="flat", bd=0,
            font=("Arial", 9, "underline"), cursor="hand2",
            activebackground=BG_DARK, activeforeground=C_BLUE_H,
            command=lambda: webbrowser.open(DEV_LINKEDIN),
        )
        li_btn.pack(pady=(3, 0))

        tk.Label(fi, text="StockGuard v1.0  -  2026",
                 bg=BG_DARK, fg=TEXT_MUTED, font=("Arial", 8)).pack(pady=(6, 0))

        return page

    def _card(self, parent, icon, title, desc, color, hover_color, meta, cmd):
        shadow = tk.Frame(parent, bg="#050D1A", padx=2, pady=2)
        shadow.pack(side="left", padx=18, pady=4)

        outer = tk.Frame(shadow, bg=BG_CARD, width=248)
        outer.pack()
        outer.pack_propagate(False)

        # Topo colorido
        tk.Frame(outer, bg=color, height=4).pack(fill="x")

        content = tk.Frame(outer, bg=BG_CARD, padx=26, pady=20)
        content.pack(fill="both")

        # Icone com fundo colorido
        ico_bg = tk.Frame(content, bg=color, width=60, height=60)
        ico_bg.pack()
        ico_bg.pack_propagate(False)
        tk.Label(ico_bg, text=icon, bg=color, fg="white",
                 font=("Arial", 26, "bold")).place(relx=0.5, rely=0.5, anchor="center")

        # Titulo
        tk.Label(content, text=title, bg=BG_CARD, fg=TEXT_WHITE,
                 font=("Arial", 13, "bold")).pack(pady=(14, 0))

        # Meta badge
        badge_fr = tk.Frame(content, bg=BG_DARK, padx=10, pady=3)
        badge_fr.pack(pady=(6, 0))
        tk.Label(badge_fr, text=meta, bg=BG_DARK, fg=color,
                 font=("Arial", 8, "bold")).pack()

        # Separador
        tk.Frame(content, bg="#1E2D45", height=1).pack(fill="x", pady=12)

        # Descricao
        tk.Label(content, text=desc, bg=BG_CARD, fg=TEXT_DIM,
                 font=("Arial", 9), justify="center", wraplength=210).pack()

        # Botao
        HoverButton(content, color, hover_color, text="Abrir modulo  \u25ba",
                    command=cmd, padx=0, pady=10,
                    font=("Arial", 10, "bold")).pack(fill="x", pady=(16, 0))

    # =========================================================================
    # RUPTURA
    # =========================================================================
    def _build_ruptura(self):
        page = tk.Frame(self._content, bg=BG_MAIN)

        bar = tk.Frame(page, bg=BG_DARK)
        bar.pack(fill="x")
        tk.Frame(bar, bg=C_BLUE, width=5).pack(side="left", fill="y")
        bar_inner = tk.Frame(bar, bg=BG_DARK, padx=16, pady=12)
        bar_inner.pack(side="left")
        tk.Label(bar_inner, text="Ruptura de Estoque", bg=BG_DARK, fg=TEXT_WHITE,
                 font=("Arial", 14, "bold")).pack(anchor="w")
        tk.Label(bar_inner, text="Classifica produtos em risco com base em estoque, ranking e dias sem venda",
                 bg=BG_DARK, fg=TEXT_MUTED, font=("Arial", 8)).pack(anchor="w")
        tk.Frame(bar, bg=BG_DARK).pack(side="left", fill="x", expand=True)
        tk.Frame(page, bg=C_BLUE, height=1).pack(fill="x")

        cfg = tk.Frame(page, bg=BG_CARD, pady=10)
        cfg.pack(fill="x", padx=12, pady=(10, 4))

        tk.Label(cfg, text="  Planilha de estoque:", bg=BG_CARD, fg=TEXT_DIM,
                 font=FNT_SMALL).grid(row=0, column=0, sticky="w", padx=(8, 0))
        self._arq_ruptura = tk.StringVar()
        self._entry(cfg, self._arq_ruptura, 52, C_BLUE).grid(row=0, column=1, padx=8, ipady=4)
        HoverButton(cfg, C_BLUE, C_BLUE_H, text="Selecionar",
                    command=lambda: self._selecionar(self._arq_ruptura),
                    padx=14, pady=6).grid(row=0, column=2)
        self._btn_ruptura = HoverButton(cfg, C_BLUE, C_BLUE_H,
                                        text=">> Gerar Relatorio",
                                        command=self._rodar_ruptura, padx=14, pady=6)
        self._btn_ruptura.grid(row=0, column=3, padx=(10, 12))

        self._status_r = tk.StringVar(value="Selecione a planilha e clique em Gerar Relatorio.")
        tk.Label(cfg, textvariable=self._status_r, bg=BG_CARD, fg=TEXT_DIM,
                 font=FNT_SMALL).grid(row=1, column=0, columnspan=4,
                                       sticky="w", padx=8, pady=(4, 4))

        outer, _, self._area_ruptura = _scrollframe(page)
        outer.pack(fill="both", expand=True, padx=12, pady=6)
        return page

    def _rodar_ruptura(self):
        caminho = self._arq_ruptura.get()
        if not caminho:
            messagebox.showwarning("Aviso", "Selecione a planilha de estoque.")
            return
        self._status_r.set("Processando... (IA filtrando uso interno, aguarde)")
        self._btn_ruptura.disable()

        def _run():
            try:
                dados = funcao1_ruptura.processar(caminho)
                nome  = f"ruptura_{datetime.now().strftime('%Y-%m-%d_%H%M')}.html"
                saida = os.path.join("relatorios", nome)
                html  = funcao1_ruptura.gerar_html_dashboard(dados, saida)
                self.after(0, lambda d=dados, h=html: self._mostrar_ruptura(d, h))
            except Exception as e:
                msg = str(e)
                self.after(0, lambda m=msg: (
                    self._status_r.set(f"Erro: {m}"),
                    self._btn_ruptura.enable(),
                ))
        threading.Thread(target=_run, daemon=True).start()

    def _mostrar_ruptura(self, dados, caminho_html):
        self._btn_ruptura.enable()
        excl = dados.get("excluidos", 0)
        self._status_r.set(
            f"Total: {dados['total']:,}   |   "
            f"VERMELHO: {dados['vermelho']}   |   "
            f"AMARELO: {dados['amarelo']}   |   "
            f"VERDE: {dados['verde']}   |   "
            f"Excluidos (uso interno): {excl}"
        )
        self._abrir_html_ruptura(caminho_html)

        try:
            fig = Figure(figsize=(11, 5))
            fig.patch.set_facecolor(BG_CARD)

            ax1 = fig.add_subplot(1, 3, 1)
            ax1.set_facecolor(BG_DARK)
            vals = [dados["vermelho"], dados["amarelo"], dados["verde"]]
            ax1.pie(vals, labels=["VERMELHO", "AMARELO", "VERDE"],
                    colors=[VERMELHO, AMARELO, VERDE], autopct="%1.0f%%", startangle=90,
                    textprops={"fontsize": 8, "color": TEXT_WHITE})
            ax1.set_title("Distribuicao de Risco", fontweight="bold", color=TEXT_WHITE, pad=8)

            ax2 = fig.add_subplot(1, 3, 2)
            ax2.set_facecolor(BG_DARK)
            tv = dados["top_vermelho"]
            if not tv.empty:
                col_nome = next((c for c in ["Nome", "Codigo", "Código"] if c in tv.columns), None)
                nomes = tv[col_nome].astype(str).str[:20] if col_nome else tv.index.astype(str)
                ax2.barh(nomes.values[::-1], tv["Estoque"].values[::-1], color=VERMELHO, alpha=0.85)
                ax2.set_xlabel("Estoque", color=TEXT_DIM)
                ax2.set_title("Top 20 - Ruptura Iminente", fontweight="bold", color=TEXT_WHITE, pad=8)
                ax2.tick_params(labelsize=7, colors=TEXT_DIM)

            ax3 = fig.add_subplot(1, 3, 3)
            ax3.set_facecolor(BG_DARK)
            sr = dados["setor_ruptura"]
            if not sr.empty:
                ax3.barh(sr.index.astype(str)[::-1], sr.values[::-1], color=VERMELHO, alpha=0.85)
                ax3.set_xlabel("Produtos", color=TEXT_DIM)
                ax3.set_title("Ruptura por Setor", fontweight="bold", color=TEXT_WHITE, pad=8)
                ax3.tick_params(labelsize=7, colors=TEXT_DIM)

            fig.tight_layout(pad=2.2)
            _embed_fig(fig, self._area_ruptura)
        except Exception as e:
            self._status_r.set(self._status_r.get() + f"  |  Grafico: {e}")

    def _abrir_html_ruptura(self, caminho_html):
        self._open_dashboard(caminho_html, "StockGuard \u2014 Ruptura de Estoque", C_BLUE)

    # =========================================================================
    # DESPESAS
    # =========================================================================
    def _build_despesas(self):
        page = tk.Frame(self._content, bg=BG_MAIN)

        bar = tk.Frame(page, bg=BG_DARK)
        bar.pack(fill="x")
        tk.Frame(bar, bg=C_GREEN, width=5).pack(side="left", fill="y")
        bar_inner = tk.Frame(bar, bg=BG_DARK, padx=16, pady=12)
        bar_inner.pack(side="left")
        tk.Label(bar_inner, text="Analise de Despesas", bg=BG_DARK, fg=TEXT_WHITE,
                 font=("Arial", 14, "bold")).pack(anchor="w")
        tk.Label(bar_inner, text="Dashboard mensal com deteccao de anomalias e traducao de lancamentos via IA",
                 bg=BG_DARK, fg=TEXT_MUTED, font=("Arial", 8)).pack(anchor="w")
        tk.Frame(bar, bg=BG_DARK).pack(side="left", fill="x", expand=True)
        tk.Frame(page, bg=C_GREEN, height=1).pack(fill="x")

        cfg = tk.Frame(page, bg=BG_CARD, pady=10)
        cfg.pack(fill="x", padx=12, pady=(10, 4))

        tk.Label(cfg, text="  Planilha de despesas:", bg=BG_CARD, fg=TEXT_DIM,
                 font=FNT_SMALL).grid(row=0, column=0, sticky="w", padx=(8, 0))
        self._arq_despesas = tk.StringVar()
        self._entry(cfg, self._arq_despesas, 50, C_GREEN).grid(row=0, column=1, padx=8, ipady=4)
        HoverButton(cfg, C_GREEN, C_GREEN_H, text="Selecionar",
                    command=lambda: self._selecionar(self._arq_despesas),
                    padx=14, pady=6).grid(row=0, column=2)
        self._btn_despesas = HoverButton(cfg, C_GREEN, C_GREEN_H,
                                         text=">> Gerar Dashboard",
                                         command=self._rodar_despesas, padx=14, pady=6)
        self._btn_despesas.grid(row=0, column=3, padx=(10, 12))

        self._status_d = tk.StringVar(value="Selecione a planilha e clique em Gerar Dashboard.")
        tk.Label(cfg, textvariable=self._status_d, bg=BG_CARD, fg=TEXT_DIM,
                 font=FNT_SMALL).grid(row=1, column=0, columnspan=4,
                                       sticky="w", padx=8, pady=(4, 4))

        outer, _, self._area_despesas = _scrollframe(page)
        outer.pack(fill="both", expand=True, padx=12, pady=6)
        return page

    def _rodar_despesas(self):
        caminho = self._arq_despesas.get()
        if not caminho:
            messagebox.showwarning("Aviso", "Selecione a planilha de despesas.")
            return
        self._status_d.set("Processando... aguarde.")
        self._btn_despesas.disable()

        def _run():
            try:
                dados = funcao2_despesas.processar(caminho)
                nome  = f"despesas_{datetime.now().strftime('%Y-%m-%d_%H%M')}.html"
                saida = os.path.join("relatorios", nome)
                html  = funcao2_despesas.gerar_html_dashboard(dados, saida)
                self.after(0, lambda c=html, d=dados: self._mostrar_despesas(c, d))
            except Exception as e:
                import traceback
                tb = traceback.format_exc()
                try:
                    log_path = os.path.join(
                        os.path.dirname(sys.executable) if getattr(sys, 'frozen', False)
                        else os.path.dirname(os.path.abspath(__file__)),
                        "erro_despesas.log"
                    )
                    with open(log_path, "w", encoding="utf-8") as f:
                        f.write(tb)
                except Exception:
                    pass
                msg = str(e)
                self.after(0, lambda m=msg: (
                    self._status_d.set(f"Erro: {m}  |  Detalhes em erro_despesas.log"),
                    self._btn_despesas.enable(),
                ))
        threading.Thread(target=_run, daemon=True).start()

    def _mostrar_despesas(self, caminho_html, dados):
        self._btn_despesas.enable()
        self._status_d.set(
            f"Dashboard gerado  |  "
            f"{dados['total_lancamentos']:,} lancamentos  |  "
            f"{len(dados['meses'])} meses  |  "
            f"{len(dados['anomalias'])} anomalias detectadas"
        )
        self._charts_despesas(dados)
        self._abrir_dashboard_inapp(caminho_html)

    def _charts_despesas(self, dados):
        rm = dados["resumo_mensal"]
        tc = dados["top_categorias"]

        fig = Figure(figsize=(11, 6))
        fig.patch.set_facecolor(BG_CARD)

        ax1 = fig.add_subplot(1, 2, 1)
        ax1.set_facecolor(BG_DARK)
        media = rm["Total"].mean()
        cores = [VERMELHO if v > media * 1.3 else C_GREEN for v in rm["Total"]]
        ax1.bar(rm["Mes"], rm["Total"] / 1e6, color=cores, alpha=0.85)
        ax1.set_title("Total por Mes (R$ M)", fontweight="bold", color=TEXT_WHITE, pad=8)
        ax1.set_ylabel("R$ Milhoes", color=TEXT_DIM)
        ax1.tick_params(axis="x", rotation=30, labelsize=8, colors=TEXT_DIM)
        ax1.tick_params(axis="y", colors=TEXT_DIM)

        ax2 = fig.add_subplot(1, 2, 2)
        ax2.set_facecolor(BG_DARK)
        ax2.barh(tc["Categoria"].str[:35].values[::-1],
                 tc["Total"].values[::-1] / 1e6, color=C_GREEN, alpha=0.85)
        ax2.set_title("Top 10 Categorias (R$ M)", fontweight="bold", color=TEXT_WHITE, pad=8)
        ax2.set_xlabel("R$ Milhoes", color=TEXT_DIM)
        ax2.tick_params(axis="y", labelsize=7, colors=TEXT_DIM)
        ax2.tick_params(axis="x", colors=TEXT_DIM)

        fig.tight_layout(pad=2.2)
        _embed_fig(fig, self._area_despesas)

    def _abrir_dashboard_inapp(self, caminho_html):
        self._open_dashboard(caminho_html, "StockGuard \u2014 Analise de Despesas", C_GREEN)

    # =========================================================================
    # ETIQUETAS
    # =========================================================================
    def _build_etiquetas(self):
        page = tk.Frame(self._content, bg=BG_MAIN)

        bar = tk.Frame(page, bg=BG_DARK)
        bar.pack(fill="x")
        tk.Frame(bar, bg=C_PURPLE, width=5).pack(side="left", fill="y")
        bar_inner = tk.Frame(bar, bg=BG_DARK, padx=16, pady=12)
        bar_inner.pack(side="left")
        tk.Label(bar_inner, text="Etiquetas RH", bg=BG_DARK, fg=TEXT_WHITE,
                 font=("Arial", 14, "bold")).pack(anchor="w")
        tk.Label(bar_inner, text="Busque colaboradores e gere etiquetas PDF 4,5x1,1cm para impressao",
                 bg=BG_DARK, fg=TEXT_MUTED, font=("Arial", 8)).pack(anchor="w")
        tk.Frame(bar, bg=BG_DARK).pack(side="left", fill="x", expand=True)
        tk.Frame(page, bg=C_PURPLE, height=1).pack(fill="x")

        cfg = tk.Frame(page, bg=BG_CARD, pady=10)
        cfg.pack(fill="x", padx=12, pady=(10, 4))

        tk.Label(cfg, text="  Planilha:", bg=BG_CARD, fg=TEXT_DIM,
                 font=FNT_SMALL).grid(row=0, column=0, sticky="w", padx=(8, 0))
        self._arq_colab = tk.StringVar()
        self._entry(cfg, self._arq_colab, 44, C_PURPLE).grid(row=0, column=1, padx=8, ipady=4)
        HoverButton(cfg, C_PURPLE, C_PURPLE_H, text="Selecionar",
                    command=lambda: self._selecionar(self._arq_colab, xls=True),
                    padx=12, pady=6).grid(row=0, column=2)

        tk.Label(cfg, text="  Buscar:", bg=BG_CARD, fg=TEXT_DIM,
                 font=FNT_SMALL).grid(row=0, column=3, sticky="w", padx=(16, 0))
        self._busca = tk.StringVar()
        self._entry(cfg, self._busca, 26, C_PURPLE).grid(row=0, column=4, padx=8, ipady=4)
        HoverButton(cfg, C_PURPLE, C_PURPLE_H, text="Buscar",
                    command=self._buscar, padx=12, pady=6).grid(row=0, column=5, padx=(0, 12))

        # Corpo: 3 colunas
        body = tk.Frame(page, bg=BG_MAIN)
        body.pack(fill="both", expand=True, padx=12, pady=8)

        # ── Coluna 1: Resultados ─────────────────────────────────────────────
        col1 = tk.Frame(body, bg=BG_CARD)
        col1.pack(side="left", fill="both", expand=True)

        tk.Label(col1, text="Resultados  (Ctrl+clique = multiplos)",
                 bg=BG_CARD, fg=TEXT_DIM, font=FNT_SMALL).pack(anchor="w", padx=8, pady=(6, 2))

        lb1_wrap = tk.Frame(col1, bg=BG_CARD)
        lb1_wrap.pack(fill="both", expand=True, padx=4)
        self._lista = tk.Listbox(
            lb1_wrap, font=FNT_MONO, bg=BG_INPUT, fg=TEXT_WHITE,
            selectbackground=C_PURPLE, selectforeground=TEXT_WHITE,
            relief="flat", bd=0, highlightthickness=0, activestyle="none",
            selectmode=tk.EXTENDED,
        )
        sb1 = ttk.Scrollbar(lb1_wrap, command=self._lista.yview)
        self._lista.config(yscrollcommand=sb1.set)
        self._lista.pack(side="left", fill="both", expand=True)
        sb1.pack(side="right", fill="y")
        self._lista.bind("<<ListboxSelect>>", self._preview_resultado)

        HoverButton(col1, C_PURPLE, C_PURPLE_H, text=">> Adicionar Selecionados",
                    command=self._adicionar_selecionados, padx=14, pady=7).pack(
                        fill="x", padx=4, pady=6)

        # ── Coluna 2: Selecionados ────────────────────────────────────────────
        col2 = tk.Frame(body, bg=BG_CARD, width=270)
        col2.pack(side="left", fill="both", padx=(8, 0), expand=False)
        col2.pack_propagate(False)

        self._label_count = tk.Label(col2, text="Selecionados: 0",
                                      bg=BG_CARD, fg=TEXT_DIM, font=FNT_SMALL)
        self._label_count.pack(anchor="w", padx=8, pady=(6, 2))

        lb2_wrap = tk.Frame(col2, bg=BG_CARD)
        lb2_wrap.pack(fill="both", expand=True, padx=4)
        self._lista_sel = tk.Listbox(
            lb2_wrap, font=FNT_MONO, bg=BG_INPUT, fg=TEXT_WHITE,
            selectbackground=C_PURPLE, selectforeground=TEXT_WHITE,
            relief="flat", bd=0, highlightthickness=0, activestyle="none",
            selectmode=tk.EXTENDED,
        )
        sb2 = ttk.Scrollbar(lb2_wrap, command=self._lista_sel.yview)
        self._lista_sel.config(yscrollcommand=sb2.set)
        self._lista_sel.pack(side="left", fill="both", expand=True)
        sb2.pack(side="right", fill="y")
        self._lista_sel.bind("<<ListboxSelect>>", self._preview_selecionado)

        HoverButton(col2, BG_DARK, C_RED_H, text="Remover da lista",
                    command=self._remover_selecionado, padx=14, pady=7).pack(
                        fill="x", padx=4, pady=6)

        # ── Coluna 3: Preview + botoes ────────────────────────────────────────
        col3 = tk.Frame(body, bg=BG_CARD, width=256)
        col3.pack(side="right", fill="y", padx=(8, 0))
        col3.pack_propagate(False)

        tk.Label(col3, text="Preview da Etiqueta (4,5 x 1,1 cm)",
                 bg=BG_CARD, fg=TEXT_DIM, font=FNT_SMALL).pack(pady=(8, 4))

        self._preview_frame = tk.Frame(col3, bg=BG_CARD, height=80)
        self._preview_frame.pack(fill="x", padx=8)
        self._preview_frame.pack_propagate(False)

        tk.Frame(col3, bg=BG_DARK, height=1).pack(fill="x", padx=8, pady=8)

        HoverButton(col3, C_PURPLE, C_PURPLE_H, text="Imprimir tudo (A4)",
                    command=self._imprimir_folha, padx=14, pady=9).pack(
                        fill="x", padx=8, pady=(0, 6))

        HoverButton(col3, C_BLUE, C_BLUE_H, text="Baixar PDF individual",
                    command=self._baixar_individual, padx=14, pady=9).pack(
                        fill="x", padx=8, pady=(0, 6))

        HoverButton(col3, C_GREEN, C_GREEN_H, text="Imprimir lista (PDF)",
                    command=self._imprimir_lista_colaboradores, padx=14, pady=9).pack(
                        fill="x", padx=8, pady=(0, 6))

        tk.Frame(col3, bg=BG_DARK, height=1).pack(fill="x", padx=8, pady=8)

        self._status_e = tk.StringVar(value="")
        tk.Label(col3, textvariable=self._status_e, bg=BG_CARD, fg=TEXT_DIM,
                 font=FNT_SMALL, wraplength=230, justify="center").pack(padx=8, pady=(0, 8))

        return page

    # ── logica de busca ──────────────────────────────────────────────────────
    def _buscar(self):
        caminho = self._arq_colab.get()
        termo   = self._busca.get()
        if not caminho or not termo:
            messagebox.showwarning("Aviso", "Selecione a planilha e digite um nome.")
            return
        try:
            todos       = funcao3_etiquetas.carregar_colaboradores(caminho)
            encontrados = funcao3_etiquetas.buscar_colaborador(todos, termo)
            self._colaboradores = encontrados
            self._lista.delete(0, "end")
            for c in encontrados:
                self._lista.insert("end", f"  {c['matricula']}   {c['nome']}")
            n = len(encontrados)
            self._status_e.set(f"{n} encontrado(s)." if n else "Nenhum encontrado.")
        except Exception as e:
            self._status_e.set(f"Erro: {e}")

    # ── preview ──────────────────────────────────────────────────────────────
    def _preview_resultado(self, _=None):
        sel = self._lista.curselection()
        if sel:
            self._desenhar_preview(self._colaboradores[sel[0]])

    def _preview_selecionado(self, _=None):
        sel = self._lista_sel.curselection()
        if sel:
            self._desenhar_preview(self._selecionados[sel[0]])

    def _desenhar_preview(self, colab):
        nome_e = funcao3_etiquetas.formatar_nome_etiqueta(colab["nome"])
        fig = Figure(figsize=(4.5, 1.1))
        fig.patch.set_facecolor("white")
        ax = fig.add_axes([0.01, 0.05, 0.98, 0.90])
        ax.set_facecolor("white")
        ax.set_xlim(0, 4.5)
        ax.set_ylim(0, 1.1)
        ax.add_patch(mpatches.Rectangle((0.05, 0.05), 4.4, 1.0,
                                        fill=False, edgecolor="#1A1A1A", linewidth=1.8))
        ax.text(2.25, 0.78, colab["matricula"],
                ha="center", va="center", fontsize=11, color="#1A1A1A")
        ax.plot([0.15, 4.35], [0.57, 0.57], color="#1A1A1A", linewidth=1.6)
        ax.text(2.25, 0.26, nome_e,
                ha="center", va="center", fontsize=11, fontweight="bold", color="#1A1A1A")
        ax.axis("off")
        _embed_fig(fig, self._preview_frame)

    # ── adicionar / remover ──────────────────────────────────────────────────
    def _adicionar_selecionados(self):
        sel = self._lista.curselection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecione ao menos um colaborador nos resultados.")
            return
        adicionados = 0
        for idx in sel:
            colab = self._colaboradores[idx]
            if not any(c["matricula"] == colab["matricula"] for c in self._selecionados):
                self._selecionados.append(colab)
                nome_e = funcao3_etiquetas.formatar_nome_etiqueta(colab["nome"])
                self._lista_sel.insert("end", f"  {colab['matricula']}   {nome_e}")
                adicionados += 1
        n = len(self._selecionados)
        self._label_count.config(text=f"Selecionados: {n}")
        self._status_e.set(f"{adicionados} adicionado(s). Total: {n}")

    def _remover_selecionado(self):
        sel = self._lista_sel.curselection()
        if not sel:
            messagebox.showwarning("Aviso", "Selecione quem remover da lista de selecionados.")
            return
        for idx in reversed(sel):
            self._selecionados.pop(idx)
            self._lista_sel.delete(idx)
        n = len(self._selecionados)
        self._label_count.config(text=f"Selecionados: {n}")
        self._status_e.set(f"Total selecionados: {n}")

    # ── imprimir / baixar ────────────────────────────────────────────────────
    def _imprimir_folha(self):
        if not self._selecionados:
            messagebox.showwarning("Aviso", "Adicione ao menos um colaborador na lista de selecionados.")
            return
        nome_arq = f"etiquetas_A4_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        caminho  = os.path.join("etiquetas", nome_arq)
        try:
            os.makedirs("etiquetas", exist_ok=True)
            funcao3_etiquetas.gerar_folha_a4(self._selecionados, caminho)
            abs_path = os.path.abspath(caminho)
            self._status_e.set(
                f"PDF gerado com {len(self._selecionados)} etiqueta(s).\n"
                f"Abrindo para impressao..."
            )
            try:
                os.startfile(abs_path, "print")
            except Exception:
                os.startfile(abs_path)
        except Exception as e:
            self._status_e.set(f"Erro: {e}")

    def _baixar_individual(self):
        colab = None
        sel_s = self._lista_sel.curselection()
        sel_r = self._lista.curselection()
        if sel_s:
            colab = self._selecionados[sel_s[0]]
        elif sel_r:
            colab = self._colaboradores[sel_r[0]]
        if colab is None:
            messagebox.showwarning("Aviso", "Selecione um colaborador nos resultados ou na lista de selecionados.")
            return
        nome_e   = funcao3_etiquetas.formatar_nome_etiqueta(colab["nome"])
        nome_arq = f"{colab['matricula']}_{nome_e.replace(' ', '_')}.pdf"
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        caminho   = os.path.join(downloads, nome_arq)
        try:
            funcao3_etiquetas.gerar_etiqueta_pdf(colab["matricula"], nome_e, caminho)
            self._status_e.set(f"Arquivo salvo em:\n{caminho}")
        except Exception as e:
            self._status_e.set(f"Erro: {e}")

    def _imprimir_lista_colaboradores(self):
        if not self._selecionados:
            messagebox.showwarning("Aviso", "A lista de selecionados esta vazia.")
            return
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas as rl_canvas
            from reportlab.lib.units import cm

            nome_arq  = f"lista_colaboradores_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
            downloads = os.path.join(os.path.expanduser("~"), "Downloads")
            caminho   = os.path.join(downloads, nome_arq)

            c = rl_canvas.Canvas(caminho, pagesize=A4)
            W, H = A4

            # Cabecalho
            c.setFillColorRGB(0.23, 0.51, 0.96)
            c.setFont("Helvetica-Bold", 14)
            c.drawString(2*cm, H-1.8*cm, "StockGuard - Lista de Colaboradores")
            c.setFillColorRGB(0.3, 0.3, 0.3)
            c.setFont("Helvetica", 9)
            c.drawString(2*cm, H-2.5*cm,
                         f"Gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')}"
                         f"    |    {len(self._selecionados)} colaborador(es)")
            c.setStrokeColorRGB(0.23, 0.51, 0.96)
            c.setLineWidth(1.5)
            c.line(2*cm, H-2.9*cm, W-2*cm, H-2.9*cm)

            # Cabecalho da tabela
            y = H - 3.7*cm
            c.setFont("Helvetica-Bold", 10)
            c.setFillColorRGB(0, 0, 0)
            c.drawString(2*cm,    y, "Matricula")
            c.drawString(5.5*cm,  y, "Nome Completo")
            c.drawString(14.5*cm, y, "Etiqueta")
            c.setStrokeColorRGB(0.7, 0.7, 0.7)
            c.setLineWidth(0.5)
            c.line(2*cm, y-0.25*cm, W-2*cm, y-0.25*cm)

            # Linhas
            c.setFont("Helvetica", 9)
            y -= 0.8*cm
            for i, colab in enumerate(self._selecionados):
                if y < 2*cm:
                    c.showPage()
                    y = H - 2*cm
                    c.setFont("Helvetica", 9)
                if i % 2 == 0:
                    c.setFillColorRGB(0.96, 0.97, 0.99)
                    c.rect(2*cm, y-0.15*cm, W-4*cm, 0.55*cm, fill=1, stroke=0)
                c.setFillColorRGB(0, 0, 0)
                nome_e = funcao3_etiquetas.formatar_nome_etiqueta(colab["nome"])
                c.drawString(2*cm,    y, colab["matricula"])
                c.drawString(5.5*cm,  y, colab["nome"][:52])
                c.drawString(14.5*cm, y, nome_e)
                y -= 0.65*cm

            c.save()
            self._status_e.set(f"Lista salva em Downloads:\n{nome_arq}")
            os.startfile(caminho)
        except Exception as e:
            self._status_e.set(f"Erro ao gerar lista: {e}")

    # ── imprimir HTML via OS ─────────────────────────────────────────────────
    def _imprimir_html(self, caminho_html):
        abs_path = os.path.abspath(caminho_html)
        try:
            os.startfile(abs_path, "print")
        except Exception:
            webbrowser.open(abs_path)

    # ── abrir dashboard — pywebview (Edge real) ou navegador ─────────────────
    def _open_dashboard(self, caminho_html, titulo, accent_color):
        abs_path = os.path.abspath(caminho_html)
        if _HAS_PYWEBVIEW and not getattr(sys, 'frozen', False):
            import subprocess
            script = (
                "import webview;"
                f"webview.create_window('{titulo}',r'{abs_path}',width=1300,height=860);"
                "webview.start()"
            )
            try:
                subprocess.Popen([sys.executable, "-c", script])
                return
            except Exception:
                pass
        try:
            os.startfile(abs_path)
        except Exception:
            webbrowser.open(abs_path)

    # =========================================================================
    # Utilitarios
    # =========================================================================
    def _selecionar(self, var, xls=False):
        tipos = [("Planilha", "*.xls *.xlsx")] if xls else [("Excel", "*.xlsx")]
        p = filedialog.askopenfilename(filetypes=tipos)
        if p:
            var.set(p)

    @staticmethod
    def _entry(parent, var, width, accent):
        return tk.Entry(
            parent, textvariable=var, width=width,
            bg=BG_INPUT, fg=TEXT_WHITE, insertbackground=TEXT_WHITE,
            relief="flat", font=FNT_BODY,
            highlightbackground=accent, highlightthickness=1, bd=1,
        )


# ============================================================================
def _salvar_crash(err: str):
    try:
        log = os.path.join(os.path.dirname(sys.executable) if getattr(sys, 'frozen', False)
                           else os.path.dirname(os.path.abspath(__file__)), "stockguard_crash.log")
        with open(log, "w", encoding="utf-8") as f:
            f.write(err)
    except Exception:
        pass


if __name__ == "__main__":
    try:
        app = StockGuardApp()
        app.mainloop()
    except Exception:
        err = traceback.format_exc()
        _salvar_crash(err)
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("StockGuard - Erro", err[:1200])
            root.destroy()
        except Exception:
            pass
