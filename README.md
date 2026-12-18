# Serial Hub

Substituto moderno do SNGenerator: rastreabilidade de componentes, serial numbers gerados no servidor, movimentações com rascunho/confirmação e histórico de auditoria.

## Melhorias em relação ao sistema antigo

| Antigo | Serial Hub |
|--------|------------|
| Senha na URL (`/UserPassword/...`) | Login POST + cookie HTTP-only assinado |
| SN aleatório no browser | SN único gerado no servidor |
| Operação aberta/fechada confusa | Rascunho → confirmada → status aplicado |
| Tabela com milhares de linhas no DOM | Paginação server-side |
| Dois portas (80 + 85) | Um processo (`8080`) — API e UI integradas |
| Sem histórico claro | Timeline por componente (`status_history`) |
| Permissões inexistentes | Perfis admin / operator / viewer |

## Requisitos

- Python 3.11+ (testado com 3.15)

## Executar

```powershell
cd "C:\Users\laboratorio2\Desktop\Sistema Serial Number"
.\run.ps1
```

Abra [http://localhost:8080](http://localhost:8080)

**Login inicial:** `Admin` / `Admin` (altere em produção e defina `SECRET_KEY` no ambiente).

## Importar dados do legado

Com o servidor antigo acessível na rede:

```powershell
.\.venv\Scripts\Activate.ps1
python scripts/migrate_legacy.py
```

Variável opcional: `LEGACY_API_BASE=http://172.233.25.218:85`

## Variáveis de ambiente

| Variável | Padrão |
|----------|--------|
| `SECRET_KEY` | (dev — trocar em produção) |
| `DATABASE_URL` | SQLite em `data/serial_hub.db` |
| `LEGACY_API_BASE` | URL da API antiga |

## Robô de testes (QA contínuo)

Enquanto desenvolve, deixe o robô observando `app/` e `tests/` — a cada alteração ele roda a suíte automaticamente:

```powershell
.\robot.ps1              # modo watch (padrão)
.\robot.ps1 --once       # uma execução e sai
.\robot.ps1 --watch --interval 5
```

Ou manualmente:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest
```

Cobertura atual: login/logout, componentes (criar, import/export), movimentações (rascunho → vínculo → confirmar), usuários admin, smoke das páginas e assets estáticos.

## Próximos passos sugeridos

- PostgreSQL em produção
- HTTPS via reverse proxy (nginx/Caddy)
- Etiquetas PDF com QR do SN
- Testes automatizados e CI
