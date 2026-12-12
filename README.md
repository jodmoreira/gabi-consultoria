# Área de clientes · Ana Gabriela Consultoria Financeira

Clientes entram sem senha, enviam extratos (PDF, CSV, TXT, OFX, Excel) e veem para
onde vai o dinheiro. A consultora vê o painel de cada cliente.

Stack: Python 3.13, Flask, SQLAlchemy, PostgreSQL. Produção: um servidor AWS Lightsail em
São Paulo, com app, banco e arquivos no Brasil.
Direção visual em [DESIGN.md](DESIGN.md).

## O que já funciona

- **Login sem senha.** Código de 6 dígitos por e-mail (vale 10 min, uso único,
  5 tentativas, limite de pedidos por e-mail e por IP) e login com Google.
  Facebook fica disponível quando as chaves são configuradas.
- **Sessão persistente.** Cookie HttpOnly de 30 dias, renovado com o uso, com teto
  de 180 dias. O banco guarda só o hash do token. Em "Conta", a pessoa vê os
  aparelhos conectados e encerra qualquer um.
- **Acesso por convite.** Por padrão, só entram e-mails liberados pela consultora.
  A tela de login responde igual para e-mails cadastrados ou não.
- **Extratos.** O tipo é conferido pelo conteúdo, não só pela extensão. O arquivo
  original é criptografado (Fernet) antes de ir para o disco ou para o bucket. PDF com
  senha é aceito: a senha serve só para abrir o arquivo e não é guardada.
- **Leitura.** Reconhece o cabeçalho de CSV/Excel pelo nome das colunas (Data,
  Histórico, Valor, Crédito/Débito…), lê OFX em SGML, lê PDF linha a linha
  (ignora a coluna de saldo e entende C/D) e reconhece a fatura do Nubank.
  Lançamentos repetidos entre extratos com períodos sobrepostos são ignorados.
- **Categorias.** Regras com estabelecimentos brasileiros (iFood, Assaí, Enel,
  Drogasil…). Quando a pessoa corrige uma categoria, a correção vale para os
  lançamentos parecidos e para os próximos extratos.
- **Painel.** Quanto sobrou no mês, entradas e saídas, gastos por categoria, ritmo
  do mês contra o mês anterior, entradas e saídas mês a mês, lugares recorrentes e
  maiores saídas. Os gráficos são SVG gerados no servidor, sem JS de terceiros.
- **Consultora.** Lista de clientes, convite por e-mail, painel e lançamentos de
  cada cliente e envio de extrato em nome do cliente. Cada acesso da consultora a
  dados de cliente fica registrado na tabela `auditoria`.
- **Lembretes de extrato.** Quem passa X dias sem enviar extrato recebe um e-mail.
  Se continuar sem enviar, recebe outro a cada X dias. A consultora define o padrão
  na tela de clientes e pode mudar o prazo (ou desligar) para cada pessoa. O
  cliente pode parar os lembretes na página Conta ou pelo link do e-mail, que
  também aparece como "cancelar inscrição" no Gmail e no Apple Mail. O painel do
  cliente mostra o mesmo aviso quando o extrato está atrasado. Os lembretes enviados
  e as falhas aparecem na página de cada cliente.
- **LGPD.** Aceite do aviso de privacidade no primeiro acesso, exportação dos
  lançamentos em CSV e exclusão da conta com todos os arquivos.
- **Segurança.** CSRF em todos os formulários, CSP restrita (sem script ou estilo
  inline), HSTS, `no-store` em páginas autenticadas, fontes hospedadas no próprio
  servidor.

## Rodar localmente

```bash
uv venv -p 3.13 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
cp .env.example .env
.venv/bin/python -m app.keys        # copie SECRET_KEY e FILE_ENCRYPTION_KEYS para o .env
```

Para desenvolver sem Postgres, use `DATABASE_URL=sqlite:///instance/dev.db` no `.env`.
Em produção, use Postgres.

