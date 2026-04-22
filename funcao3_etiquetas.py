import os
import re
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


LARGURA = 4.5 * cm
ALTURA  = 1.1 * cm


def carregar_colaboradores(caminho: str) -> list[dict]:
    """Le o .xls no formato XML e retorna lista de dicts com matricula e nome."""
    with open(caminho, "r", encoding="utf-8", errors="ignore") as f:
        conteudo = f.read()

    linhas = re.findall(r"<Row[^>]*>(.*?)</Row>", conteudo, re.DOTALL)

    colaboradores = []
    for linha in linhas[1:]:  # pula cabecalho
        celulas = re.findall(r"<Data[^>]*>(.*?)</Data>", linha, re.DOTALL)
        if len(celulas) >= 2:
            matricula = celulas[0].strip()
            nome = celulas[1].strip().upper()
            if matricula and nome:
                colaboradores.append({"matricula": matricula, "nome": nome})

    return colaboradores


def formatar_nome_etiqueta(nome_completo: str) -> str:
    """Retorna primeiro nome + ultimo sobrenome, ignorando conectivos."""
    partes = nome_completo.strip().split()
    if not partes:
        return nome_completo
    if len(partes) == 1:
        return partes[0]
    return f"{partes[0]} {partes[-1]}"


def buscar_colaborador(colaboradores: list[dict], termo: str) -> list[dict]:
    termo = termo.strip().upper()
    return [c for c in colaboradores if termo in c["nome"]]


_TINTA = colors.HexColor("#1A1A1A")

def _desenhar_etiqueta(c, x: float, y: float, matricula: str, nome_etiqueta: str):
    """Desenha uma etiqueta no canvas na posicao (x, y) — canto inferior esquerdo."""
    c.setStrokeColor(_TINTA)
    c.setLineWidth(0.9)
    c.rect(x + 0.05 * cm, y + 0.05 * cm, LARGURA - 0.1 * cm, ALTURA - 0.1 * cm)

    c.setFillColor(_TINTA)
    c.setFont("Helvetica", 10)
    c.drawCentredString(x + LARGURA / 2, y + 0.72 * cm, matricula)

    c.setStrokeColor(_TINTA)
    c.setLineWidth(0.8)
    c.line(x + 0.15 * cm, y + 0.52 * cm, x + LARGURA - 0.15 * cm, y + 0.52 * cm)

    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(x + LARGURA / 2, y + 0.20 * cm, nome_etiqueta)


def gerar_etiqueta_pdf(matricula: str, nome_etiqueta: str, caminho_saida: str) -> str:
    pasta = os.path.dirname(caminho_saida)
    if pasta:
        os.makedirs(pasta, exist_ok=True)

    c = canvas.Canvas(caminho_saida, pagesize=(LARGURA, ALTURA))
    _desenhar_etiqueta(c, 0, 0, matricula, nome_etiqueta)
    c.save()
    return caminho_saida


def gerar_folha_a4(colaboradores_lista: list, caminho_saida: str) -> str:
    """Gera PDF A4 com todas as etiquetas da lista organizadas em grade."""
    PAGE_W, PAGE_H = A4
    MARGIN_X = 0.5 * cm
    MARGIN_Y = 0.5 * cm
    GAP_X    = 0.3 * cm
    GAP_Y    = 0.2 * cm

    step_x = LARGURA + GAP_X
    step_y = ALTURA  + GAP_Y
    cols   = int((PAGE_W - 2 * MARGIN_X + GAP_X) / step_x)
    rows   = int((PAGE_H - 2 * MARGIN_Y + GAP_Y) / step_y)
    per_pg = cols * rows

    pasta = os.path.dirname(caminho_saida)
    if pasta:
        os.makedirs(pasta, exist_ok=True)

    c = canvas.Canvas(caminho_saida, pagesize=A4)

    for i, colab in enumerate(colaboradores_lista):
        if i > 0 and i % per_pg == 0:
            c.showPage()

        pos   = i % per_pg
        col   = pos % cols
        row   = pos // cols
        x     = MARGIN_X + col * step_x
        y     = PAGE_H - MARGIN_Y - (row + 1) * ALTURA - row * GAP_Y

        nome_e = formatar_nome_etiqueta(colab["nome"])
        _desenhar_etiqueta(c, x, y, colab["matricula"], nome_e)

    c.save()
    return caminho_saida


PASTA_PADRAO = os.path.join("dados", "funcao3")


def executar(caminho_planilha: str = None, termo_busca: str = None) -> dict:
    if caminho_planilha is None:
        import glob
        arquivos = glob.glob(os.path.join(PASTA_PADRAO, "*.xls")) + glob.glob(os.path.join(PASTA_PADRAO, "*.xlsx"))
        if not arquivos:
            raise FileNotFoundError(f"Nenhuma planilha encontrada em {PASTA_PADRAO}")
        caminho_planilha = arquivos[0]

    if not os.path.exists(caminho_planilha):
        raise FileNotFoundError(f"Planilha nao encontrada: {caminho_planilha}")

    colaboradores = carregar_colaboradores(caminho_planilha)

    if termo_busca is None:
        termo_busca = input("Digite o nome do colaborador: ")

    encontrados = buscar_colaborador(colaboradores, termo_busca)

    if not encontrados:
        return {"erro": f"Nenhum colaborador encontrado para '{termo_busca}'"}

    if len(encontrados) > 1:
        print(f"{len(encontrados)} colaboradores encontrados:")
        for i, c in enumerate(encontrados):
            print(f"  {i+1}. {c['matricula']} — {c['nome']}")
        escolha = int(input("Digite o numero: ")) - 1
        colaborador = encontrados[escolha]
    else:
        colaborador = encontrados[0]

    nome_etiqueta = formatar_nome_etiqueta(colaborador["nome"])
    nome_arquivo = f"{colaborador['matricula']}_{nome_etiqueta.replace(' ', '_')}.pdf"
    caminho_saida = os.path.join("etiquetas", nome_arquivo)

    gerar_etiqueta_pdf(colaborador["matricula"], nome_etiqueta, caminho_saida)

    return {
        "matricula": colaborador["matricula"],
        "nome_completo": colaborador["nome"],
        "nome_etiqueta": nome_etiqueta,
        "arquivo": caminho_saida,
    }


if __name__ == "__main__":
    resultado = executar()
    if "erro" in resultado:
        print(resultado["erro"])
    else:
        print(f"Etiqueta gerada: {resultado['arquivo']}")
        print(f"Matricula: {resultado['matricula']}")
        print(f"Nome na etiqueta: {resultado['nome_etiqueta']}")
