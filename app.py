
import os
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime, date
import pathlib, time

APP_DIR = pathlib.Path(__file__).parent
UPLOAD_FOLDER = APP_DIR / "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXT = {"png", "jpg", "jpeg", "pdf"}
DB_HOST = "127.0.0.1"
DB_USER = "root"
DB_PASS = ""   
DB_NAME = "farmacia_db"
DB_PORT = 3406

SECRET_KEY = os.environ.get("SECRET_KEY") or "troque_essa_chave_para_producao"

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)


def obter_conexao():
    return mysql.connector.connect(
        host=DB_HOST, user=DB_USER, password=DB_PASS, database=DB_NAME, port=DB_PORT
    )

def esta_logado():
    return "usuario_id" in session

def exige_login():
    if not esta_logado():
        flash("Faça login para acessar esta página", "erro")
        return redirect(url_for("login"))

def tem_papel(papeis):
    return session.get("usuario_papel") in papeis

def salvar_log(usuario_id, acao, detalhe=""):
    con = obter_conexao()
    cur = con.cursor()
    cur.execute("INSERT INTO log (usuario_id, acao, detalhe) VALUES (%s,%s,%s)",
                (usuario_id, acao, detalhe))
    con.commit()
    con.close()

def permitido_arquivo(filename):
    return "." in filename and filename.rsplit(".",1)[1].lower() in ALLOWED_EXT

def dias_para_vencer(validade_date):
    if not validade_date:
        return None
    hoje = date.today()
    return (validade_date - hoje).days


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    if not esta_logado():
        return redirect(url_for("login"))
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

@app.route("/registrar", methods=["GET","POST"])
def registrar():
    if request.method == "POST":
        username = request.form.get("username","").strip()
        nome = request.form.get("nome","").strip()
        senha = request.form.get("senha","").strip()
        papel = request.form.get("papel","atendente")
        if not username or not senha or not nome:
            return render_template("registrar.html", erro="Preencha todos os campos")
        con = obter_conexao(); cur = con.cursor(dictionary=True)
        cur.execute("SELECT id FROM usuario WHERE username=%s", (username,))
        if cur.fetchone():
            con.close()
            return render_template("registrar.html", erro="Nome de usuário já existe")
        senha_hash = generate_password_hash(senha)
        cur.execute("INSERT INTO usuario (username, nome, senha, papel) VALUES (%s,%s,%s,%s)",
                    (username, nome, senha_hash, papel))
        con.commit(); con.close()
        flash("Conta criada com sucesso. Faça login.", "sucesso")
        return redirect(url_for("login"))
    return render_template("registrar.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username","").strip()
        senha = request.form.get("senha","").strip()
        con = obter_conexao(); cur = con.cursor(dictionary=True)
        cur.execute("SELECT * FROM usuario WHERE username=%s", (username,))
        usuario = cur.fetchone()
        con.close()
        if not usuario or not check_password_hash(usuario["senha"], senha):
            return render_template("login.html", erro="Usuário ou senha inválidos")
        session["usuario_id"] = usuario["id"]
        session["usuario_nome"] = usuario["nome"]
        session["usuario_papel"] = usuario["papel"]
        salvar_log(usuario["id"], "login", f"{usuario['username']} logou")
        flash(f"Bem-vindo(a), {usuario['nome']}", "sucesso")
        return redirect(url_for("dashboard"))
    return render_template("login.html")

@app.route("/logout")
def logout():
    uid = session.get("usuario_id")
    if uid:
        salvar_log(uid, "logout", f"{session.get('usuario_nome')} saiu")
    session.clear()
    flash("Você saiu da conta.", "info")
    return redirect(url_for("login"))

