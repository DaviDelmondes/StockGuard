# StockGuard — Contexto do Projeto

## O que é este projeto

StockGuard é um sistema de gestão inteligente para supermercados desenvolvido em Python.
Ele resolve três problemas reais da empresa usando automação e IA local.
Roda 100% offline — sem internet, sem nuvem, sem chave de API.

A IA utilizada é o modelo **Mistral**, rodando localmente via **Ollama**.
Já está instalado e testado na máquina de desenvolvimento.

---

## As 3 Funções do Sistema

### Função 1 — Classificador de Risco de Ruptura de Estoque
- Lê a planilha de estoque da loja (arquivo `.xlsx`)
- A planilha tem 11.114 produtos e 24 colunas
- Classifica cada produto em 3 níveis de risco usando regras matemáticas (sem IA):
  - **VERMELHO** → estoque baixo + produto com ranking alto (vende muito)
  - **AMARELO** → estoque médio OU muitos dias sem vender
  - **VERDE** → estoque suficiente e vendendo regularmente
- As 3 variáveis usadas: `Estoque`, `Ranking de Vendas`, `Dias sem venda`
- Gera um relatório visual interativo com plotly
- Não usa o Mistral — só pandas e regras

### Função 2 — Análise de Despesas da Loja
- Lê a planilha de despesas (arquivo `.xlsx`)
- A planilha tem 46.959 lançamentos de Janeiro a Abril/2026
- Agrupa por categoria (Gerencial Descricao) e por mês
- Detecta automaticamente anomalias — ex: Abril/2026 teve R$ 32,5 milhões vs ~R$ 18 milhões nos outros meses
- **Usa o Mistral** para traduzir lançamentos confusos como:
  - ENTRADA: `CGO:103 LJ:60 FORNEC:251011 (E)`
  - SAÍDA: `Entrada de mercadoria — Fornecedor 251011, Loja 60`
- Gera dashboard mensal com evolução por categoria

### Função 3 — Gerador de Etiquetas de Colaboradores (RH)
- Lê a planilha de colaboradores ativos (arquivo `.xls` formato XML)
- A planilha tem 282 colaboradores com 2 colunas: Matrícula e Nome completo
- O usuário digita o nome → o sistema localiza → gera a etiqueta
- **Regra fixa do nome:** sempre primeira palavra + última palavra do nome completo
  - `ADNA CAROLINE CASTRO DA SILVA` → `ADNA SILVA`
  - `ADRIANA MARIA DE SOUZA DIAS` → `ADRIANA DIAS`
  - Conectivos como DA, DE, DOS são sempre ignorados
- Formato da etiqueta (baseado em foto real):
  - Linha 1: Matrícula (ex: `6966420`)
  - Linha 2: Primeiro nome + Último sobrenome em negrito (ex: `REBECA SILVA`)
  - Tamanho aproximado: 7cm x 2,5cm
- Dois modos: imprimir direto OU baixar como PNG/PDF

---

## Stack Tecnológica

```
Linguagem:     Python
IA Local:      Mistral (via Ollama) — já instalado na máquina
Interface:     tkinter (janela do sistema)
Planilhas:     pandas + openpyxl + xlrd
Gráficos:      plotly
Etiquetas:     reportlab + Pillow
Empacotamento: PyInstaller (.exe para Windows)
```

---

## Estrutura de Pastas

```
stockguard/
├── dados/
│   ├── estoque.xlsx          # planilha de produtos (Função 1)
│   ├── despesas.xlsx         # planilha de contas (Função 2)
│   └── colaboradores.xls     # planilha de RH (Função 3)
├── relatorios/
│   ├── ruptura_YYYY-MM.html  # resultado Função 1
│   └── despesas_YYYY-MM.html # resultado Função 2
├── etiquetas/
│   └── MATRICULA_NOME.pdf    # etiquetas geradas (Função 3)
├── funcao1_ruptura.py
├── funcao2_despesas.py
├── funcao3_etiquetas.py
├── main.py                   # arquivo principal — abre o sistema
├── requirements.txt
└── CLAUDE.md                 # este arquivo
```

---

## Como o Mistral é usado (Função 2)

```python
import ollama

resposta = ollama.chat(model="mistral", messages=[{
    "role": "user",
    "content": "Traduza esse lançamento financeiro para linguagem clara: CGO:103 LJ:60 FORNEC:251011 (E)"
}])
# Retorna: "Entrada de mercadoria — Fornecedor 251011, Loja 60"
```

