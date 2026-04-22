import pandas as pd
import os
import json
from datetime import datetime
from config import GROQ_API_KEY, GROQ_MODEL
CACHE_PATH   = os.path.join("dados", "cache_traducoes.json")
LOTE         = 30

MESES_PT = {1:"Janeiro",2:"Fevereiro",3:"Marco",4:"Abril",5:"Maio",6:"Junho",
            7:"Julho",8:"Agosto",9:"Setembro",10:"Outubro",11:"Novembro",12:"Dezembro"}

_MES_NUM = {v.upper(): k for k, v in MESES_PT.items()}
_MES_NUM.update({"JAN":1,"FEV":2,"MAR":3,"ABR":4,"MAI":5,"JUN":6,
                 "JUL":7,"AGO":8,"SET":9,"OUT":10,"NOV":11,"DEZ":12})

def _chave_mes(s: str) -> tuple:
    """Retorna (ano, num_mes) para ordenacao cronologica correta."""
    s = str(s).strip()
    if "/" in s:
        partes = s.split("/")
        nome = partes[0].strip().upper()
        try:
            ano = int(partes[-1].strip())
        except ValueError:
            ano = 9999
        num = _MES_NUM.get(nome, _MES_NUM.get(nome[:3], 13))
        return (ano, num)
    if "-" in s:
        try:
            p = s.split("-")
            return (int(p[0]), int(p[1]))
        except Exception:
            pass
    return (9999, 13)




FATOR_ANOMALIA = 1.5
PASTA_PADRAO = os.path.join("dados", "funcao2")


def _salvar_log_erro(contexto: str, tb: str):
    import sys
    try:
        base = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) \
               else os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(base, "erro_despesas.log")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"=== {contexto} ===\n{tb}\n")
    except Exception:
        pass


def carregar_planilha(caminho: str) -> pd.DataFrame:
    import traceback
    try:
        df = pd.read_excel(caminho, dtype=str, header=0)
        df.columns = df.columns.str.strip()
        unnamed = sum(1 for c in df.columns if "Unnamed" in str(c) or "Visão" in str(c) or "Visao" in str(c))
        if unnamed > len(df.columns) / 2:
            df = pd.read_excel(caminho, dtype=str, header=2)
            df.columns = df.columns.str.strip()
        return _norm_unicode(df)
    except Exception:
        _salvar_log_erro("carregar_planilha", traceback.format_exc())
        raise


def _norm_unicode(df):
    """Remove/substitui caracteres fora do CP1252 para evitar erros de encoding."""
    _SUB = [("→", "->"), ("←", "<-"), ("\u2192", "->"), ("\u2190", "<-"),
            ("\u2013", "-"), ("\u2014", "-"), ("\u2022", "*"), ("\u00b7", ".")]
    cols = df.columns.tolist()
    for orig, sub in _SUB:
        cols = [c.replace(orig, sub) for c in cols]
    df.columns = cols
    for col in df.select_dtypes(include="object").columns:
        for orig, sub in _SUB:
            df[col] = df[col].str.replace(orig, sub, regex=False)
    return df


def _norm(s: str) -> str:
    return (s.lower()
            .replace("ê", "e").replace("ç", "c").replace("ã", "a")
            .replace("á", "a").replace("é", "e").replace("í", "i")
            .replace("ó", "o").replace("ú", "u").replace("õ", "o"))


def _achar_coluna(colunas, *termos):
    for t in termos:
        for col in colunas:
            if t in _norm(col):
                return col
    return None