@app.route("/dashboard")
def dashboard():
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)

    cur.execute("SELECT l.*, p.nome as produto_nome FROM lote l JOIN produto p ON l.produto_id=p.id WHERE l.quantidade <= 5")
    criticos = cur.fetchall()

    cur.execute("SELECT l.*, p.nome as produto_nome FROM lote l JOIN produto p ON l.produto_id=p.id WHERE l.validade IS NOT NULL")
    proximos = []
    for l in cur.fetchall():
        if l["validade"]:
            dias = (l["validade"] - date.today()).days
            if dias <= 30:
                proximos.append({**l, "dias": dias})

    cur.execute("SELECT COUNT(*) as cnt FROM venda WHERE DATE(data)=CURDATE()")
    vendas_hoje = cur.fetchone()["cnt"]

    cur.execute("""SELECT COUNT(DISTINCT v.id) as cnt FROM venda v
                   JOIN receita r ON v.receita_id=r.id
                   WHERE v.status='confirmada' AND MONTH(v.data)=MONTH(CURDATE()) AND YEAR(v.data)=YEAR(CURDATE())""")
    vendas_controladas_mes = cur.fetchone()["cnt"]
    con.close()
    return render_template("dashboard.html", criticos=criticos, proximos=proximos,
                           vendas_hoje=vendas_hoje, vendas_controladas_mes=vendas_controladas_mes)


@app.route("/produtos")
def produtos():
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("SELECT * FROM produto ORDER BY nome")
    produtos = cur.fetchall()
    con.close()
    return render_template("products.html", produtos=produtos)

@app.route("/produto/novo", methods=["GET","POST"])
def produto_novo():
    if not esta_logado(): return redirect(url_for("login"))
    if request.method == "POST":
        nome = request.form.get("nome","").strip()
        dosagem = request.form.get("dosagem","").strip()
        categoria = request.form.get("categoria","").strip()
        tipo = request.form.get("tipo","comum")
        if not nome:
            return render_template("product_form.html", erro="Nome obrigatório")
        con = obter_conexao(); cur = con.cursor()
        cur.execute("INSERT INTO produto (nome,dosagem,categoria,tipo) VALUES (%s,%s,%s,%s)",
                    (nome,dosagem,categoria,tipo))
        con.commit()
        con.close()
        salvar_log(session["usuario_id"], "criar_produto", nome)
        flash("Produto criado", "sucesso")
        return redirect(url_for("produtos"))
    return render_template("product_form.html")

@app.route("/produto/editar/<int:pid>", methods=["GET","POST"])
def produto_editar(pid):
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    if request.method == "POST":
        nome = request.form.get("nome","").strip()
        dosagem = request.form.get("dosagem","").strip()
        categoria = request.form.get("categoria","").strip()
        tipo = request.form.get("tipo","comum")
        if not nome:
            return render_template("product_form.html", erro="Nome obrigatório")
        cur.execute("UPDATE produto SET nome=%s,dosagem=%s,categoria=%s,tipo=%s WHERE id=%s",
                    (nome,dosagem,categoria,tipo,pid))
        con.commit(); con.close()
        salvar_log(session["usuario_id"], "editar_produto", f"id:{pid}")
        flash("Produto atualizado", "sucesso")
        return redirect(url_for("produtos"))
    cur.execute("SELECT * FROM produto WHERE id=%s", (pid,))
    produto = cur.fetchone()
    con.close()
    if not produto:
        flash("Produto não encontrado", "erro"); return redirect(url_for("produtos"))
    return render_template("product_form.html", produto=produto)

@app.route("/produto/excluir/<int:pid>")
def produto_excluir(pid):
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor()
    cur.execute("DELETE FROM produto WHERE id=%s", (pid,))
    con.commit(); con.close()
    salvar_log(session["usuario_id"], "excluir_produto", f"id:{pid}")
    flash("Produto removido", "info")
    return redirect(url_for("produtos"))

@app.route("/fornecedores")
def fornecedores():
    con = obter_conexao()
    cur = con.cursor(dictionary=True)
    cur.execute("SELECT * FROM fornecedor ORDER BY nome")
    lista = cur.fetchall()
    con.close()
    return render_template("fornecedores.html", fornecedores=lista)