```bash
.venv/bin/flask --app wsgi db upgrade
.venv/bin/python scripts/dados_exemplo.py     # opcional: cliente fictícia com 6 meses de dados
.venv/bin/flask --app wsgi run
```

Com `MAIL_BACKEND=console`, o código de acesso aparece no terminal do servidor.
Quem estiver em `CONSULTANT_EMAILS` entra como consultora. Para liberar um cliente
pela linha de comando: `flask --app wsgi convidar email@cliente.com --nome "Nome"`.

Para testar os lembretes localmente: `.venv/bin/flask --app wsgi enviar-lembretes`
(com `MAIL_BACKEND=console`, o e-mail aparece no terminal).

Testes: `.venv/bin/python -m pytest`

> Migrações de banco usam Alembic (`Flask-Migrate`). Ao alterar modelos em `app/models.py`, gere uma nova migração com `.venv/bin/flask --app wsgi db migrate -m "descrição"` e aplique com `.venv/bin/flask --app wsgi db upgrade`.

## Produção: AWS Lightsail em São Paulo

Tudo fica na região de São Paulo (`sa-east-1`): aplicação, banco, extratos e cópias do
banco. Custo previsto: cerca de US$ 9 por mês (servidor de 1 GB por US$ 7, bucket por
US$ 1 e snapshots), sem impostos.

```
Navegador ──► Servidor Lightsail 1 GB (Ubuntu 24.04 + Docker)
               ├─ Caddy: HTTPS automático (Let's Encrypt)
               ├─ App Flask (gunicorn, 2 processos)
               ├─ PostgreSQL 17
               └─ cron: cópia do banco às 3h30 e lembretes às 9h (Brasília)
              Bucket Lightsail (São Paulo): extratos/ e backups/, tudo cifrado
              Amazon SES (São Paulo): e-mails de código, convite e lembrete
```

Arquivos: [Dockerfile](Dockerfile), [infra/](infra), [deploy/lightsail/](deploy/lightsail) e
[scripts/publicar.sh](scripts/publicar.sh).

### 1. Na AWS com IaC (Terraform / OpenTofu)

Toda a infraestrutura em São Paulo (`sa-east-1`) — servidor Lightsail (1 GB + snapshot diário), IP fixo, firewall (80/443 abertos, 22 restrito ao seu IP), bucket privado + chave de acesso, identidade/DKIM do Amazon SES e credenciais SMTP — está descrita em [infra/](infra).

```bash
cd infra
cp terraform.tfvars.example terraform.tfvars
# Edite terraform.tfvars com domínio, nome do bucket e seu IP (/32) para SSH
terraform init     # ou: tofu init
terraform plan     # ou: tofu plan
terraform apply    # ou: tofu apply
```

Depois do `apply`, recupere o IP fixo, os registros DNS (`A`, `_amazonses`, DKIM, SPF e DMARC) e as credenciais para o `.env` de produção:

```bash
terraform output dns_records_to_create
terraform output -raw s3_access_key_id
terraform output -raw s3_secret_access_key
terraform output -raw smtp_user
terraform output -raw smtp_password
```

> No console do Amazon SES (`sa-east-1`), ainda é necessário pedir a saída do sandbox (*production access*) uma única vez para enviar e-mails para endereços não verificados.

### 2. DNS

Aponte o domínio (ex.: `clientes.anagabriela.com.br`) para o IP fixo com um registro
`A`. Se o DNS estiver na Cloudflare, use **"DNS only"** (nuvem cinza): o tráfego vai
direto para São Paulo e o Caddy emite o certificado. Com o proxy da Cloudflare ligado,
o tráfego passaria pelos servidores dela, que não garantem ficar no Brasil.

### 3. Primeira publicação (do seu Mac)

```bash
ssh ubuntu@IP 'sudo bash -s' < deploy/lightsail/preparar-servidor.sh
```

Isso cria 2 GB de swap, instala Docker e liga as atualizações automáticas de segurança.
Depois, crie o `.env` de produção no servidor:

```bash
scp deploy/lightsail/env.producao.exemplo ubuntu@IP:/tmp/env
ssh ubuntu@IP 'install -d /opt/anagabriela/deploy/lightsail && mv /tmp/env /opt/anagabriela/deploy/lightsail/.env && chmod 600 /opt/anagabriela/deploy/lightsail/.env'
ssh ubuntu@IP
nano /opt/anagabriela/deploy/lightsail/.env
```

Preencha as chaves (gere com `.venv/bin/python -m app.keys`). **Guarde
`FILE_ENCRYPTION_KEYS` também fora do servidor**: sem ela, nem os extratos nem as cópias
do banco podem ser lidos. Para trocar a chave, coloque a nova na frente da antiga
(`nova,antiga`).

```bash
scripts/publicar.sh ubuntu@IP
ssh ubuntu@IP 'cd /opt/anagabriela/deploy/lightsail && docker compose exec app flask --app wsgi convidar gabriela@dominio.com.br --consultora'
```

### 4. Publicar novas versões

```bash
scripts/publicar.sh ubuntu@IP
```

O script copia o código, reconstrói a imagem, reinicia o app e aplica as migrações pendentes (`db upgrade`).
Ele não toca no `.env` nem no banco.

### Cópias do banco

Todo dia às 3h30 (Brasília) o servidor roda `flask backup-banco`: `pg_dump`, cifra com
`FILE_ENCRYPTION_KEYS` e envia para `backups/` no bucket. Cópias com mais de
`BACKUP_KEEP_DAYS` (30) dias são apagadas, para que dados excluídos a pedido de
clientes não fiquem guardados para sempre. Os snapshots do Lightsail são uma segunda
camada.

Para restaurar (no servidor, em `/opt/anagabriela/deploy/lightsail`):

```bash
docker compose exec app flask --app wsgi listar-backups
docker compose exec app flask --app wsgi baixar-backup NOME /tmp/banco.dump
docker compose exec app sh -c 'PGPASSWORD=$POSTGRES_PASSWORD pg_restore --clean --if-exists --no-owner -h db -U gabi -d gabi /tmp/banco.dump'
```

Faça um teste de restauração antes de ter clientes de verdade.

### Logs e manutenção

- App: `docker compose logs -f app`. Tarefas diárias: `/var/log/anagabriela/cron.log`.
- O gunicorn não grava log de acesso, para não guardar IPs e links de e-mail.
- Se o servidor ficar sem memória, troque para o plano de 2 GB (US$ 12) a partir de
  um snapshot.
- **Google:** crie o OAuth Client (tipo Web) com o redirect
  `https://SEU-DOMINIO/entrar/google/retorno`.

## Limitações conhecidas e próximos passos

- **Lembretes só por e-mail.** Notificação push no celular exigiria que o cliente
  instalasse o site como app (no iPhone isso é manual e pouca gente faz), e o
  WhatsApp exige a API oficial paga da Meta com modelos de mensagem aprovados. O
  WhatsApp pode valer a pena se os clientes ignorarem os e-mails.

- **Login com Apple não foi feito.** Exige conta de desenvolvedor paga, um segredo
  JWT renovado a cada 6 meses e callback via POST entre sites, que pede um ajuste
  específico de cookie. Faz sentido quando houver muitos clientes de iPhone.
- **Processamento síncrono**: o extrato é lido durante o envio. Funciona para
  arquivos de banco, que são pequenos. Se ficar lento, mova para uma fila (RQ ou
  Celery).
- **PDF escaneado** (foto) não é lido. A pessoa recebe a orientação de baixar o
  extrato pelo app do banco. OCR seria um passo futuro.
- Os leitores foram testados com arquivos sintéticos nos formatos comuns. **Teste
  com extratos reais** dos bancos dos clientes (Itaú, Bradesco, BB, Caixa, Santander,
  Nubank, Inter, C6) e ajuste as regras em `app/parsers/`.
- O aviso de privacidade (`templates/privacidade.html`) precisa do nome completo,
  CPF/CNPJ e contato da Ana Gabriela, e deve ser revisado por alguém de direito.