def preparar_dados(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    cols = list(df.columns)

    col_valor    = _achar_coluna(cols, "soma valor", "valor", "soma")
    col_mes      = _achar_coluna(cols, "mes competencia", "competencia", "periodo")
    col_data     = _achar_coluna(cols, "dia lancamento", "data lancamento", "data")
    col_cat      = _achar_coluna(cols, "gerencial descricao", "gerencial descr", "gerencial")
    col_texto    = _achar_coluna(cols, "texto", "historico")
    col_conta    = _achar_coluna(cols, "conta contabil descricao", "conta descricao", "conta contabil descr", "conta contabil")
    col_doc      = _achar_coluna(cols, "nro documento", "numero documento", "documento")

    erros = []
    if not col_valor:
        erros.append(f"Valor — colunas disponíveis: {cols}")
    if not col_mes and not col_data:
        erros.append(f"Mês/Data — colunas disponíveis: {cols}")
    if not col_cat:
        erros.append(f"Categoria gerencial — colunas disponíveis: {cols}")
    if erros:
        raise ValueError("Colunas não encontradas:\n" + "\n".join(erros))

    df["_valor"] = pd.to_numeric(
        df[col_valor].astype(str).str.replace(",", ".").str.replace(r"[^\d.\-]", "", regex=True),
        errors="coerce"
    ).fillna(0)

    if col_mes:
        df["_mes"] = df[col_mes].astype(str).str.strip()
    else:
        # remove dayfirst para não confundir formato YYYY-MM-DD
        datas = pd.to_datetime(df[col_data], errors="coerce", dayfirst=False)
        df["_mes"] = datas.apply(
            lambda d: f"{MESES_PT.get(d.month, d.month)}/{d.year}" if pd.notna(d) else "Desconhecido"
        )

    df["_categoria"] = df[col_cat].astype(str).str.strip()
    df["_texto"]     = df[col_texto].astype(str).str.strip() if col_texto else ""
    df["_conta"]     = df[col_conta].astype(str).str.strip() if col_conta else ""
    df["_doc"]       = df[col_doc].astype(str).str.strip() if col_doc else ""
    df["_data"]      = df[col_data].astype(str).str.strip() if col_data else ""

    return df


def detectar_anomalias(df: pd.DataFrame) -> list:
    resumo = df.groupby(["_mes", "_categoria"])["_valor"].sum().reset_index()
    media_por_cat = resumo.groupby("_categoria")["_valor"].mean()
    anomalias = []
    for _, row in resumo.iterrows():
        media = media_por_cat.get(row["_categoria"], 0)
        if media > 0 and row["_valor"] > media * FATOR_ANOMALIA:
            anomalias.append({
                "mes": row["_mes"],
                "categoria": row["_categoria"],
                "valor": row["_valor"],
                "media": media,
                "variacao_pct": (row["_valor"] - media) / media * 100,
            })
    return sorted(anomalias, key=lambda x: x["variacao_pct"], reverse=True)


def _carregar_cache() -> dict:
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _salvar_cache(cache: dict):
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=True, indent=2)


def _traduzir_lote_groq(textos: list) -> dict:
    """Manda até 30 textos de uma vez para o Groq, retorna {texto: traducao}."""
    from groq import Groq
    client = Groq(api_key=GROQ_API_KEY)

    numerados = "\n".join(f'{i+1}. "{t}"' for i, t in enumerate(textos))
    prompt = (
        "Você é um assistente financeiro de supermercado. "
        "Traduza cada descrição contábil abaixo para linguagem simples em português. "
        "Responda SOMENTE em JSON válido no formato: "
        "{\"1\": \"traducao\", \"2\": \"traducao\", ...}\n\n"
        f"Descrições:\n{numerados}"
    )

    try:
        resp = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
        )
        conteudo = resp.choices[0].message.content.strip()
        inicio = conteudo.find("{")
        fim = conteudo.rfind("}") + 1
        resultado = json.loads(conteudo[inicio:fim])
        _S = [("→","->"),("←","<-"),("\u2192","->"),("\u2190","<-"),("\u2013","-"),("\u2014","-")]
        def _limpa(s):
            for a, b in _S: s = s.replace(a, b)
            return s
        return {textos[int(k) - 1]: _limpa(str(v)) for k, v in resultado.items()
                if k.isdigit() and int(k) - 1 < len(textos)}
    except Exception:
        return {t: t for t in textos}


def traduzir_com_groq(df: pd.DataFrame) -> dict:
    """Traduz coluna _conta em lotes de 30, com cache em disco."""
    if GROQ_API_KEY == "COLOCAR_CHAVE_AQUI":
        return {}

    cache = _carregar_cache()
    todos = [t for t in df["_conta"].dropna().unique() if t and len(t) > 3]
    novos = [t for t in todos if t not in cache]

    if not novos:
        return cache

    lotes = [novos[i:i + LOTE] for i in range(0, len(novos), LOTE)]
    print(f"Groq: {len(novos)} contas novas -> {len(lotes)} lote(s).")
    for i, lote in enumerate(lotes, 1):
        print(f"  Lote {i}/{len(lotes)}...", flush=True)
        cache.update(_traduzir_lote_groq(lote))
        _salvar_cache(cache)

    return cache