@app.route("/fornecedores/novo", methods=["GET", "POST"])
def fornecedor_novo():
    if request.method == "POST":
        # campos do seu DB atual: nome, contato
        nome = request.form.get("nome","").strip()
        contato = request.form.get("contato","").strip()
        if not nome:
            flash("Nome do fornecedor obrigatório", "erro")
            return render_template("fornecedor_form.html", fornecedor=None)

        con = obter_conexao(); cur = con.cursor()
        cur.execute("INSERT INTO fornecedor (nome, contato) VALUES (%s, %s)", (nome, contato))
        con.commit(); con.close()
        flash("Fornecedor criado", "sucesso")
        return redirect(url_for("fornecedores"))

    # GET
    return render_template("fornecedor_form.html", fornecedor=None)


@app.route("/fornecedores/salvar", methods=["POST"])
def fornecedores_salvar():

    fid = request.form.get("id")
    nome = request.form.get("nome","").strip()
    contato = request.form.get("contato","").strip()

    if not nome:
        flash("Nome do fornecedor obrigatório", "erro")
        return redirect(url_for("fornecedores"))

    con = obter_conexao(); cur = con.cursor()
    if fid:
        cur.execute("UPDATE fornecedor SET nome=%s, contato=%s WHERE id=%s", (nome, contato, fid))
        flash("Fornecedor atualizado", "sucesso")
    else:
        cur.execute("INSERT INTO fornecedor (nome, contato) VALUES (%s, %s)", (nome, contato))
        flash("Fornecedor criado", "sucesso")
    con.commit(); con.close()
    return redirect(url_for("fornecedores"))


@app.route("/fornecedores/editar/<int:fid>", methods=["GET"])
def fornecedor_editar(fid):
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("SELECT * FROM fornecedor WHERE id=%s", (fid,))
    f = cur.fetchone(); con.close()
    if not f:
        flash("Fornecedor não encontrado", "erro")
        return redirect(url_for("fornecedores"))
    return render_template("fornecedor_form.html", fornecedor=f)


@app.route("/fornecedores/excluir/<int:fid>", methods=["GET"])
def fornecedor_excluir(fid):
    con = obter_conexao(); cur = con.cursor()
    cur.execute("DELETE FROM fornecedor WHERE id=%s", (fid,))
    con.commit(); con.close()
    flash("Fornecedor removido", "info")
    return redirect(url_for("fornecedores"))    

@app.route("/lotes")
def lotes():
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("""SELECT l.*, p.nome as produto_nome, f.nome as fornecedor_nome
                   FROM lote l
                   JOIN produto p ON l.produto_id=p.id
                   LEFT JOIN fornecedor f ON l.fornecedor_id=f.id
                   ORDER BY l.validade""")
    dados = cur.fetchall(); con.close()
    return render_template("lots.html", lotes=dados)

@app.route("/lote/novo", methods=["GET","POST"])
def lote_novo():
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("SELECT id, nome FROM produto ORDER BY nome"); produtos = cur.fetchall()
    cur.execute("SELECT id, nome FROM fornecedor ORDER BY nome"); fornecedores = cur.fetchall()
    if request.method == "POST":
        produto_id = int(request.form.get("produto_id"))
        lote = request.form.get("lote","").strip()
        validade = request.form.get("validade","").strip()
        quantidade = int(request.form.get("quantidade") or 0)
        fornecedor_id = request.form.get("fornecedor_id") or None
        validade_sql = None
        if validade:
            validade_sql = datetime.strptime(validade, "%Y-%m-%d").date()
        cur2 = con.cursor()
        cur2.execute("""INSERT INTO lote (produto_id,lote,validade,quantidade,fornecedor_id)
                        VALUES (%s,%s,%s,%s,%s)""",(produto_id,lote,validade_sql,quantidade,fornecedor_id))
        con.commit(); con.close()
        salvar_log(session["usuario_id"], "criar_lote", f"produto:{produto_id} lote:{lote}")
        flash("Lote criado", "sucesso")
        return redirect(url_for("lotes"))
    con.close()
    return render_template("lot_form.html", produtos=produtos, fornecedores=fornecedores)

