import os
import imaplib
import email
from email.header import decode_header
import pdfplumber
import re
import time
import zipfile
import shutil
import threading
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, session, send_file

app = Flask(__name__)
app.secret_key = 'chave_segura_auditor_docs'

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'downloads')

if not os.path.exists(DOWNLOAD_FOLDER):
    os.makedirs(DOWNLOAD_FOLDER)

# --- VARIÁVEIS GLOBAIS DE PROGRESSO ---
# Armazena o estado atual para o Front-end consultar
estado_processo = {
    'rodando': False,
    'total': 0,
    'atual': 0,
    'mensagem': 'Parado',
    'resultados': [],
    'erro': None
}

# --- FUNÇÕES AUXILIARES ---

def limpar_pasta_downloads():
    for filename in os.listdir(DOWNLOAD_FOLDER):
        file_path = os.path.join(DOWNLOAD_FOLDER, filename)
        try:
            if os.path.isfile(file_path) or os.path.islink(file_path):
                os.unlink(file_path)
            elif os.path.isdir(file_path):
                shutil.rmtree(file_path)
        except Exception as e:
            print(f'Falha ao deletar {file_path}. Razão: {e}')

def limpar_nome(filename):
    decoded_list = decode_header(filename)
    filename = ""
    for decoded_bytes, charset in decoded_list:
        if charset:
            try: filename += decoded_bytes.decode(charset)
            except: filename += decoded_bytes.decode('utf-8', errors='ignore')
        elif isinstance(decoded_bytes, bytes):
            filename += decoded_bytes.decode('utf-8', errors='ignore')
        else:
            filename += str(decoded_bytes)
    filename = filename.replace("\r", "").replace("\n", "").strip()
    return re.sub(r'[<>:"/\\|?*]', "_", filename)

def validar_conteudo_pdf(filepath, texto_alvo):
    try:
        with pdfplumber.open(filepath) as pdf:
            for page in pdf.pages:
                texto = page.extract_text() or ""
                texto_limpo = texto.replace('.', '').replace('-', '').replace('/', '').lower()
                alvo_limpo = texto_alvo.replace('.', '').replace('-', '').replace('/', '').lower()
                if texto_alvo.lower() in texto.lower() or alvo_limpo in texto_limpo:
                    return True
    except:
        return False
    return False

# --- FUNÇÃO QUE RODA EM SEGUNDO PLANO ---
def worker_processamento(imap_server, email_user, email_pass, termo_busca, d_ini, d_fim):
    global estado_processo
    
    try:
        mail = imaplib.IMAP4_SSL(imap_server)
        mail.login(email_user, email_pass)
        mail.select("inbox")

        criterio = f'(SINCE {d_ini} BEFORE {d_fim})'
        estado_processo['mensagem'] = "Buscando lista de e-mails..."
        
        status, messages = mail.search(None, criterio)
        email_ids = messages[0].split()
        
        total_emails = len(email_ids)
        estado_processo['total'] = total_emails
        estado_processo['atual'] = 0
        
        if total_emails == 0:
            estado_processo['rodando'] = False
            estado_processo['mensagem'] = "Nenhum e-mail encontrado no período."
            return

        for index, num in enumerate(email_ids):
            # Atualiza progresso
            estado_processo['atual'] = index + 1
            estado_processo['mensagem'] = f"Processando {index+1} de {total_emails}..."
            
            try:
                _, data = mail.fetch(num, "(RFC822)")
                if not data or data[0] is None: continue

                msg = email.message_from_bytes(data[0][1])
                assunto = limpar_nome(msg.get("Subject", "Sem Assunto"))
                data_email = msg.get("Date")

                for part in msg.walk():
                    if part.get_content_disposition() == "attachment":
                        fname = part.get_filename()
                        if fname and fname.lower().endswith(".pdf"):
                            fname_limpo = limpar_nome(fname)
                            nome_final = f"{num.decode()}_{fname_limpo}"
                            caminho_salvar = os.path.join(DOWNLOAD_FOLDER, nome_final)

                            with open(caminho_salvar, "wb") as f:
                                f.write(part.get_payload(decode=True))

                            status_doc = "Ignorado"
                            classe_css = "badge-gray"
                            incluir = False

                            if termo_busca:
                                if validar_conteudo_pdf(caminho_salvar, termo_busca):
                                    status_doc = "VALIDADO"
                                    classe_css = "badge-green"
                                    incluir = True
                                else:
                                    os.remove(caminho_salvar)
                            else:
                                status_doc = "Baixado"
                                classe_css = "badge-blue"
                                incluir = True

                            if incluir:
                                estado_processo['resultados'].append({
                                    "data": data_email[:16],
                                    "assunto": assunto[:40] + "...",
                                    "arquivo": fname_limpo,
                                    "status": status_doc,
                                    "classe": classe_css,
                                    "link": f"/static/downloads/{nome_final}"
                                })
            except Exception as e:
                print(f"Erro no email {num}: {e}")
                continue

        mail.logout()
        estado_processo['mensagem'] = "Concluído"
        
    except Exception as e:
        estado_processo['erro'] = str(e)
    finally:
        estado_processo['rodando'] = False