def processar(caminho: str = None) -> dict:
    import traceback
    try:
        return _processar_interno(caminho)
    except Exception:
        _salvar_log_erro("processar", traceback.format_exc())
        raise


def _processar_interno(caminho: str = None) -> dict:
    if caminho is None:
        import glob
        arquivos = glob.glob(os.path.join(PASTA_PADRAO, "*.xlsx"))
        if not arquivos:
            raise FileNotFoundError(f"Nenhuma planilha .xlsx encontrada em {PASTA_PADRAO}")
        caminho = arquivos[0]
    if not os.path.exists(caminho):
        raise FileNotFoundError(f"Planilha não encontrada: {caminho}")

    df = carregar_planilha(caminho)
    df = preparar_dados(df)

    cache = traduzir_com_groq(df)
    if cache:
        df["_conta"] = df["_conta"].map(cache).fillna(df["_conta"])
    # Normaliza unicode mesmo em valores vindos do cache/Groq
    df = _norm_unicode(df)

    resumo_mensal = df.groupby("_mes")["_valor"].sum().reset_index()
    resumo_mensal.columns = ["Mes", "Total"]

    resumo_cat = df.groupby(["_mes", "_categoria"])["_valor"].sum().reset_index()
    resumo_cat.columns = ["Mes", "Categoria", "Total"]

    top_all = (resumo_cat.groupby("Categoria")["Total"].sum()
               .sort_values(ascending=False).reset_index())

    resumo_mensal["_ord"] = resumo_mensal["Mes"].map(_chave_mes)
    resumo_mensal = resumo_mensal.sort_values("_ord").drop(columns=["_ord"])

    return {
        "total_lancamentos": len(df),
        "meses": sorted(resumo_mensal["Mes"].tolist(), key=_chave_mes),
        "resumo_mensal": resumo_mensal,
        "top_categorias": top_all.head(10),
        "top_categorias_all": top_all,
        "resumo_categoria": resumo_cat,
        "anomalias": detectar_anomalias(df),
        "df_raw": df,
    }


# ---------------------------------------------------------------------------
# Gerador do dashboard HTML completo
# ---------------------------------------------------------------------------

def _fmt(v) -> str:
    if v == 0:
        return "-"
    if abs(v) >= 1e6:
        return f"R$ {v/1e6:.2f}M"
    if abs(v) >= 1e3:
        return f"R$ {v/1e3:.0f}K"
    return f"R$ {v:.0f}"


def gerar_html_dashboard(dados: dict, caminho_saida: str) -> str:
    import traceback
    try:
        return _gerar_html_interno(dados, caminho_saida)
    except Exception:
        _salvar_log_erro("gerar_html_dashboard", traceback.format_exc())
        raise