@app.route("/lote/excluir/<int:lid>")
def lote_excluir(lid):
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor()
    cur.execute("DELETE FROM lote WHERE id=%s", (lid,)); con.commit(); con.close()
    salvar_log(session["usuario_id"], "excluir_lote", f"id:{lid}")
    flash("Lote removido", "info")
    return redirect(url_for("lotes"))


@app.route("/clientes")
def clientes():
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("SELECT * FROM cliente ORDER BY nome"); dados = cur.fetchall(); con.close()
    return render_template("clientes.html", clientes=dados)

@app.route("/cliente/novo", methods=["GET","POST"])
def cliente_novo():
    if not esta_logado(): return redirect(url_for("login"))
    if request.method == "POST":
        nome = request.form.get("nome","").strip(); documento = request.form.get("documento","").strip()
        telefone = request.form.get("telefone","").strip()
        con = obter_conexao(); cur = con.cursor(); cur.execute("INSERT INTO cliente (nome,documento,telefone) VALUES (%s,%s,%s)",
                                                              (nome,documento,telefone)); con.commit(); con.close()
        flash("Cliente criado", "sucesso"); return redirect(url_for("clientes"))
    return render_template("cliente_form.html")

@app.route("/medicos")
def medicos():
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("SELECT * FROM medico ORDER BY nome"); dados = cur.fetchall(); con.close()
    return render_template("medicos.html", medicos=dados)

@app.route("/medico/novo", methods=["GET","POST"])
def medico_novo():
    if not esta_logado(): return redirect(url_for("login"))
    if request.method == "POST":
        nome = request.form.get("nome","").strip(); crm = request.form.get("crm","").strip()
        con = obter_conexao(); cur = con.cursor(); cur.execute("INSERT INTO medico (nome,crm) VALUES (%s,%s)", (nome,crm)); con.commit(); con.close()
        flash("Médico criado", "sucesso"); return redirect(url_for("medicos"))
    return render_template("medico_form.html")


@app.route("/receitas", methods=["GET","POST"])
def receitas():
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("SELECT id, nome FROM cliente ORDER BY nome"); clientes = cur.fetchall()
    cur.execute("SELECT id, nome FROM medico ORDER BY nome"); medicos = cur.fetchall()
    if request.method == "POST":
        cliente_id = request.form.get("cliente_id") or None
        medico_id = request.form.get("medico_id") or None
        data_presc = request.form.get("data_prescricao") or None
        arquivo = request.files.get("arquivo")
        if not arquivo or arquivo.filename=="":
            return render_template("receitas.html", clientes=clientes, medicos=medicos, erro="Arquivo obrigatório")
        if not permitido_arquivo(arquivo.filename):
            return render_template("receitas.html", clientes=clientes, medicos=medicos, erro="Tipo de arquivo não permitido")
        fname = secure_filename(f"{int(time.time())}_{arquivo.filename}")
        arquivo.save(os.path.join(app.config["UPLOAD_FOLDER"], fname))
        data_sql = None
        if data_presc:
            data_sql = datetime.strptime(data_presc, "%Y-%m-%d").date()
        cur2 = con.cursor()
        cur2.execute("INSERT INTO receita (cliente_id,medico_id,arquivo,data_prescricao) VALUES (%s,%s,%s,%s)",
                     (cliente_id, medico_id, fname, data_sql))
        con.commit(); con.close()
        salvar_log(session["usuario_id"], "upload_receita", f"arquivo:{fname}")
        flash("Receita enviada (aguarda validação)", "sucesso")
        return redirect(url_for("receitas"))

    con.close()

    con2 = obter_conexao(); cur3 = con2.cursor(dictionary=True)
    cur3.execute("""SELECT r.*, c.nome as cliente_nome, m.nome as medico_nome, u.nome as validador_nome
                    FROM receita r
                    LEFT JOIN cliente c ON r.cliente_id=c.id
                    LEFT JOIN medico m ON r.medico_id=m.id
                    LEFT JOIN usuario u ON r.validada_por=u.id
                    ORDER BY r.criado_em DESC""")
    recs = cur3.fetchall(); con2.close()
    return render_template("receitas.html", clientes=clientes, medicos=medicos, recs=recs)