O Ollama roda em background na máquina. O Python só chama via biblioteca `ollama`.
Não precisa de internet. Não precisa de chave. Funciona offline.

---

## Entrega Final

O sistema é empacotado com **PyInstaller** em um único `.exe` para Windows.
O gestor da loja recebe o arquivo e clica duas vezes para abrir — sem instalar Python.

O Ollama e o Mistral precisam estar instalados separadamente na máquina do gestor (feito uma vez só).

---

## Dados das Planilhas Reais

### Planilha de Estoque (Função 1)
- 11.114 produtos ativos
- Colunas principais: `Código`, `Nome`, `Estoque`, `Estoque Indisponível`,
  `Dias sem venda`, `Última venda`, `Ranking de Vendas`, `Classe de Produto Raiz`,
  `Setor`, `Fornecedor`, `Ativo`, `Peso Variável`
- Produtos de peso variável (FLV) têm estoque em kg — precisam de tratamento especial

### Planilha de Despesas (Função 2)
- 46.959 lançamentos — Janeiro a Abril/2026
- Colunas principais: `Conta Contabil Descricao`, `Gerencial Descricao`,
  `Mês`, `Soma Valor`, `Texto`, `Dia Lancamento`
- Total por mês: Jan R$17,4M / Fev R$18,3M / Mar R$19,3M / Abr R$32,5M (anomalia)
- Maiores categorias: CMV, Salários, Aluguel, Energia & Água, Comissão Cartões

### Planilha de Colaboradores (Função 3)
- 282 colaboradores ativos
- Arquivo `.xls` no formato XML (não binário) — usar `xml` ou `re` para leitura,
  pois `xlrd` não suporta esse formato
- Colunas: `Matrícula` (número) e `Nome` (nome completo com todos os sobrenomes)

---

## Decisões Técnicas Tomadas

| Decisão | Escolha | Motivo |
|---|---|---|
| IA | Mistral local via Ollama | Gratuito, offline, sem chave de API |
| Interface | tkinter | Já vem com Python, sem dependência extra |
| Gráficos | plotly | Interativo, exporta HTML |
| Etiquetas | reportlab + Pillow | PDF e PNG de alta qualidade |
| Entrega | PyInstaller .exe | Gestor não precisa instalar Python |
| Versionamento | GitHub | Código sem dados sensíveis (.gitignore nas planilhas) |

---

## O que NÃO está implementado ainda (MVP)

- Previsão de vendas com ML (aguarda histórico temporal)
- API web com FastAPI
- Dashboard React
- Integração direta com o sistema da empresa
- Código de balança (PLU) — dado não disponível na planilha atual

---

## Comparação com projeto existente na empresa

A empresa já tem um sistema de monitoramento de **vencimento de produtos**.
O StockGuard é **complementar** — monitora ruptura de estoque, não vencimento.
São dois problemas diferentes que podem ser unidos num painel único no futuro.

---

## Status Atual

- [x] Planejamento completo das 3 funções
- [x] Análise das planilhas reais
- [x] Groq (mixtral-8x7b-32768) instalado e testado (substituiu Ollama/Mistral)
- [x] Código da Função 1 — `funcao1_ruptura.py`
  - Filtra produtos de uso interno via Groq (cache em dados/cache_classificacao.json)
  - Dashboard HTML com 2 abas: Classificação de Risco + Análise Estratégica (ABC, Encalhados, Fornecedor, Setor, Estrelas/Problemas)
- [x] Código da Função 2 — `funcao2_despesas.py`
  - Tradução de lançamentos via Groq (cache em dados/cache_traducoes.json)
  - Dashboard HTML mensal com detecção de anomalias
- [x] Código da Função 3 — `funcao3_etiquetas.py`
  - Etiqueta 4,5cm × 1,1cm com matrícula, linha separadora e nome em negrito
  - Geração de folha A4 (4 colunas × 24 linhas = 96 etiquetas/página)
- [x] Interface gráfica (tkinter) — `main.py`
  - Tema escuro completo (#1A3A5C), splash screen animado
  - Visualização dos dashboards HTML dentro do app via tkinterweb
  - Seleção múltipla de colaboradores (Ctrl+clique), preview de etiqueta em tempo real
- [x] `rodar.bat` — atalho para abrir o sistema
- [ ] Empacotamento (.exe) com PyInstaller