def _gerar_html_interno(dados: dict, caminho_saida: str) -> str:
    import plotly.graph_objects as go
    import plotly.io as pio

    rm       = dados["resumo_mensal"]
    tc_all   = dados["top_categorias_all"]
    rc       = dados["resumo_categoria"]
    anomalias= dados["anomalias"]
    df       = dados["df_raw"]
    meses    = dados["meses"]
    total    = dados["total_lancamentos"]

    # ── 1. Cards mensais ────────────────────────────────────────────────────
    media_mes = rm["Total"].mean()
    cards_html = ""
    for _, row in rm.iterrows():
        anomalia = row["Total"] > media_mes * 1.3
        cor = "#e74c3c" if anomalia else "#2980b9"
        icone = " ⚠" if anomalia else ""
        cards_html += f"""
        <div class="card" style="border-top:4px solid {cor}">
          <div class="card-mes">{row['Mes']}{icone}</div>
          <div class="card-val">R$ {row['Total']/1e6:.2f}M</div>
          <div class="card-sub">{'ANOMALIA — muito acima da média' if anomalia else f"Média: R$ {media_mes/1e6:.2f}M"}</div>
        </div>"""

    # ── 2. Gráfico barras — TODAS as categorias ─────────────────────────────
    fig_bar = go.Figure(go.Bar(
        x=tc_all["Total"].values[::-1],
        y=tc_all["Categoria"].str[:50].values[::-1],
        orientation="h",
        marker_color="#2980b9",
        text=[_fmt(v) for v in tc_all["Total"].values[::-1]],
        textposition="outside",
    ))
    altura_bar = max(600, len(tc_all) * 24)
    fig_bar.update_layout(
        title="Total por Categoria — período completo (todas as categorias)",
        height=altura_bar,
        margin=dict(l=320, r=120, t=50, b=40),
        xaxis_title="R$",
        plot_bgcolor="#fafafa",
    )
    html_bar = pio.to_html(fig_bar, include_plotlyjs=True, full_html=False)

    # ── 3. Gráfico linhas — top 10 evolução ─────────────────────────────────
    top10 = tc_all["Categoria"].head(10).tolist()
    fig_lin = go.Figure()
    for cat in top10:
        sub = rc[rc["Categoria"] == cat].copy()
        sub = sub.iloc[sub["Mes"].map(_chave_mes).argsort()]
        fig_lin.add_trace(go.Scatter(
            x=sub["Mes"], y=sub["Total"],
            mode="lines+markers",
            name=cat[:35],
        ))
    fig_lin.update_layout(
        title="Evolução Mensal — Top 10 Categorias",
        height=480,
        legend=dict(orientation="v", x=1.01),
        yaxis_title="R$",
        plot_bgcolor="#fafafa",
    )
    html_lin = pio.to_html(fig_lin, include_plotlyjs=False, full_html=False)

    # ── 4. Tabela pivot (todas categorias × meses) ───────────────────────────
    pivot = rc.pivot_table(index="Categoria", columns="Mes", values="Total", aggfunc="sum", fill_value=0)
    pivot = pivot.reindex(columns=sorted(pivot.columns, key=_chave_mes))
    pivot["Total"] = pivot.sum(axis=1)
    pivot = pivot.sort_values("Total", ascending=False)
    mes_cols = [c for c in pivot.columns if c != "Total"]
    if len(mes_cols) > 1:
        pivot["Var%"] = pivot[mes_cols].apply(
            lambda r: round((r.max() - r.mean()) / r.mean() * 100, 1) if r.mean() > 0 else 0.0, axis=1
        )
    else:
        pivot["Var%"] = 0.0
    medias_col = {c: pivot[c].mean() for c in mes_cols}

    cab_pivot = ("<tr><th>Categoria</th>"
                 + "".join(f"<th>{m}</th>" for m in mes_cols)
                 + "<th>Total</th><th>Var%</th></tr>")
    linhas_pivot = ""
    for cat, row in pivot.iterrows():
        cels = f'<td class="cn">{cat}</td>'
        for mc in mes_cols:
            v = row[mc]
            cls = ' class="hl"' if v > medias_col[mc] * FATOR_ANOMALIA else ""
            cels += f"<td{cls}>{_fmt(v)}</td>"
        var = row["Var%"]
        vcls = ' class="hl"' if var > 40 else ""
        cels += f"<td>{_fmt(row['Total'])}</td><td{vcls}>{var:.1f}%</td>"
        linhas_pivot += f"<tr>{cels}</tr>"

    html_pivot = (f"<table class='tb' id='tbPivot'>"
                  f"<thead>{cab_pivot}</thead><tbody>{linhas_pivot}</tbody></table>")

    # ── 5. Lançamentos para busca JS ─────────────────────────────────────────
    cols_exp = ["_data", "_doc", "_categoria", "_conta", "_texto", "_valor"]
    df_exp = df[cols_exp].copy()
    df_exp["_valor"] = df_exp["_valor"].round(2)
    df_exp.columns = ["Data", "Doc", "Categoria", "Conta", "Texto", "Valor"]
    df_exp = df_exp.fillna("").astype(str)
    # embed até 3000 linhas para manter HTML razoável
    n_embed = min(3000, len(df_exp))
    lancamentos_js = json.dumps(df_exp.head(n_embed).values.tolist(), ensure_ascii=True)
    aviso_embed = (f"<p class='aviso'>Base completa: {total:,} lançamentos. "
                   f"Exibindo os primeiros {n_embed:,} nesta busca.</p>" if n_embed < total else "")

    # ── 6. Tabela anomalias ──────────────────────────────────────────────────
    if anomalias:
        linhas_anom = "".join(
            f"<tr><td>{a['categoria']}</td><td>{a['mes']}</td>"
            f"<td>{_fmt(a['valor'])}</td><td>{_fmt(a['media'])}</td>"
            f"<td class='hl'>+{a['variacao_pct']:.0f}%</td></tr>"
            for a in anomalias
        )
        html_anom = (f"<table class='tb'><thead><tr>"
                     f"<th>Categoria</th><th>Mês</th><th>Valor</th><th>Média</th><th>Variação</th>"
                     f"</tr></thead><tbody>{linhas_anom}</tbody></table>")
    else:
        html_anom = "<p>Nenhuma anomalia detectada.</p>"

    # ── Template final ───────────────────────────────────────────────────────
    html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>StockGuard — Despesas</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Segoe UI',Arial,sans-serif;background:#f0f2f5;color:#222}}