@app.route("/receita/validar/<int:rid>")
def receita_validar(rid):
    if not esta_logado(): return redirect(url_for("login"))

    if not tem_papel(["farmaceutico","gerente"]):
        flash("Apenas farmacêutico/gerente pode validar receitas", "erro"); return redirect(url_for("receitas"))
    con = obter_conexao(); cur = con.cursor()
    cur.execute("UPDATE receita SET validada=1, validada_por=%s WHERE id=%s", (session["usuario_id"], rid))
    con.commit(); con.close()
    salvar_log(session["usuario_id"], "validar_receita", f"id:{rid}")
    flash("Receita validada", "sucesso")
    return redirect(url_for("receitas"))

@app.route("/venda/novo", methods=["GET","POST"])
def venda_nova():
    if not esta_logado(): return redirect(url_for("login"))
    if session.get("usuario_papel") not in ["atendente","gerente"]:
        flash("Apenas atendente/gerente pode iniciar venda", "erro"); return redirect(url_for("dashboard"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("SELECT id,nome FROM cliente ORDER BY nome"); clientes = cur.fetchall()
    cur.execute("SELECT id,nome FROM produto ORDER BY nome"); produtos = cur.fetchall()
    cur.execute("""SELECT l.id, l.lote, l.quantidade, p.nome as produto_nome, p.id as produto_id
                   FROM lote l JOIN produto p ON l.produto_id=p.id WHERE l.quantidade > 0""")
    lotes = cur.fetchall()
    cur.execute("SELECT id, arquivo FROM receita WHERE validada=1"); receitas_validas = cur.fetchall()
    if request.method == "POST":
        cliente_id = request.form.get("cliente_id") or None
        produto_id = int(request.form.get("produto_id"))
        lote_id = int(request.form.get("lote_id"))
        quantidade = int(request.form.get("quantidade") or 1)
        receita_id = request.form.get("receita_id") or None
        cur.execute("SELECT tipo FROM produto WHERE id=%s", (produto_id,))
        tipo = cur.fetchone()["tipo"]
        if tipo == "controlado":
            if not receita_id:
                con.close()
                flash("Medicamento controlado exige receita validada", "erro")
                return redirect(url_for("venda_nova"))
            cur.execute("SELECT validada FROM receita WHERE id=%s", (receita_id,))
            rr = cur.fetchone()
            if not rr or not rr["validada"]:
                con.close()
                flash("Receita precisa estar validada", "erro")
                return redirect(url_for("venda_nova"))
        cur.execute("SELECT quantidade FROM lote WHERE id=%s", (lote_id,))
        qtd_disponivel = cur.fetchone()["quantidade"]
        if qtd_disponivel < quantidade:
            con.close()
            flash("Quantidade superior ao estoque do lote", "erro")
            return redirect(url_for("venda_nova"))
        cur.execute("INSERT INTO venda (cliente_id,atendente_id,total,status,receita_id) VALUES (%s,%s,%s,%s,%s)",
                    (cliente_id, session["usuario_id"], 0, "iniciada", receita_id))
        venda_id = cur.lastrowid
        preco_unit = 0.00
        cur.execute("INSERT INTO venda_item (venda_id,produto_id,lote_id,quantidade,preco_unitario) VALUES (%s,%s,%s,%s,%s)",
                    (venda_id, produto_id, lote_id, quantidade, preco_unit))
        con.commit(); con.close()
        salvar_log(session["usuario_id"], "iniciar_venda", f"venda:{venda_id}")
        flash("Venda iniciada. Aguarde confirmação farmacêutica.", "info")
        return redirect(url_for("venda_confirmar", vid=venda_id))
    con.close()
    return render_template("sale_start.html", clientes=clientes, produtos=produtos, lotes=lotes, receitas_validas=receitas_validas)

@app.route("/venda/confirmar/<int:vid>", methods=["GET","POST"])
def venda_confirmar(vid):
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("""SELECT v.*, c.nome as cliente_nome, u.nome as atendente_nome, r.id as receita_id
                   FROM venda v
                   LEFT JOIN cliente c ON v.cliente_id=c.id
                   LEFT JOIN usuario u ON v.atendente_id=u.id
                   LEFT JOIN receita r ON v.receita_id=r.id
                   WHERE v.id=%s""", (vid,))
    venda = cur.fetchone()
    cur.execute("SELECT vi.*, p.nome as produto_nome, l.lote as lote_nome FROM venda_item vi LEFT JOIN produto p ON vi.produto_id=p.id LEFT JOIN lote l ON vi.lote_id=l.id WHERE vi.venda_id=%s",(vid,))
    itens = cur.fetchall()
    if request.method == "POST":
        if session.get("usuario_papel") not in ["farmaceutico","gerente"]:
            con.close(); flash("Apenas farmacêutico/gerente pode confirmar venda", "erro"); return redirect(url_for("dashboard"))
        acao = request.form.get("acao")
        if acao == "confirmar":
            ok = True
            for it in itens:
                cur.execute("SELECT quantidade FROM lote WHERE id=%s", (it["lote_id"],))
                qtd = cur.fetchone()["quantidade"]
                if qtd < it["quantidade"]:
                    ok = False; break
            if not ok:
                con.close(); flash("Estoque insuficiente para confirmar", "erro"); return redirect(url_for("venda_confirmar", vid=vid))
            total = 0
            for it in itens:
                cur.execute("UPDATE lote SET quantidade = quantidade - %s WHERE id=%s", (it["quantidade"], it["lote_id"]))
                total += float(it["preco_unitario"] or 0) * it["quantidade"]
            cur.execute("UPDATE venda SET status='confirmada', farmac_id=%s, total=%s WHERE id=%s", (session["usuario_id"], total, vid))
            con.commit(); con.close()
            salvar_log(session["usuario_id"], "confirmar_venda", f"venda:{vid}")
            flash("Venda confirmada", "sucesso")
            return redirect(url_for("dashboard"))
        else:
            cur.execute("UPDATE venda SET status='cancelada' WHERE id=%s", (vid,))
            con.commit(); con.close()
            salvar_log(session["usuario_id"], "cancelar_venda", f"venda:{vid}")
            flash("Venda cancelada", "info")
            return redirect(url_for("dashboard"))
    con.close()
    return render_template("sale_confirm.html", venda=venda, itens=itens)

@app.route("/promocoes", methods=["GET","POST"])
def promocoes():
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("""SELECT l.*, p.nome as produto_nome, DATEDIFF(l.validade, CURDATE()) as dias
                   FROM lote l JOIN produto p ON l.produto_id=p.id
                   WHERE l.validade IS NOT NULL AND DATEDIFF(l.validade, CURDATE()) <= 30""")
    candidatos = cur.fetchall()
    if request.method == "POST":
        lote_id = int(request.form.get("lote_id"))
        motivo = request.form.get("motivo","").strip()
        cur.execute("INSERT INTO pedido_promocao (lote_id,solicitado_por,motivo) VALUES (%s,%s,%s)", (lote_id, session["usuario_id"], motivo))
        con.commit(); con.close()
        salvar_log(session["usuario_id"], "pedir_promocao", f"lote:{lote_id}")
        flash("Pedido de promoção enviado para gerência", "sucesso")
        return redirect(url_for("promocoes"))
    cur2 = con.cursor(dictionary=True)
    cur2.execute("""SELECT pp.*, l.lote as lote_nome, p.nome as produto_nome, u.nome as solicitante
                    FROM pedido_promocao pp
                    JOIN lote l ON pp.lote_id=l.id
                    JOIN produto p ON l.produto_id=p.id
                    LEFT JOIN usuario u ON pp.solicitado_por=u.id
                    ORDER BY pp.criado_em DESC""")
    pedidos = cur2.fetchall(); con.close()
    return render_template("promotions.html", candidatos=candidatos, pedidos=pedidos)

@app.route("/promocao/decidir/<int:pid>/<acao>")
def promocao_decidir(pid, acao):
    if not esta_logado(): return redirect(url_for("login"))
    if not tem_papel(["gerente"]):
        flash("Apenas gerente pode decidir promoções", "erro"); return redirect(url_for("promocoes"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    if acao == "aprovar":
 
        cur.execute("SELECT lote_id FROM pedido_promocao WHERE id=%s", (pid,))
        lote_id = cur.fetchone()["lote_id"]
        cur.execute("UPDATE pedido_promocao SET status='aprovado' WHERE id=%s", (pid,))
        cur.execute("UPDATE lote SET promocao=1 WHERE id=%s", (lote_id,))
        con.commit()
        salvar_log(session["usuario_id"], "aprovar_promocao", f"id:{pid}")
    else:
        cur.execute("UPDATE pedido_promocao SET status='rejeitado' WHERE id=%s", (pid,))
        con.commit()
        salvar_log(session["usuario_id"], "rejeitar_promocao", f"id:{pid}")
    con.close()
    flash("Decisão registrada", "info")
    return redirect(url_for("promocoes"))


@app.route("/relatorios")
def relatorios():
    if not esta_logado(): return redirect(url_for("login"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)

    cur.execute("""SELECT l.id, p.nome as produto_nome, l.lote, l.validade, l.quantidade
                   FROM lote l JOIN produto p ON l.produto_id=p.id
                   ORDER BY l.validade ASC""")
    estoque = cur.fetchall()

    cur.execute("""SELECT p.nome as produto_nome, SUM(vi.quantidade) as total_vendido
                   FROM venda_item vi JOIN produto p ON vi.produto_id=p.id
                   JOIN venda v ON vi.venda_id=v.id
                   WHERE v.status='confirmada'
                   GROUP BY p.nome ORDER BY total_vendido DESC""")
    vendas_por_produto = cur.fetchall()

    cur.execute("""SELECT v.id, v.data, v.total, r.id as receita_id, c.nome as cliente
                   FROM venda v JOIN receita r ON v.receita_id=r.id
                   LEFT JOIN cliente c ON v.cliente_id=c.id
                   WHERE v.status='confirmada' AND r.id IS NOT NULL
                   ORDER BY v.data DESC""")
    vendas_controladas = cur.fetchall()
    con.close()
    return render_template("reports.html", estoque=estoque, vendas_por_produto=vendas_por_produto,
                           vendas_controladas=vendas_controladas)


@app.route("/logs")
def logs():
    if not esta_logado(): return redirect(url_for("login"))
    if not tem_papel(["gerente"]):
        flash("Apenas gerente pode ver logs", "erro"); return redirect(url_for("dashboard"))
    con = obter_conexao(); cur = con.cursor(dictionary=True)
    cur.execute("""SELECT l.*, u.nome as usuario_nome FROM log l LEFT JOIN usuario u ON l.usuario_id=u.id ORDER BY l.criado_em DESC""")
    linhas = cur.fetchall(); con.close()
    return render_template("logs.html", logs=linhas)


if __name__ == "__main__":
    app.run(debug=True)
