window.onload = function() {
    const hoje = new Date();
    const passado = new Date();
    passado.setDate(hoje.getDate() - 30); 

    const inputFim = document.getElementById('conf-fim');
    const inputInicio = document.getElementById('conf-inicio');

    if(inputFim) inputFim.value = hoje.toISOString().split('T')[0];
    if(inputInicio) inputInicio.value = passado.toISOString().split('T')[0];
    
    const user = localStorage.getItem('usuario_email');
    if (user) document.getElementById('display-email').innerText = user;

    atualizarPlaceholder();
}

let intervaloProgresso = null; // Variável para guardar o timer

function aplicarMascara(input) {
    const tipo = document.getElementById('tipo-busca').value;
    let valor = input.value.replace(/\D/g, "");

    if (tipo === 'nome') return;

    if (tipo === 'cpf') {
        if (valor.length > 11) valor = valor.slice(0, 11);
        valor = valor.replace(/(\d{3})(\d)/, "$1.$2");
        valor = valor.replace(/(\d{3})(\d)/, "$1.$2");
        valor = valor.replace(/(\d{3})(\d{1,2})$/, "$1-$2");
    } 
    else if (tipo === 'cnpj') {
        if (valor.length > 14) valor = valor.slice(0, 14);
        valor = valor.replace(/^(\d{2})(\d)/, "$1.$2");
        valor = valor.replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3");
        valor = valor.replace(/\.(\d{3})(\d)/, ".$1/$2");
        valor = valor.replace(/(\d{4})(\d)/, "$1-$2");
    }
    input.value = valor;
}

function atualizarPlaceholder() {
    const tipo = document.getElementById('tipo-busca').value;
    const campo = document.getElementById('conf-texto');
    campo.value = "";
    if(tipo === 'cnpj') campo.placeholder = 'Digite apenas números...';
    else if (tipo === 'cpf') campo.placeholder = 'Digite apenas números...';
    else campo.placeholder = 'Ex: João Silva ou Nota Fiscal';
}

function trocarAba(abaId) {
    document.querySelectorAll('.tab-content').forEach(el => el.classList.add('hidden'));
    document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
    document.getElementById('tab-' + abaId).classList.remove('hidden');
    const btnIndex = abaId === 'dashboard' ? 0 : 1;
    document.querySelectorAll('.nav-item')[btnIndex].classList.add('active');
}

async function fazerLogin() {
    const email = document.getElementById('email').value;
    const senha = document.getElementById('senha').value;
    const btn = document.querySelector('.btn-primary');
    
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Conectando...';
    btn.disabled = true;

    try {
        const response = await fetch('/api/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password: senha })
        });
        const data = await response.json();
        if (data.success) {
            localStorage.setItem('usuario_email', email);
            document.getElementById('view-login').classList.add('hidden');
            document.getElementById('view-app').classList.remove('hidden');
            document.getElementById('display-email').innerText = email;
        } else {
            alert('Erro: ' + data.error);
        }
    } catch (e) { alert('Erro de conexão.'); } 
    finally { btn.innerHTML = 'Acessar Painel <i class="fa-solid fa-arrow-right"></i>'; btn.disabled = false; }
}

async function executarRobo() {
    const imap = document.getElementById('conf-imap').value;
    const texto = document.getElementById('conf-texto').value;
    const inicio = document.getElementById('conf-inicio').value;
    const fim = document.getElementById('conf-fim').value;

    if(!inicio || !fim) { alert("Datas inválidas."); trocarAba('config'); return; }

    // UI Updates
    document.getElementById('btn-run').disabled = true;
    document.getElementById('btn-zip').disabled = true;
    document.getElementById('area-progresso').classList.remove('hidden');
    document.getElementById('lista-resultados').innerHTML = '';

    try {
        // 1. Manda iniciar (resposta imediata)
        const response = await fetch('/api/executar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                imap_server: imap, termo_busca: texto, data_inicio: inicio, data_fim: fim
            })
        });

        const result = await response.json();

        if (result.success) {
            // 2. Se iniciou, começa a monitorar
            intervaloProgresso = setInterval(monitorarProgresso, 1000);
        } else {
            alert('Erro: ' + result.error);
            document.getElementById('btn-run').disabled = false;
        }
    } catch (e) {
        console.error(e);
        alert('Erro ao iniciar processo.');
        document.getElementById('btn-run').disabled = false;
    }
}

async function monitorarProgresso() {
    try {
        const response = await fetch('/api/progresso');
        const dados = await response.json();

        const msg = document.getElementById('msg-progresso');
        const barFill = document.getElementById('bar-fill');
        const pctLabel = document.getElementById('pct-progresso');

        // Calcula porcentagem
        let porcentagem = 0;
        if (dados.total > 0) {
            porcentagem = Math.round((dados.atual / dados.total) * 100);
        }

        // Atualiza tela
        msg.innerText = dados.mensagem;
        barFill.style.width = porcentagem + '%';
        pctLabel.innerText = porcentagem + '%';

        // Verifica se acabou
        if (!dados.rodando) {
            clearInterval(intervaloProgresso);
            finalizarProcesso(dados);
        }
    } catch (e) {
        console.error("Erro no poll", e);
    }
}

function finalizarProcesso(dados) {
    document.getElementById('btn-run').disabled = false;
    
    if (dados.erro) {
        alert('Ocorreu um erro: ' + dados.erro);
        return;
    }

    const tbody = document.getElementById('lista-resultados');
    const countText = document.getElementById('count-valid');
    
    countText.innerText = dados.resultados.length;
    document.getElementById('status-text').innerText = "Concluído";
    document.getElementById('status-text').style.color = "#10b981";

    if (dados.resultados.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-state">Nenhum resultado.</td></tr>';
    } else {
        document.getElementById('btn-zip').disabled = false;
        tbody.innerHTML = "";
        dados.resultados.forEach(item => {
            const row = `
                <tr>
                    <td>${item.data}</td>
                    <td title="${item.assunto}">${item.assunto}</td>
                    <td><i class="fa-regular fa-file-pdf"></i> ${item.arquivo}</td>
                    <td><span class="${item.classe}">${item.status}</span></td>
                    <td><a href="${item.link}" target="_blank" class="btn-download">Ver</a></td>
                </tr>`;
            tbody.innerHTML += row;
        });
    }
}

function baixarZipGeral() { window.location.href = "/api/baixar_zip"; }
function logout() { localStorage.removeItem('usuario_email'); window.location.reload(); }