.topo{{background:#1a252f;color:#fff;padding:14px 28px;display:flex;justify-content:space-between;align-items:center;position:sticky;top:0;z-index:99;box-shadow:0 2px 8px rgba(0,0,0,.3)}}
.topo h1{{font-size:1.3rem;letter-spacing:1px}}
.topo .sub{{font-size:.8rem;opacity:.65;margin-top:3px}}
nav a{{color:#aed6f1;text-decoration:none;margin-left:16px;font-size:.82rem}}
nav a:hover{{color:#fff}}
.sec{{background:#fff;margin:18px 28px;border-radius:8px;padding:22px 24px;box-shadow:0 2px 8px rgba(0,0,0,.07)}}
.sec h2{{font-size:1rem;color:#1a252f;border-left:4px solid #2980b9;padding-left:10px;margin-bottom:16px}}
.cards{{display:flex;gap:14px;flex-wrap:wrap}}
.card{{background:#fff;border-radius:8px;padding:16px 20px;flex:1;min-width:180px;box-shadow:0 2px 6px rgba(0,0,0,.08)}}
.card-mes{{font-size:.85rem;color:#666;margin-bottom:4px}}
.card-val{{font-size:1.7rem;font-weight:700;color:#1a252f}}
.card-sub{{font-size:.75rem;color:#888;margin-top:5px}}
.tb{{width:100%;border-collapse:collapse;font-size:.8rem}}
.tb th{{background:#1a252f;color:#fff;padding:8px 11px;text-align:left;white-space:nowrap}}
.tb td{{padding:6px 11px;border-bottom:1px solid #eee}}
.tb tr:hover td{{background:#f8f9fa}}
.tb .hl{{background:#fdecea!important;color:#c0392b;font-weight:700}}
.tb .cn{{max-width:280px;font-size:.78rem}}
.tw{{overflow-x:auto}}
.busca{{display:flex;gap:10px;margin-bottom:12px;flex-wrap:wrap}}
.busca input{{flex:1;min-width:260px;padding:9px 13px;border:1px solid #ddd;border-radius:6px;font-size:.88rem}}
.busca button{{padding:9px 18px;background:#2980b9;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:.88rem}}
.busca button:hover{{background:#2471a3}}
.busca .btn-limpar{{background:#95a5a6}}
.ic{{font-size:.78rem;color:#888;margin-bottom:8px}}
.pag{{display:flex;gap:6px;margin-top:10px;flex-wrap:wrap;justify-content:center}}
.pag button{{padding:5px 12px;border:1px solid #ddd;background:#fff;border-radius:4px;cursor:pointer;font-size:.8rem}}
.pag button.at{{background:#2980b9;color:#fff;border-color:#2980b9}}
.aviso{{font-size:.78rem;color:#e67e22;margin-bottom:8px}}
@media print{{
  .topo,.busca,.pag{{display:none!important}}
  body{{background:#fff!important;color:#000!important}}
  .sec{{background:#fff!important;border:1px solid #ccc;box-shadow:none;page-break-inside:avoid}}
  .sec h2{{color:#000}}
  .tb td,.tb th{{color:#000!important;background:#fff!important;border-color:#ccc!important}}
  .tb .hl{{background:#ffeeee!important;color:#c0392b!important}}
}}
</style>
</head>
<body>

<div class="topo">
  <div>
    <h1>StockGuard — Análise de Despesas</h1>
    <div class="sub">Gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')} &nbsp;|&nbsp; {total:,} lançamentos &nbsp;|&nbsp; {len(meses)} meses</div>
  </div>
  <nav>
    <a href="#resumo">Resumo</a>
    <a href="#categorias">Categorias</a>
    <a href="#evolucao">Evolucao</a>
    <a href="#tabela">Tabela</a>
    <a href="#busca">Busca</a>
    <a href="#anomalias">Anomalias</a>
    <a href="#" onclick="window.print();return false;" style="color:#f1c40f;font-weight:700">Imprimir</a>
  </nav>
</div>

<div class="sec" id="resumo">
  <h2>Resumo por Mês</h2>
  <div class="cards">{cards_html}</div>
</div>

<div class="sec" id="categorias">
  <h2>Total por Categoria — todas as categorias, maior para menor</h2>
  {html_bar}
</div>

<div class="sec" id="evolucao">
  <h2>Evolução Mensal — Top 10 Categorias</h2>
  {html_lin}
</div>

<div class="sec" id="tabela">
  <h2>Tabela Completa por Categoria &times; Mês</h2>
  <p style="font-size:.78rem;color:#888;margin-bottom:10px">Células em vermelho = valor 50%+ acima da média da categoria naquele mês.</p>
  <div class="tw">{html_pivot}</div>
</div>

<div class="sec" id="busca">
  <h2>Busca de Lançamentos</h2>
  {aviso_embed}
  <div class="busca">
    <input id="q" type="text" placeholder="Buscar por categoria, conta, texto, número do documento..."
           onkeydown="if(event.key==='Enter')buscar()">
    <button onclick="buscar()">Buscar</button>
    <button class="btn-limpar" onclick="limpar()">Limpar</button>
  </div>
  <div class="ic" id="ic"></div>
  <div class="tw">
    <table class="tb">
      <thead><tr><th>Data</th><th>Documento</th><th>Categoria</th><th>Conta</th><th>Texto</th><th>Valor</th></tr></thead>
      <tbody id="tbody"></tbody>
    </table>
  </div>
  <div class="pag" id="pag"></div>
</div>

<div class="sec" id="anomalias">
  <h2>Anomalias — categorias com pico 50%+ acima da média</h2>
  {html_anom}
</div>

<script>
const D={lancamentos_js};
const PP=100;
let fil=[],pg=0;

function fv(v){{
  const n=parseFloat(v);
  if(isNaN(n))return v||'-';
  return 'R$ '+n.toLocaleString('pt-BR',{{minimumFractionDigits:2,maximumFractionDigits:2}});
}}

function render(){{
  const s=pg*PP,sl=fil.slice(s,s+PP);
  document.getElementById('tbody').innerHTML=sl.map(r=>
    `<tr><td>${{r[0]}}</td><td>${{r[1]}}</td><td>${{r[2]}}</td><td>${{r[3]}}</td><td>${{r[4]}}</td><td style="text-align:right">${{fv(r[5])}}</td></tr>`
  ).join('');
  document.getElementById('ic').textContent=
    fil.length?`Exibindo ${{s+1}}–${{Math.min(s+PP,fil.length)}} de ${{fil.length}} resultados`:'Nenhum resultado.';
  const tot=Math.ceil(fil.length/PP);
  document.getElementById('pag').innerHTML=tot>1?
    Array.from({{length:tot}},(_,i)=>`<button class="${{i===pg?'at':''}}" onclick="irp(${{i}})">${{i+1}}</button>`).join(''):'';
}}

function irp(p){{pg=p;render();document.getElementById('busca').scrollIntoView({{behavior:'smooth'}});}}

function buscar(){{
  const t=document.getElementById('q').value.toLowerCase().trim();
  fil=t?D.filter(r=>r.some(c=>String(c).toLowerCase().includes(t))):[...D];
  pg=0;render();
}}

function limpar(){{document.getElementById('q').value='';fil=[...D];pg=0;render();}}

fil=[...D];render();
</script>
</body>
</html>"""

    os.makedirs(os.path.dirname(caminho_saida) if os.path.dirname(caminho_saida) else "relatorios", exist_ok=True)
    with open(caminho_saida, "w", encoding="utf-8") as f:
        f.write(html)
    return caminho_saida
