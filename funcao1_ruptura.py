import pandas as pd
import os
import json
from datetime import datetime

from config import GROQ_API_KEY, GROQ_MODEL

CACHE_CLASS_PATH = os.path.join("dados", "cache_classificacao.json")

VERMELHO_ESTOQUE_MAX   = 5
VERMELHO_RANKING_MAX   = 100
AMARELO_DIAS_SEM_VENDA = 30
AMARELO_ESTOQUE_MAX    = 20

PASTA_PADRAO = os.path.join("dados", "funcao1")

# ── carregamento ──────────────────────────────────────────────────────────────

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


def carregar_planilha(caminho: str) -> pd.DataFrame:
    df = pd.read_excel(caminho, dtype=str)
    df.columns = df.columns.str.strip()
    return _norm_unicode(df)


def preparar_dados(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["Estoque"]           = pd.to_numeric(df.get("Estoque", 0), errors="coerce").fillna(0)
    df["Dias sem venda"]    = pd.to_numeric(df.get("Dias sem venda", 0), errors="coerce").fillna(0)
    df["Ranking de Vendas"] = pd.to_numeric(df.get("Ranking de Vendas", 9999), errors="coerce").fillna(9999)

    peso = df.get("Peso Variavel", df.get("Peso Variável", pd.Series(["Nao"] * len(df))))
    df["eh_peso_variavel"] = peso.astype(str).str.strip().str.upper() == "SIM"

    ativo = df.get("Ativo", pd.Series(["S"] * len(df)))
    return df[ativo.astype(str).str.strip().str.upper() != "N"].copy()


def classificar_risco(row: pd.Series) -> str:
    e, r, d = row["Estoque"], row["Ranking de Vendas"], row["Dias sem venda"]
    if e <= VERMELHO_ESTOQUE_MAX and r <= VERMELHO_RANKING_MAX:
        return "VERMELHO"
    if e <= AMARELO_ESTOQUE_MAX or d >= AMARELO_DIAS_SEM_VENDA:
        return "AMARELO"
    return "VERDE"

# ── Groq: classes de produto ─────────────────────────────────────────────────

def _carregar_cache_class() -> dict:
    if os.path.exists(CACHE_CLASS_PATH):
        with open(CACHE_CLASS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _salvar_cache_class(cache: dict):
    os.makedirs(os.path.dirname(CACHE_CLASS_PATH), exist_ok=True)
    with open(CACHE_CLASS_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=True, indent=2)


def classificar_classes_groq(classes: list) -> dict:
    cache = _carregar_cache_class()
    novas = [c for c in classes if str(c) not in cache]
    if not novas:
        return cache
    if GROQ_API_KEY in ("COLOCAR_CHAVE_AQUI", "", None):
        return {c: "VENDAVEL" for c in classes}

    from groq import Groq
    client   = Groq(api_key=GROQ_API_KEY)
    lista_str = "\n".join(f'- "{c}"' for c in novas)
    prompt = (
        "Voce e um especialista em supermercados. "
        "Classifique cada classe de produto em VENDAVEL ou USO_INTERNO.\n"
        "VENDAVEL = vai para gondola para o cliente comprar.\n"
        "USO_INTERNO = material da loja (paletes, chapatex, uniformes, limpeza, escritorio, sacolas).\n"
        "Responda SOMENTE em JSON: {\"classe\": \"VENDAVEL\", ...}\n\n"
        f"Classes:\n{lista_str}"
    )
    try:
        resp     = client.chat.completions.create(
            model=GROQ_MODEL, messages=[{"role": "user", "content": prompt}])
        txt      = resp.choices[0].message.content.strip()
        resultado = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
        cache.update({str(k): v for k, v in resultado.items()})
        _salvar_cache_class(cache)
    except Exception as e:
        print(f"Groq falhou ({e}). Tudo VENDAVEL.")
        for c in novas:
            cache[str(c)] = "VENDAVEL"
    return cache


def filtrar_uso_interno(df: pd.DataFrame) -> tuple:
    col = next(
        (c for c in df.columns
         if "classe" in c.lower().replace("\xe1","a").replace("\xe3","a")
         and "raiz" in c.lower()),
        None
    )
    if col is None:
        return df, 0
    classes  = [str(x) for x in df[col].dropna().unique()]
    classif  = classificar_classes_groq(classes)
    mask     = df[col].astype(str).map(lambda x: classif.get(x, "VENDAVEL") == "USO_INTERNO")
    return df[~mask].copy(), int(mask.sum())


def _sugestao_compra(ranking: float, estoque: float) -> str:
    r, e = int(ranking), int(estoque)
    if r <= 20:    meta, prio = 300, "URGENTE"
    elif r <= 50:  meta, prio = 200, "CRITICO"
    elif r <= 100: meta, prio = 150, "ALTO"
    else:          meta, prio = 100, "MEDIO"
    qtd = max(0, meta - e)
    return f"{prio} — repor {qtd} un." if qtd > 0 else f"{prio} — estoque ok"


# ── processar ─────────────────────────────────────────────────────────────────

def processar(caminho: str = None) -> dict:
    if caminho is None:
        import glob
        arqs = glob.glob(os.path.join(PASTA_PADRAO, "*.xlsx"))
        if not arqs:
            raise FileNotFoundError(f"Nenhuma planilha .xlsx em {PASTA_PADRAO}")
        caminho = arqs[0]
    if not os.path.exists(caminho):
        raise FileNotFoundError(f"Planilha nao encontrada: {caminho}")

    df = carregar_planilha(caminho)
    df = preparar_dados(df)
    df, excluidos = filtrar_uso_interno(df)
    df["Risco"] = df.apply(classificar_risco, axis=1)

    cnt = df["Risco"].value_counts()
    vermelho = df[df["Risco"] == "VERMELHO"].sort_values("Ranking de Vendas").head(20)
    parados  = (df[(df["Risco"] == "AMARELO") & (df["Dias sem venda"] >= AMARELO_DIAS_SEM_VENDA)]
                .sort_values("Dias sem venda", ascending=False).head(20))
    sr = (df[df["Risco"] == "VERMELHO"].groupby("Setor").size().sort_values(ascending=False)
          if "Setor" in df.columns else pd.Series(dtype=int))

    return {
        "total":             len(df),
        "excluidos":         excluidos,
        "vermelho":          int(cnt.get("VERMELHO", 0)),
        "amarelo":           int(cnt.get("AMARELO", 0)),
        "verde":             int(cnt.get("VERDE", 0)),
        "top_vermelho":      vermelho,
        "top_parados":       parados,
        "setor_ruptura":     sr.head(12),
        "setor_ruptura_all": sr,
        "df_full":           df,
    }


# ── helpers HTML ──────────────────────────────────────────────────────────────

_DK = dict(          # plotly dark layout
    paper_bgcolor="#1E4575",
    plot_bgcolor ="#243F6A",
    font         =dict(color="#ECF0F1"),
    title_font   =dict(color="#ECF0F1", size=14),
    legend       =dict(bgcolor="#1E4575", bordercolor="#2C5282", borderwidth=1),
)

_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Segoe UI',Arial,sans-serif;background:#0F2744;color:#ECF0F1}
.topo{background:#0A1E36;padding:12px 28px;display:flex;justify-content:space-between;
      align-items:center;position:sticky;top:0;z-index:100;box-shadow:0 2px 8px rgba(0,0,0,.5)}
.topo h1{font-size:1.25rem;letter-spacing:1px}
.topo .sub{font-size:.78rem;opacity:.6;margin-top:3px}
.tab-bar{background:#0A1E36;display:flex;border-bottom:2px solid #2C5282;padding:0 20px}
.tab-btn{background:transparent;color:#7FB3D3;border:none;padding:12px 22px;cursor:pointer;
         font-size:.92rem;font-weight:700;border-bottom:3px solid transparent;margin-bottom:-2px;
         transition:color .15s}
.tab-btn:hover{color:#ECF0F1}
.tab-btn.active{color:#ECF0F1;border-bottom-color:#2980B9}
.nav-links{display:flex;gap:14px;padding:0 28px 0;background:#0F2744;border-bottom:1px solid #1E4575}
.nav-links a{color:#7FB3D3;text-decoration:none;font-size:.8rem;padding:6px 0;display:inline-block}
.nav-links a:hover{color:#ECF0F1}
.sec{background:#1E4575;margin:16px 24px;border-radius:8px;padding:20px 22px}
.sec h2{font-size:.97rem;color:#ECF0F1;border-left:4px solid #2980B9;padding-left:10px;margin-bottom:14px}
.cards{display:flex;gap:12px;flex-wrap:wrap}
.card{background:#243F6A;border-radius:8px;padding:14px 18px;flex:1;min-width:145px}
.card-titulo{font-size:.75rem;color:#7FB3D3;margin-bottom:4px;text-transform:uppercase;letter-spacing:.4px}
.card-val{font-size:1.8rem;font-weight:700;color:#ECF0F1}
.card-sub{font-size:.7rem;color:#5D8BA8;margin-top:4px}
.charts{display:flex;flex-wrap:wrap;gap:0}
.charts>div{flex:1;min-width:300px}
.two-col{display:flex;gap:16px;flex-wrap:wrap}
.two-col>div{flex:1;min-width:280px}
.tb{width:100%;border-collapse:collapse;font-size:.8rem}
.tb th{background:#0F2744;color:#ECF0F1;padding:8px 10px;text-align:left;white-space:nowrap;
       cursor:pointer;user-select:none}
.tb th:hover{background:#1A3A5C}
.tb td{padding:6px 10px;border-bottom:1px solid #2C5282;color:#D0E4F0}
.tb tr:hover td{background:#243F6A}
.tb tr.rv td{background:#3A1515}
.tb tr.rv:hover td{background:#4A1A1A}
.tb tr.am td{background:#3A2C0A}
.tb .badge{display:inline-block;padding:2px 8px;border-radius:12px;font-size:.72rem;font-weight:700}
.badge.V{background:#5C1A1A;color:#E74C3C}
.badge.A{background:#4A3210;color:#F1C40F}
.badge.G{background:#1A4A2E;color:#2ECC71}
.badge.A2{background:#1A3A5C;color:#3498DB}
.badge.B2{background:#2C3E50;color:#95A5A6}
.badge.C2{background:#3A2A1A;color:#E67E22}
.alert-red{background:#5C1A1A;border:1px solid #E74C3C;border-radius:6px;padding:10px 14px;
           color:#FADADD;font-size:.85rem;margin-bottom:12px}
.alert-yellow{background:#4A3210;border:1px solid #F1C40F;border-radius:6px;padding:10px 14px;
              color:#FDEBD0;font-size:.85rem;margin-bottom:12px}
.tw{overflow-x:auto}
.filtros{display:flex;gap:10px;margin-bottom:10px;flex-wrap:wrap;align-items:center}
.filtros input,.filtros select{padding:7px 11px;border:1px solid #2C5282;border-radius:6px;
                               font-size:.84rem;background:#243F6A;color:#ECF0F1}
.filtros button{padding:7px 15px;background:#2980B9;color:#fff;border:none;border-radius:6px;
                cursor:pointer;font-size:.84rem}
.filtros button:hover{background:#1A6FA8}
.btn-lp{background:#34495E!important}
.btn-print{background:#27AE60!important;color:#fff;border:none;padding:7px 15px;
           border-radius:4px;cursor:pointer;font-size:.84rem}
.btn-print:hover{background:#2ECC71!important}
.ic{font-size:.76rem;color:#7FB3D3;margin-bottom:6px}
.aviso{font-size:.76rem;color:#F1C40F;margin-bottom:8px}
.pag{display:flex;gap:5px;margin-top:10px;flex-wrap:wrap;justify-content:center}
.pag button{padding:4px 11px;border:1px solid #2C5282;background:#243F6A;color:#ECF0F1;
            border-radius:4px;cursor:pointer;font-size:.78rem}
.pag button.at{background:#2980B9;color:#fff;border-color:#2980B9}
@media print{
  .topo,.tab-bar,.nav-links,.filtros,.pag,.btn-print{display:none!important}
  body{background:#fff!important;color:#000!important}
  .sec{background:#fff!important;border:1px solid #ccc;box-shadow:none;
       color:#000!important;margin:8px;page-break-inside:avoid}
  .card{background:#f5f5f5!important;border:1px solid #ddd}
  .card-val,.card-titulo,.card-sub{color:#000!important}
  .tb td,.tb th{color:#000!important;background:#fff!important;border-color:#ccc!important}
  .tb tr.rv td{background:#ffeeee!important}
  .tb tr.am td{background:#fffaee!important}
  .badge{color:#000!important;background:#eee!important}
}
"""


def _col(df, *names):
    for n in names:
        if n in df.columns:
            return n
    return None


# ── Tab 1 — Classificacao de Risco ────────────────────────────────────────────

def _tab1_html(dados, go, pio) -> str:
    df    = dados["df_full"]
    sr    = dados["setor_ruptura_all"]
    total = dados["total"]
    excl  = dados["excluidos"]

    # pizza
    fig_p = go.Figure(go.Pie(
        labels=["RUPTURA", "ATENCAO", "NORMAL"],
        values=[dados["vermelho"], dados["amarelo"], dados["verde"]],
        marker_colors=["#E74C3C", "#F39C12", "#2ECC71"],
        hole=0.35, textinfo="label+percent",
    ))
    fig_p.update_layout(title="Distribuicao de Risco", height=370, margin=dict(t=50,b=10,l=20,r=20), **_DK)
    html_pizza = pio.to_html(fig_p, include_plotlyjs=True, full_html=False)

    # setores
    top_sr = sr.head(15)
    fig_b = go.Figure(go.Bar(
        x=top_sr.values[::-1], y=top_sr.index.astype(str)[::-1],
        orientation="h", marker_color="#E74C3C",
        text=top_sr.values[::-1], textposition="outside",
        textfont=dict(color="#ECF0F1"),
    ))
    fig_b.update_layout(title="Top Setores em Ruptura", height=420,
                        margin=dict(l=180,r=60,t=50,b=30), xaxis_title="Qtd",
                        xaxis=dict(color="#7FB3D3"), yaxis=dict(color="#7FB3D3"), **_DK)
    html_bar = pio.to_html(fig_b, include_plotlyjs=False, full_html=False)

    # tabela JS
    col_map = [
        ("Codigo",        ["Codigo","Código"]),
        ("Nome",          ["Nome"]),
        ("Setor",         ["Setor"]),
        ("Classe",        ["Classe de Produto Raiz"]),
        ("Estoque",       ["Estoque"]),
        ("Dias s/ venda", ["Dias sem venda"]),
        ("Ranking",       ["Ranking de Vendas"]),
        ("Fornecedor",    ["Fornecedor"]),
        ("Risco",         ["Risco"]),
    ]
    sel, lbl = [], []
    for label, cands in col_map:
        for c in cands:
            if c in df.columns:
                sel.append(c); lbl.append(label); break

    df_exp = df[sel].fillna("").copy()
    df_exp.columns = lbl
    for c in ["Estoque","Dias s/ venda","Ranking"]:
        if c in df_exp.columns:
            df_exp[c] = pd.to_numeric(df_exp[c], errors="coerce").fillna(0).astype(int).astype(str)

    ordem = {"VERMELHO":0,"AMARELO":1,"VERDE":2}
    df_exp["_o"] = df_exp["Risco"].map(ordem).fillna(3)
    df_exp = df_exp.sort_values(["_o"] + (["Ranking"] if "Ranking" in df_exp.columns else [])).drop(columns=["_o"])

    n_emb    = min(5000, len(df_exp))
    prods_js = json.dumps(df_exp.head(n_emb).values.tolist(), ensure_ascii=True)
    cols_js  = json.dumps(list(df_exp.columns), ensure_ascii=True)

    setores_uniq = sorted([s for s in df["Setor"].dropna().unique() if s]) if "Setor" in df.columns else []
    set_js = json.dumps(setores_uniq, ensure_ascii=True)

    forns_uniq = (sorted([str(f) for f in df["Fornecedor"].dropna().unique()
                          if str(f).strip() and str(f) != "nan"])
                  if "Fornecedor" in df.columns else [])
    forn_js = json.dumps(forns_uniq, ensure_ascii=True)

    aviso = (f"<p class='aviso'>Base: {total:,} produtos. Exibindo {n_emb:,}.</p>" if n_emb < total else "")

    # criticos
    df_crit = df[df["Risco"] == "VERMELHO"].sort_values("Ranking de Vendas").head(50)
    col_cod = _col(df, "Codigo","Código")
    linhas_crit = ""
    for _, row in df_crit.iterrows():
        rank = row.get("Ranking de Vendas", 9999)
        est  = row.get("Estoque", 0)
        nome = str(row.get("Nome","-"))[:55]
        setor= str(row.get("Setor","-"))
        cod  = str(row[col_cod]) if col_cod else "-"
        sug  = _sugestao_compra(float(rank), float(est))
        cor  = "#E74C3C" if "URGENTE" in sug else ("#E67E22" if "CRITICO" in sug else "#F1C40F")
        linhas_crit += (f"<tr><td>{cod}</td><td>{nome}</td><td>{setor}</td>"
                        f"<td style='text-align:center'>{int(float(est))}</td>"
                        f"<td style='text-align:center'>{int(float(rank))}</td>"
                        f"<td style='color:{cor};font-weight:700'>{sug}</td></tr>")

    cards = f"""
      <div class="card" style="border-top:4px solid #3498DB">
        <div class="card-titulo">Total Analisado</div><div class="card-val">{total:,}</div>
        <div class="card-sub">produtos ativos vendaveis</div></div>
      <div class="card" style="border-top:4px solid #E74C3C">
        <div class="card-titulo">RUPTURA</div>
        <div class="card-val" style="color:#E74C3C">{dados['vermelho']:,}</div>
        <div class="card-sub">estoque critico</div></div>
      <div class="card" style="border-top:4px solid #F39C12">
        <div class="card-titulo">ATENCAO</div>
        <div class="card-val" style="color:#F39C12">{dados['amarelo']:,}</div>
        <div class="card-sub">estoque baixo ou parado</div></div>
      <div class="card" style="border-top:4px solid #2ECC71">
        <div class="card-titulo">NORMAL</div>
        <div class="card-val" style="color:#2ECC71">{dados['verde']:,}</div>
        <div class="card-sub">estoque adequado</div></div>
      <div class="card" style="border-top:4px solid #95A5A6">
        <div class="card-titulo">Uso Interno Excluido</div>
        <div class="card-val" style="color:#95A5A6">{excl:,}</div>
        <div class="card-sub">filtrados pela IA</div></div>"""

    return f"""
<div class="sec" id="resumo">
  <h2>Resumo Geral</h2>
  <div class="cards">{cards}</div>
</div>
<div class="sec" id="graficos">
  <h2>Graficos</h2>
  <div class="charts"><div>{html_pizza}</div><div>{html_bar}</div></div>
</div>
<div class="sec" id="tabela">
  <h2>Todos os Produtos</h2>{aviso}
  <div class="filtros">
    <input id="q1" type="text" placeholder="Buscar nome, codigo ou fornecedor..." onkeydown="if(event.key==='Enter')f1()">
    <select id="fR1"><option value="">Todos os riscos</option>
      <option value="VERMELHO">VERMELHO — Ruptura</option>
      <option value="AMARELO">AMARELO — Atencao</option>
      <option value="VERDE">VERDE — Normal</option></select>
    <select id="fS1"><option value="">Todos os setores</option></select>
    <button onclick="f1()">Filtrar</button>
    <button class="btn-lp" onclick="l1()">Limpar</button>
    <button class="btn-print" onclick="window.print()">Imprimir</button>
  </div>
  <div class="filtros" style="margin-top:-4px">
    <select id="fF1"><option value="">Todos os fornecedores</option></select>
    <select id="fD1">
      <option value="">Todos os dias sem venda</option>
      <option value="0-7">0 a 7 dias</option>
      <option value="8-30">8 a 30 dias</option>
      <option value="31-60">31 a 60 dias</option>
      <option value="60+">Mais de 60 dias</option>
    </select>
    <select id="fRk1">
      <option value="">Todos os rankings</option>
      <option value="top500">Top 500 — mais vendidos</option>
      <option value="501-2000">501 a 2.000</option>
      <option value="2001-5000">2.001 a 5.000</option>
      <option value="5000+">5.000+ — menos vendidos</option>
    </select>
  </div>
  <div class="ic" id="ic1"></div>
  <div class="tw"><table class="tb"><thead id="th1"></thead><tbody id="tb1"></tbody></table></div>
  <div class="pag" id="pg1"></div>
</div>
<div class="sec" id="criticos">
  <h2>Produtos Criticos — Top 50 em Ruptura com Sugestao de Compra</h2>
  <p style="font-size:.76rem;color:#7FB3D3;margin-bottom:10px">Ranking 1-20=300un | 21-50=200un | 51-100=150un | 100+=100un (menos estoque atual)</p>
  <div class="tw"><table class="tb">
    <thead><tr><th>Codigo</th><th>Nome</th><th>Setor</th><th>Estoque</th><th>Ranking</th><th>Sugestao</th></tr></thead>
    <tbody>{linhas_crit}</tbody>
  </table></div>
</div>
<script>
(function(){{
const D1={prods_js};
const C1={cols_js};
const SET1={set_js};
const FORN1={forn_js};
const PP=50;
let fil=[...D1],pg=0,sc=-1,sa=true;

// Populando setor
const fS=document.getElementById('fS1');
SET1.forEach(s=>{{const o=document.createElement('option');o.value=s;o.textContent=s;fS.appendChild(o);}});

// Populando fornecedor
const fF=document.getElementById('fF1');
FORN1.forEach(f=>{{const o=document.createElement('option');o.value=f;o.textContent=f;fF.appendChild(o);}});

const thead=document.getElementById('th1');
const trh=document.createElement('tr');
C1.forEach((c,i)=>{{const th=document.createElement('th');th.textContent=c;
  th.onclick=()=>{{sc===i?sa=!sa:(sc=i,sa=true);srt();ren();}};trh.appendChild(th);}});
thead.appendChild(trh);

const ri    = C1.indexOf('Risco');
const si_i  = C1.indexOf('Setor');
const fi_i  = C1.indexOf('Fornecedor');
const di_i  = C1.indexOf('Dias s/ venda');
const rki_i = C1.indexOf('Ranking');

function badge(r){{const m={{'VERMELHO':'V','AMARELO':'A','VERDE':'G'}};return`<span class="badge ${{m[r]||''}}">${{r}}</span>`;}}

function ren(){{
  const s=pg*PP,sl=fil.slice(s,s+PP);
  document.getElementById('tb1').innerHTML=sl.map(r=>{{
    const cl=ri>=0&&r[ri]==='VERMELHO'?'rv':ri>=0&&r[ri]==='AMARELO'?'am':'';
    return`<tr class="${{cl}}">${{r.map((v,i)=>i===ri?`<td>${{badge(v)}}</td>`:`<td>${{v}}</td>`).join('')}}</tr>`;
  }}).join('');
  document.getElementById('ic1').textContent=fil.length?`Exibindo ${{s+1}}\u2013${{Math.min(s+PP,fil.length)}} de ${{fil.length}} resultados`:'Nenhum resultado.';
  const tot=Math.ceil(fil.length/PP);
  document.getElementById('pg1').innerHTML=tot>1?Array.from({{length:Math.min(tot,20)}},(_,i)=>`<button class="${{i===pg?'at':''}}" onclick="irp1(${{i}})">${{i+1}}</button>`).join(''):'';
}}

window.irp1=p=>{{pg=p;ren();document.getElementById('tabela').scrollIntoView({{behavior:'smooth'}});}};

function srt(){{if(sc<0)return;fil.sort((a,b)=>{{const va=a[sc],vb=b[sc];const na=parseFloat(va),nb=parseFloat(vb);if(!isNaN(na)&&!isNaN(nb))return sa?na-nb:nb-na;return sa?String(va).localeCompare(String(vb)):String(vb).localeCompare(String(va));}});}}

window.f1=()=>{{
  const q    = document.getElementById('q1').value.toLowerCase().trim();
  const fR   = document.getElementById('fR1').value;
  const fSt  = document.getElementById('fS1').value;
  const fFn  = document.getElementById('fF1').value;
  const fD   = document.getElementById('fD1').value;
  const fRk  = document.getElementById('fRk1').value;
  fil=D1.filter(r=>{{
    if(fR  && ri>=0  && r[ri]  !==fR)  return false;
    if(fSt && si_i>=0 && r[si_i]!==fSt) return false;
    if(fFn && fi_i>=0 && r[fi_i]!==fFn) return false;
    if(fD  && di_i>=0){{
      const d=parseFloat(r[di_i])||0;
      if(fD==='0-7'   &&(d<0||d>7))    return false;
      if(fD==='8-30'  &&(d<8||d>30))   return false;
      if(fD==='31-60' &&(d<31||d>60))  return false;
      if(fD==='60+'   &&d<=60)          return false;
    }}
    if(fRk && rki_i>=0){{
      const rk=parseFloat(r[rki_i])||9999;
      if(fRk==='top500'     &&rk>500)           return false;
      if(fRk==='501-2000'   &&(rk<=500||rk>2000))  return false;
      if(fRk==='2001-5000'  &&(rk<=2000||rk>5000)) return false;
      if(fRk==='5000+'      &&rk<=5000)         return false;
    }}
    if(q && !r.some(c=>String(c).toLowerCase().includes(q))) return false;
    return true;
  }});
  srt();pg=0;ren();
}};

window.l1=()=>{{
  ['q1','fR1','fS1','fF1','fD1','fRk1'].forEach(id=>{{
    const el=document.getElementById(id);
    if(el)el.value='';
  }});
  fil=[...D1];srt();pg=0;ren();
}};

if(ri>=0){{
  const ord={{'VERMELHO':0,'AMARELO':1,'VERDE':2}};
  fil.sort((a,b)=>{{
    const d=(ord[a[ri]]||3)-(ord[b[ri]]||3);
    if(d!==0)return d;
    return rki_i>=0?parseFloat(a[rki_i]||9999)-parseFloat(b[rki_i]||9999):0;
  }});
}}
ren();
}})();
</script>"""


# ── Tab 2 — Analise Estrategica ────────────────────────────────────────────────

def _tab2_html(dados, go, pio) -> str:
    df = dados["df_full"].copy()
    parts = []

    # ── SEC 1: ABC ───────────────────────────────────────────────────────────
    df_v = df[df["Ranking de Vendas"] < 9000].sort_values("Ranking de Vendas").reset_index(drop=True)
    n = len(df_v)
    ca, cb = int(n * 0.20), int(n * 0.50)
    df_v.loc[:ca-1,  "Classe_ABC"] = "A"
    df_v.loc[ca:cb-1,"Classe_ABC"] = "B"
    df_v.loc[cb:,    "Classe_ABC"] = "C"
    df_nv = df[df["Ranking de Vendas"] >= 9000].copy()
    df_nv["Classe_ABC"] = "C"
    df_abc = pd.concat([df_v, df_nv], ignore_index=True)
    df["Classe_ABC"] = df_abc["Classe_ABC"].values if len(df_abc) == len(df) else "C"

    cnt_a  = int((df["Classe_ABC"] == "A").sum())
    cnt_b  = int((df["Classe_ABC"] == "B").sum())
    cnt_c  = int((df["Classe_ABC"] == "C").sum())
    crit_a = int(((df["Classe_ABC"] == "A") & (df["Risco"] == "VERMELHO")).sum())

    fig_abc = go.Figure(go.Pie(
        labels=["Classe A (top 20%)", "Classe B (30%)", "Classe C (50%)"],
        values=[cnt_a, cnt_b, cnt_c],
        marker_colors=["#F1C40F","#3498DB","#95A5A6"],
        hole=0.35, textinfo="label+percent",
    ))
    fig_abc.update_layout(title="Distribuicao ABC", height=340, margin=dict(t=50,b=10,l=20,r=20), **_DK)
    html_abc_pie = pio.to_html(fig_abc, include_plotlyjs=False, full_html=False)

    col_cod = _col(df, "Codigo","Código")
    tab_a = df[(df["Classe_ABC"]=="A")].sort_values("Ranking de Vendas").head(30)
    linhas_a = ""
    for _, r in tab_a.iterrows():
        risco = r.get("Risco","")
        badge = f'<span class="badge V">RUPTURA</span>' if risco=="VERMELHO" else (
                f'<span class="badge A">ATENCAO</span>' if risco=="AMARELO" else "")
        star  = "* " if risco=="VERMELHO" else ""
        linhas_a += (f"<tr class='{'rv' if risco=='VERMELHO' else ''}'>"
                     f"<td>{star}{str(r[col_cod]) if col_cod else '-'}</td>"
                     f"<td>{str(r.get('Nome','-'))[:45]}</td>"
                     f"<td>{str(r.get('Setor','-'))}</td>"
                     f"<td style='text-align:center'>{int(float(r['Estoque']))}</td>"
                     f"<td style='text-align:center'>{int(float(r['Ranking de Vendas']))}</td>"
                     f"<td>{badge}</td></tr>")

    alerta_a = (f'<div class="alert-red">ATENCAO: {crit_a} produto(s) Classe A em RUPTURA — '
                f'sao os mais vendidos da loja!</div>' if crit_a > 0 else "")

    sec1 = f"""
<div class="sec" id="abc">
  <h2>Secao 1 — Analise ABC (Curva ABC de Vendas)</h2>
  {alerta_a}
  <div class="cards">
    <div class="card" style="border-top:4px solid #F1C40F">
      <div class="card-titulo">Classe A — Top 20%</div>
      <div class="card-val" style="color:#F1C40F">{cnt_a:,}</div>
      <div class="card-sub">geram ~80% das vendas</div></div>
    <div class="card" style="border-top:4px solid #3498DB">
      <div class="card-titulo">Classe B — Proximos 30%</div>
      <div class="card-val" style="color:#3498DB">{cnt_b:,}</div>
      <div class="card-sub">vendas intermediarias</div></div>
    <div class="card" style="border-top:4px solid #95A5A6">
      <div class="card-titulo">Classe C — Ultimos 50%</div>
      <div class="card-val" style="color:#95A5A6">{cnt_c:,}</div>
      <div class="card-sub">menor giro</div></div>
    <div class="card" style="border-top:4px solid #E74C3C">
      <div class="card-titulo">Classe A em RUPTURA</div>
      <div class="card-val" style="color:#E74C3C">{crit_a:,}</div>
      <div class="card-sub">acoes imediatas necessarias</div></div>
  </div>
  <div class="charts" style="margin-top:16px">
    <div>{html_abc_pie}</div>
    <div>
      <h3 style="color:#7FB3D3;font-size:.88rem;margin:16px 0 8px">Top 30 Produtos Classe A</h3>
      <div class="tw"><table class="tb">
        <thead><tr><th>Codigo</th><th>Nome</th><th>Setor</th><th>Estoque</th><th>Ranking</th><th>Status</th></tr></thead>
        <tbody>{linhas_a}</tbody>
      </table></div>
    </div>
  </div>
</div>"""
    parts.append(sec1)

    # ── SEC 2: Encalhados ────────────────────────────────────────────────────
    media_est  = df["Estoque"].mean()
    enc_df     = (df[(df["Dias sem venda"] > 30) & (df["Estoque"] > media_est)]
                  .sort_values("Dias sem venda", ascending=False))
    n_enc      = len(enc_df)
    val_capital = enc_df["Estoque"].sum()

    def _sug_enc(dias):
        if dias > 90:  return "Avaliar devolucao ao fornecedor"
        if dias > 60:  return "Promover com desconto agressivo"
        return "Considerar promocao"

    linhas_enc = ""
    col_forn   = _col(df, "Fornecedor")
    for _, r in enc_df.head(50).iterrows():
        dias = int(float(r.get("Dias sem venda",0)))
        sug  = _sug_enc(dias)
        cor  = "#E74C3C" if dias>90 else ("#E67E22" if dias>60 else "#F1C40F")
        linhas_enc += (
            f"<tr><td>{str(r[col_cod]) if col_cod else '-'}</td>"
            f"<td>{str(r.get('Nome','-'))[:45]}</td>"
            f"<td style='text-align:center'>{int(float(r['Estoque']))}</td>"
            f"<td style='text-align:center;color:{cor};font-weight:700'>{dias}</td>"
            f"<td>{str(r.get('Setor','-'))}</td>"
            f"<td>{str(r[col_forn]) if col_forn else '-'}</td>"
            f"<td style='color:{cor}'>{sug}</td></tr>"
        )

    sec2 = f"""
<div class="sec" id="encalhados">
  <h2>Secao 2 — Produtos Encalhados (Capital Parado)</h2>
  <div class="cards">
    <div class="card" style="border-top:4px solid #E67E22">
      <div class="card-titulo">Produtos Encalhados</div>
      <div class="card-val" style="color:#E67E22">{n_enc:,}</div>
      <div class="card-sub">mais de 30 dias sem venda e estoque acima da media</div></div>
    <div class="card" style="border-top:4px solid #E74C3C">
      <div class="card-titulo">Unidades Paradas</div>
      <div class="card-val" style="color:#E74C3C">{val_capital:,.0f}</div>
      <div class="card-sub">total de unidades em estoque encalhado</div></div>
  </div>
  <p style="font-size:.76rem;color:#7FB3D3;margin:12px 0 8px">Exibindo top 50 mais encalhados. Vermelho = mais de 90 dias.</p>
  <div class="tw"><table class="tb">
    <thead><tr><th>Codigo</th><th>Nome</th><th>Estoque</th><th>Dias Parado</th><th>Setor</th><th>Fornecedor</th><th>Sugestao</th></tr></thead>
    <tbody>{linhas_enc}</tbody>
  </table></div>
</div>"""
    parts.append(sec2)

    # ── SEC 3: Fornecedor ────────────────────────────────────────────────────
    if col_forn and col_forn in df.columns:
        forn_tot  = df.groupby(col_forn).size().rename("Total")
        forn_rup  = df[df["Risco"]=="VERMELHO"].groupby(col_forn).size().rename("Ruptura")
        forn_df   = pd.DataFrame({"Total": forn_tot, "Ruptura": forn_rup}).fillna(0)
        forn_df["Ruptura"] = forn_df["Ruptura"].astype(int)
        forn_df["Taxa%"]   = (forn_df["Ruptura"] / forn_df["Total"] * 100).round(1)
        forn_top  = forn_df.sort_values("Ruptura", ascending=False).head(15)

        alertas_forn = forn_df[forn_df["Taxa%"] > 30].sort_values("Taxa%", ascending=False)
        alerta_forn_html = ""
        for forn, row in alertas_forn.head(5).iterrows():
            alerta_forn_html += (f'<div class="alert-red">Fornecedor "{forn}": '
                                 f'{row["Ruptura"]:.0f} de {row["Total"]:.0f} produtos em ruptura '
                                 f'({row["Taxa%"]:.0f}%) — possivel problema de entrega</div>')

        fig_forn = go.Figure(go.Bar(
            x=forn_top["Ruptura"].values[::-1],
            y=forn_top.index.astype(str)[::-1],
            orientation="h",
            marker_color=["#E74C3C" if t>30 else "#F39C12"
                          for t in forn_top["Taxa%"].values[::-1]],
            text=[f"{t:.0f}%" for t in forn_top["Taxa%"].values[::-1]],
            textposition="outside",
            textfont=dict(color="#ECF0F1"),
        ))
        fig_forn.update_layout(title="Top Fornecedores por Produtos em Ruptura",
                               height=420, margin=dict(l=200,r=80,t=50,b=30),
                               xaxis_title="Produtos em ruptura",
                               xaxis=dict(color="#7FB3D3"), yaxis=dict(color="#7FB3D3"), **_DK)
        html_forn_bar = pio.to_html(fig_forn, include_plotlyjs=False, full_html=False)

        linhas_forn = ""
        for forn, row in forn_df.sort_values("Taxa%", ascending=False).head(20).iterrows():
            cor = "#E74C3C" if row["Taxa%"]>30 else ("#F1C40F" if row["Taxa%"]>15 else "#2ECC71")
            linhas_forn += (f"<tr><td>{forn}</td>"
                            f"<td style='text-align:center'>{int(row['Total'])}</td>"
                            f"<td style='text-align:center'>{int(row['Ruptura'])}</td>"
                            f"<td style='text-align:center;color:{cor};font-weight:700'>{row['Taxa%']:.1f}%</td></tr>")

        sec3 = f"""
<div class="sec" id="fornecedores">
  <h2>Secao 3 — Analise por Fornecedor</h2>
  {alerta_forn_html}
  {html_forn_bar}
  <h3 style="color:#7FB3D3;font-size:.88rem;margin:16px 0 8px">Top 20 — Taxa de Ruptura por Fornecedor</h3>
  <div class="tw"><table class="tb">
    <thead><tr><th>Fornecedor</th><th>Total Produtos</th><th>Em Ruptura</th><th>Taxa %</th></tr></thead>
    <tbody>{linhas_forn}</tbody>
  </table></div>
</div>"""
    else:
        sec3 = '<div class="sec" id="fornecedores"><h2>Secao 3 — Analise por Fornecedor</h2><p style="color:#7FB3D3">Coluna Fornecedor nao encontrada na planilha.</p></div>'
    parts.append(sec3)

    # ── SEC 4: Setor ────────────────────────────────────────────────────────
    if "Setor" in df.columns:
        setor_piv = (df.groupby(["Setor","Risco"]).size()
                     .unstack(fill_value=0)
                     .reindex(columns=["VERMELHO","AMARELO","VERDE"], fill_value=0))
        setor_piv["Total"]    = setor_piv.sum(axis=1)
        setor_piv["Pct_Risco"]= (setor_piv["VERMELHO"] / setor_piv["Total"] * 100).round(1)
        setor_ord  = setor_piv.sort_values("VERMELHO", ascending=False)
        top_setor  = setor_ord.head(15)

        fig_setor = go.Figure()
        for risco, cor in [("VERMELHO","#E74C3C"),("AMARELO","#F39C12"),("VERDE","#2ECC71")]:
            if risco in top_setor.columns:
                fig_setor.add_trace(go.Bar(
                    name=risco, x=top_setor.index.astype(str),
                    y=top_setor[risco].values, marker_color=cor,
                ))
        fig_setor.update_layout(
            barmode="stack", title="Situacao por Setor (empilhado)", height=420,
            margin=dict(l=40,r=40,t=50,b=80),
            xaxis=dict(tickangle=-35, color="#7FB3D3"),
            yaxis=dict(title="Qtd produtos", color="#7FB3D3"), **_DK,
        )
        html_setor_bar = pio.to_html(fig_setor, include_plotlyjs=False, full_html=False)

        pior_setor = setor_ord.index[0] if len(setor_ord) > 0 else "-"
        pior_pct   = setor_ord["Pct_Risco"].iloc[0] if len(setor_ord) > 0 else 0

        alerta_setor = (f'<div class="alert-yellow">Setor com maior % de risco: '
                        f'<strong>{pior_setor}</strong> — {pior_pct:.0f}% dos produtos em ruptura</div>')

        linhas_setor = ""
        for setor, row in setor_ord.iterrows():
            pct = row["Pct_Risco"]
            cor = "#E74C3C" if pct>30 else ("#F1C40F" if pct>15 else "#2ECC71")
            linhas_setor += (
                f"<tr><td>{setor}</td>"
                f"<td style='text-align:center'>{int(row['Total'])}</td>"
                f"<td style='text-align:center;color:#E74C3C'>{int(row['VERMELHO'])}</td>"
                f"<td style='text-align:center;color:#F39C12'>{int(row['AMARELO'])}</td>"
                f"<td style='text-align:center;color:#2ECC71'>{int(row['VERDE'])}</td>"
                f"<td style='text-align:center;color:{cor};font-weight:700'>{pct:.1f}%</td></tr>"
            )

        sec4 = f"""
<div class="sec" id="setores">
  <h2>Secao 4 — Analise por Setor</h2>
  {alerta_setor}
  {html_setor_bar}
  <h3 style="color:#7FB3D3;font-size:.88rem;margin:16px 0 8px">Resumo por Setor</h3>
  <div class="tw"><table class="tb">
    <thead><tr><th>Setor</th><th>Total</th><th>Ruptura</th><th>Atencao</th><th>Normal</th><th>% Risco</th></tr></thead>
    <tbody>{linhas_setor}</tbody>
  </table></div>
</div>"""
    else:
        sec4 = '<div class="sec" id="setores"><h2>Secao 4 — Analise por Setor</h2><p style="color:#7FB3D3">Coluna Setor nao encontrada.</p></div>'
    parts.append(sec4)

    # ── SEC 5: Estrelas e Problemas ──────────────────────────────────────────
    estrelas = (df[(df["Ranking de Vendas"] <= 500) &
                    (df["Estoque"] > AMARELO_ESTOQUE_MAX) &
                    (df["Dias sem venda"] < AMARELO_DIAS_SEM_VENDA)]
                .sort_values("Ranking de Vendas").head(20))
    problemas = (df[(df["Ranking de Vendas"] <= 500) &
                    (df["Risco"] == "VERMELHO")]
                 .sort_values("Ranking de Vendas").head(20))

    def _tab_rows(sub, cor_badge, badge_txt):
        out = ""
        for _, r in sub.iterrows():
            out += (f"<tr><td>{str(r[col_cod]) if col_cod else '-'}</td>"
                    f"<td>{str(r.get('Nome','-'))[:38]}</td>"
                    f"<td>{str(r.get('Setor','-'))}</td>"
                    f"<td style='text-align:center'>{int(float(r['Estoque']))}</td>"
                    f"<td style='text-align:center'>{int(float(r['Ranking de Vendas']))}</td></tr>")
        return out

    sec5 = f"""
<div class="sec" id="estrelas-problemas">
  <h2>Secao 5 — Produtos Estrela e Problemas</h2>
  <div class="two-col">
    <div>
      <h3 style="color:#2ECC71;font-size:.9rem;margin-bottom:8px">ESTRELAS (top 500 ranking, estoque ok)</h3>
      <div class="tw"><table class="tb">
        <thead><tr><th>Codigo</th><th>Nome</th><th>Setor</th><th>Estoque</th><th>Ranking</th></tr></thead>
        <tbody>{_tab_rows(estrelas, "#2ECC71", "ESTRELA")}</tbody>
      </table></div>
    </div>
    <div>
      <h3 style="color:#E74C3C;font-size:.9rem;margin-bottom:8px">PROBLEMAS (top 500 ranking, em ruptura)</h3>
      <div class="tw"><table class="tb">
        <thead><tr><th>Codigo</th><th>Nome</th><th>Setor</th><th>Estoque</th><th>Ranking</th></tr></thead>
        <tbody>{_tab_rows(problemas, "#E74C3C", "PROBLEMA")}</tbody>
      </table></div>
    </div>
  </div>
</div>"""
    parts.append(sec5)

    return "\n".join(parts)


# ── gerar HTML completo ───────────────────────────────────────────────────────

def gerar_html_dashboard(dados: dict, caminho_saida: str) -> str:
    import plotly.graph_objects as go
    import plotly.io as pio

    total = dados["total"]
    excl  = dados["excluidos"]

    tab1 = _tab1_html(dados, go, pio)
    tab2 = _tab2_html(dados, go, pio)

    nav1 = '<a href="#resumo">Resumo</a><a href="#graficos">Graficos</a><a href="#tabela">Tabela</a><a href="#criticos">Criticos</a>'
    nav2 = '<a href="#abc">ABC</a><a href="#encalhados">Encalhados</a><a href="#fornecedores">Fornecedores</a><a href="#setores">Setores</a><a href="#estrelas-problemas">Estrelas</a>'

    html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>StockGuard — Ruptura de Estoque</title>
<style>{_CSS}</style>
</head>
<body>

<div class="topo">
  <div>
    <h1>StockGuard — Ruptura de Estoque</h1>
    <div class="sub">Gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')} &nbsp;|&nbsp; {total:,} produtos &nbsp;|&nbsp; {excl:,} uso interno excluidos</div>
  </div>
</div>

<div class="tab-bar">
  <button class="tab-btn active" id="tbtn1" onclick="showTab(1)">Classificacao de Risco</button>
  <button class="tab-btn"        id="tbtn2" onclick="showTab(2)">Analise Estrategica</button>
</div>

<div class="nav-links" id="nav1" style="display:flex">{nav1}</div>
<div class="nav-links" id="nav2" style="display:none">{nav2}</div>

<div id="tab1-content">{tab1}</div>
<div id="tab2-content" style="display:none">{tab2}</div>

<script>
function showTab(n){{
  document.getElementById('tab1-content').style.display=n===1?'block':'none';
  document.getElementById('tab2-content').style.display=n===2?'block':'none';
  document.getElementById('nav1').style.display=n===1?'flex':'none';
  document.getElementById('nav2').style.display=n===2?'flex':'none';
  document.getElementById('tbtn1').className='tab-btn'+(n===1?' active':'');
  document.getElementById('tbtn2').className='tab-btn'+(n===2?' active':'');
  window.scrollTo({{top:0,behavior:'smooth'}});
  setTimeout(function(){{
    document.querySelectorAll('.plotly-graph-div').forEach(function(el){{
      if(typeof Plotly!=='undefined'){{try{{Plotly.Plots.resize(el);}}catch(e){{}}}}
    }});
  }},120);
}}
</script>
</body>
</html>"""

    os.makedirs(
        os.path.dirname(caminho_saida) if os.path.dirname(caminho_saida) else "relatorios",
        exist_ok=True,
    )
    with open(caminho_saida, "w", encoding="utf-8") as f:
        f.write(html)
    return caminho_saida