# --- ROTAS ---

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    session['email'] = data.get('email')
    session['password'] = data.get('password')
    try:
        server = data.get('imap_server', 'imap.gmail.com')
        mail = imaplib.IMAP4_SSL(server)
        mail.login(session['email'], session['password'])
        mail.logout()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/executar', methods=['POST'])
def executar_bot():
    """Inicia a thread e retorna IMEDIATAMENTE para não travar o navegador."""
    if 'email' not in session:
        return jsonify({"success": False, "error": "Sessão expirada."})
    
    if estado_processo['rodando']:
        return jsonify({"success": False, "error": "Já existe um processo rodando."})

    limpar_pasta_downloads()
    
    # Reseta variaveis globais
    estado_processo['rodando'] = True
    estado_processo['total'] = 0
    estado_processo['atual'] = 0
    estado_processo['resultados'] = []
    estado_processo['erro'] = None
    estado_processo['mensagem'] = "Iniciando..."

    config = request.json
    imap_server = config.get('imap_server', 'imap.gmail.com')
    termo_busca = config.get('termo_busca', '').strip()
    
    # Prepara datas
    try:
        d_ini_obj = datetime.strptime(config.get('data_inicio'), "%Y-%m-%d")
        d_fim_obj = datetime.strptime(config.get('data_fim'), "%Y-%m-%d")
        d_fim_real = d_fim_obj + timedelta(days=1) # Correção IMAP
        
        d_ini = d_ini_obj.strftime("%d-%b-%Y")
        d_fim = d_fim_real.strftime("%d-%b-%Y")
    except:
        return jsonify({"success": False, "error": "Datas inválidas"})

    # Inicia Thread em Background
    thread = threading.Thread(target=worker_processamento, args=(
        imap_server, 
        session['email'], 
        session['password'], 
        termo_busca, 
        d_ini, 
        d_fim
    ))
    thread.start()

    return jsonify({"success": True, "message": "Processo iniciado em background"})

@app.route('/api/progresso', methods=['GET'])
def checar_progresso():
    """Rota que o frontend chama a cada 1 segundo."""
    return jsonify(estado_processo)

@app.route('/api/baixar_zip')
def baixar_zip():
    zip_filename = "documentos_auditados.zip"
    zip_path = os.path.join(DOWNLOAD_FOLDER, zip_filename)
    
    with zipfile.ZipFile(zip_path, 'w') as zipf:
        arquivos = 0
        for root, dirs, files in os.walk(DOWNLOAD_FOLDER):
            for file in files:
                if file != zip_filename:
                    zipf.write(os.path.join(root, file), file)
                    arquivos += 1
    
    if arquivos == 0:
        return "Nenhum arquivo encontrado.", 404

    return send_file(zip_path, as_attachment=True)

if __name__ == '__main__':
    app.run(debug=True, port=5000, threaded=True)