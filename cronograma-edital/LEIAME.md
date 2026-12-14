# Cronograma de inscrição (página com login)

Página web para o time marcar as tarefas do cronograma do edital Finep SUS e deixar observações.
Quem acessa não precisa de conta no Claude: entra com usuário e senha criados por você.

- `index.html`: a página.
- `server.py`: servidor mínimo em Python (só biblioteca padrão), com login, sessões e gravação em `data/state.json`.
- `tasks.json`: as 21 tarefas iniciais (lidas só na primeira execução).
- `add_user.py`: cria usuário ou troca senha. Senhas guardadas só como hash PBKDF2.

## Publicar no servidor (Docker + Caddy)

```bash
# 1. Copie a pasta para o servidor e entre nela
mkdir -p data && sudo chown 1000:1000 data
docker compose up -d --build

# 2. Crie um usuário por pessoa (a senha é pedida no terminal)
docker compose exec cronograma python3 add_user.py vitor "Vitor Santana"
docker compose exec cronograma python3 add_user.py ludmila "Ludmila Blamires"
docker compose exec cronograma python3 add_user.py ozasco "Ozasco Peron"
docker compose exec cronograma python3 add_user.py waldemar "Dr. Waldemar"

# 3. Aponte o Caddy para a porta 5318 do host (ver Caddyfile.exemplo) e recarregue
sudo systemctl reload caddy   # ou: docker exec <caddy> caddy reload --config /etc/caddy/Caddyfile
```

Na vps3 o container escuta em `127.0.0.1:5318` (a 8090 do host já é usada por outro serviço) e a página fica em https://crescersaudavel.vsantana.com.br/cronograma/.

O Caddy cuida do HTTPS. O cookie de sessão só funciona em HTTPS; para testar no próprio computador sem HTTPS, rode com `COOKIE_SECURE=0`.

## Testar localmente

```bash
COOKIE_SECURE=0 DATA_DIR=./data python3 add_user.py vitor "Vitor Santana"
COOKIE_SECURE=0 DATA_DIR=./data python3 server.py
# abra http://localhost:8090
```

## Como funciona

- Cada pessoa entra com o próprio usuário; a página mostra quem marcou cada tarefa e quem escreveu cada observação.
- Só quem escreveu uma observação pode apagá-la.
- Clicar no título de uma tarefa mostra o objetivo, o que fazer e quando ela está pronta. Esse texto vem de `data/detalhes.json`, que fica fora do git e é lido a cada carregamento: para mudar, edite o arquivo, sem reiniciar. Formato: `{"t01": {"objetivo": "...", "passos": ["..."], "pronto": "...", "atencao": "..."}}` (todos os campos são opcionais). Sem o arquivo, a página funciona como antes.
- A página recarrega os dados a cada minuto.
- Backup: copie `data/state.json`. Para recomeçar do zero, apague esse arquivo.
- Para mudar tarefas depois de começar, edite `data/state.json` com o serviço parado.
- 8 senhas erradas seguidas bloqueiam aquele usuário naquele IP por 10 minutos.
- Sessões ficam na memória: ao reiniciar o serviço, todos precisam entrar de novo.
