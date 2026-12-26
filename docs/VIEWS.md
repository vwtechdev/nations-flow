# Views e Controllers

## Visão Geral

O pacote `app/views/` contém todas as views (controllers) da aplicação, organizadas por domínio (`accounts.py`, `dashboard.py`, `transactions.py`, `exports.py`, `cash_registers.py`, `categories.py`, `churches.py`, `fields.py`, `shepherds.py`, `notifications.py`, `api.py`, `health.py`, `pwa.py` e `helpers.py`). O `app/views/__init__.py` reexporta todos os nomes públicos, mantendo `from . import views` nos módulos de `app/urls/` e os imports existentes. As views processam requisições HTTP e retornam respostas (HTML, JSON, PDF, XLSX).

## Organização das Rotas (`app/urls/`)

O pacote `app/urls/` contém as rotas da aplicação, organizadas por domínio; o `core/urls.py` continua incluindo `app.urls` sem alterações. Os módulos definem seus `urlpatterns`:

- `dashboard.py`: `/`
- `accounts.py`: login/logout/troca de senha, usuários e logs de acesso
- `transactions.py`: CRUD, APIs, bulk actions
- `exports.py`: exportação PDF/XLSX
- `api.py`: endpoints AJAX (`/api/churches/`, `/api/category/<id>/`, etc.)
- `cash_registers.py`, `categories.py`, `churches.py`, `fields.py`, `shepherds.py`, `notifications.py`: CRUDs, APIs de listagem e históricos
- `health.py`: `/health/` e mídia protegida (`/media/<path:file_path>`, somente com `DEBUG=False`)
- `pwa.py`: `/manifest.json` e `/sw.js`

O `app/urls/__init__.py` importa os módulos e agrega `urlpatterns` na ordem `dashboard, accounts, transactions, api, exports, cash_registers, categories, churches, fields, shepherds, notifications, health, pwa`, preservando os caminhos e nomes de URL.

## Estrutura das Views

### 1. Views de Autenticação

#### `login_view(request)`
- **Rota**: `/login/`
- **Método**: GET, POST
- **Permissão**: Pública
- **Funcionalidade**: 
  - Autentica usuário usando email e senha
  - Registra login no AccessLog
  - Redireciona conforme role:
    - Admin → Dashboard
    - Tesoureiro/Supervisor → Lista de Transações
  - Força troca de senha se `password_changed=False`

#### `logout_view(request)`
- **Rota**: `/logout/`
- **Método**: GET, POST
- **Permissão**: Autenticado
- **Funcionalidade**:
  - Registra logout no AccessLog
  - Faz logout do usuário
  - Redireciona para login

#### `change_password(request)`
- **Rota**: `/change-password/`
- **Método**: GET, POST
- **Permissão**: Autenticado
- **Decorator**: `@password_changed_required` (mas permite acesso se não trocou)
- **Funcionalidade**:
  - Força troca de senha no primeiro login
  - Valida senha forte
  - Faz logout após trocar senha

---

### 2. Views Principais

#### `index(request)` - Dashboard
- **Rota**: `/`
- **Método**: GET
- **Permissão**: Autenticado, senha alterada
- **Decorators**: `@password_changed_required`
- **Acesso**: Apenas Admin (outros são redirecionados)
- **Funcionalidade**:
  - Dashboard com visão geral das finanças
  - Filtros: data, categoria, tipo, campo, igreja, pastor, usuário
  - Gráficos:
    - Por categoria (entrada/saída)
    - Por campo (entrada/saída)
    - Por igreja individual (entrada/saída)
    - Mensal (linha do tempo)
  - Totais: um card por caixa ativo (Transações, Entradas, Saídas, Saldo em Caixa, Saldo em PIX, Saldo Total), calculados via `_cash_register_totals` respeitando os filtros aplicados; caixas inativos não aparecem e transações de categorias fora de caixas não entram nos cards
  - Transações recentes (últimas 10)
  - Logs de acesso recentes (últimos 20, apenas admin)

---

### 3. Views de Transações

#### `transaction_list(request)`
- **Rota**: `/transactions/`
- **Método**: GET
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Decorators**: `@password_changed_required`, `@admin_or_treasurer_required`
- **Funcionalidade**:
  - Lista transações com paginação AJAX (header de paginação sempre visível, mesmo sem resultados)
  - Filtros: busca, categoria, tipo, status (Conferido/Pendente via `?checked=`), data, campo, igreja, pastor, usuário
  - Um card por caixa ativo com os totais calculados (Transações, Entradas, Saídas, Saldo em Caixa, Saldo em PIX, Saldo Total), respeitando filtros e escopo de permissão do usuário
  - Coluna Status com badge Conferido/Pendente
  - Barra de bulk actions (só admin): excluir selecionadas, marcar/desmarcar conferência
  - Modal de visualização do comprovante em tela cheia (`#proofModal`), usando `ProofViewer` (zoom em imagens e PDF em `iframe`)
  - Datas padrão: mês atual

#### `transaction_list_api(request)`
- **Rota**: `/transactions/api/`
- **Método**: GET
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Retorno**: JSON
- **Funcionalidade**:
  - API AJAX para paginação de transações
  - Retorna dados paginados (10/20/50 por página via `?per_page=`, padrão 20; `total_pages` mínimo 1)
  - Ordenação por data via `?sort=` (`newest`, padrão, ou `oldest`; valor inválido cai para `newest`), devolvida em `pagination.sort`
  - Inclui `is_checked` por transação e `cash_registers` com os totais por caixa ativo (calculados sobre o queryset filtrado completo, antes da paginação; respeitam o escopo de permissão)

#### `transaction_summary_api(request)`
- **Rota**: `/transactions/summary/`
- **Método**: GET, POST
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Retorno**: JSON
- **Funcionalidade**:
  - API para resumo do dashboard
  - Retorna agregados e séries temporais
  - Aceita filtros via POST (JSON) ou GET
  - Dados: `cash_registers` (totais por caixa ativo), por categoria, por campo, por igreja, mensal

#### `transaction_create(request)`
- **Rota**: `/transactions/create/`
- **Método**: GET, POST
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Funcionalidade**:
  - Cria nova transação
  - Valida comprovante obrigatório
  - Opção de criar lembrete (apenas admin)
  - Restringe campos/igrejas conforme permissões

#### `transaction_view(request, pk)`
- **Rota**: `/transactions/<pk>/view/`
- **Método**: GET
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Funcionalidade**:
  - Visualização somente leitura (reutiliza `transaction_form.html` com o formulário desabilitado)
  - Reutiliza o visualizador de comprovante em tela cheia (`ProofViewer`)
  - Verifica acesso baseado em role
  - Supervisor pode ver transações de tesoureiros e supervisores dos mesmos campos

#### `transaction_edit(request, pk)`
- **Rota**: `/transactions/<pk>/edit/`
- **Método**: GET, POST
- **Permissão**: Apenas Admin
- **Decorator**: `@admin_required`
- **Funcionalidade**:
  - Edita transação existente
  - Valida comprovante obrigatório
  - Mantém o comprovante atual quando nenhum novo arquivo é enviado (`data-current-file`/`data-current-url` no campo `#id_proof`)
  - Opção de criar lembrete

#### `transaction_delete(request, pk)`
- **Rota**: `/transactions/<pk>/delete/`
- **Método**: GET, POST
- **Permissão**: Apenas Admin
- **Funcionalidade**:
  - Exclui transação (remoção física; comprovante apagado do disco via signal `pre_delete`)
  - Confirmação via POST

#### `transaction_bulk_delete(request)`
- **Rota**: `/transactions/bulk-delete/`
- **Método**: POST (JSON `{ids: [...]}`)
- **Permissão**: Apenas Admin
- **Retorno**: JSON `{'deleted': n}`
- **Funcionalidade**: Exclusão em lote via AJAX (mesmo signal de remoção de comprovante)

#### `transaction_bulk_check(request)`
- **Rota**: `/transactions/bulk-check/`
- **Método**: POST (JSON `{ids: [...], checked: true|false}`)
- **Permissão**: Apenas Admin
- **Retorno**: JSON `{'updated': n}`
- **Funcionalidade**: Marca/desmarca transações como conferidas em lote; registra "Conferiu"/"Desconferiu" no AccessLog por transação

#### `transaction_export_pdf(request)`
- **Rota**: `/transactions/export-pdf/`
- **Método**: GET
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Retorno**: PDF
- **Funcionalidade**:
  - Exporta transações filtradas para PDF
  - Usa ReportLab
  - Inclui logo, filtros aplicados, totais (entradas, saídas, saldo, saldo em caixa, saldo em PIX), seção "Resumo por Caixa" (uma linha por caixa ativo com Transações, Entradas, Saídas, Saldo em Caixa, Saldo em PIX e Saldo Total) e tabela de transações
  - Formatação profissional

#### `transaction_export_xlsx(request)`
- **Rota**: `/transactions/export-xlsx/`
- **Método**: GET
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Retorno**: XLSX
- **Funcionalidade**:
  - Exporta transações filtradas para Excel
  - Usa openpyxl
  - Inclui todas as colunas relevantes
  - Inclui a aba "Resumo por Caixa" (uma linha por caixa ativo com Transações, Entradas, Saídas, Saldo em Caixa, Saldo em PIX e Saldo Total)
  - Formatação de cabeçalho

---

### 4. Views de Caixas

Todas requerem `@password_changed_required` e `@admin_required`.

#### `cash_register_list(request)`
- **Rota**: `/cash-registers/`
- **Funcionalidade**: Lista caixas (com busca por nome) via paginação AJAX; exibe também inativos

#### `cash_register_list_api(request)`
- **Rota**: `/cash-registers/api/`
- **Funcionalidade**: API para listagem paginada de caixas, com categorias, datas e status

#### `cash_register_create(request)`
- **Rota**: `/cash-registers/create/`
- **Funcionalidade**: Cria novo caixa com nome único e uma ou mais categorias; registra no AccessLog

#### `cash_register_edit(request, pk)`
- **Rota**: `/cash-registers/<pk>/edit/`
- **Funcionalidade**: Edita nome e categorias do caixa; registra no AccessLog

#### `cash_register_delete(request, pk)`
- **Rota**: `/cash-registers/<pk>/delete/`
- **Funcionalidade**: Ativa/inativa caixa (toggle `is_active`, não exclui); registra no AccessLog

---

### 5. Views de Categorias

Todas requerem `@admin_required`.

#### `category_list(request)`
- **Rota**: `/categories/`
- **Funcionalidade**: Lista categorias com busca

#### `category_create(request)`
- **Rota**: `/categories/create/`
- **Funcionalidade**: Cria nova categoria

#### `category_edit(request, pk)`
- **Rota**: `/categories/<pk>/edit/`
- **Funcionalidade**: Edita categoria

#### `category_delete(request, pk)`
- **Rota**: `/categories/<pk>/delete/`
- **Funcionalidade**: Ativa/inativa categoria (toggle `is_active`, não exclui)

#### `category_list_api(request)`
- **Rota**: `/categories/api/`
- **Funcionalidade**: API para listagem paginada de categorias (busca `search` por nome); retorna `is_pix`, `mandatory_proof` e status

---

### 6. Views de Igrejas

Todas requerem `@admin_required`.

#### `church_list(request)`
- **Rota**: `/churches/`
- **Funcionalidade**: Lista igrejas com busca e filtro por campo

#### `church_create(request)`
- **Rota**: `/churches/create/`
- **Funcionalidade**: Cria nova igreja

#### `church_edit(request, pk)`
- **Rota**: `/churches/<pk>/edit/`
- **Funcionalidade**: Edita igreja

#### `church_delete(request, pk)`
- **Rota**: `/churches/<pk>/delete/`
- **Funcionalidade**: Ativa/inativa igreja (toggle `is_active`, não exclui; contrato preservado)

#### `church_list_api(request)`
- **Rota**: `/churches/api/`
- **Funcionalidade**: API para listagem paginada de igrejas (busca `search` por nome/pastor e filtro `field`)

#### `shepherd_history(request, church_id)`
- **Rota**: `/churches/<church_id>/shepherd-history/`
- **Funcionalidade**: Renderiza o histórico de pastores da igreja (`ShepherdHistory`)

---

### 7. Views de Usuários

Todas requerem `@admin_required`.

#### `user_list(request)`
- **Rota**: `/users/`
- **Funcionalidade**: 
  - Lista usuários
  - Exclui `example@example.com`
  - Busca por nome, email ou função

#### `user_create(request)`
- **Rota**: `/users/create/`
- **Funcionalidade**: 
  - Cria novo usuário
  - Senha padrão: valor de `DEFAULT_USER_PASSWORD` (variável de ambiente)
  - Força troca de senha

#### `user_edit(request, pk)`
- **Rota**: `/users/<pk>/edit/`
- **Funcionalidade**: 
  - Edita usuário
  - Bloqueia edição de `example@example.com`

#### `user_delete(request, pk)`
- **Rota**: `/users/<pk>/delete/`
- **Funcionalidade**: 
  - Desativa usuário (não exclui)
  - Bloqueia desativação de `example@example.com`

#### `user_activate(request, pk)`
- **Rota**: `/users/<pk>/activate/`
- **Funcionalidade**: Reativa usuário desativado

#### `user_reset_password(request, pk)`
- **Rota**: `/users/<pk>/reset-password/`
- **Método**: POST
- **Retorno**: JSON
- **Funcionalidade**: 
  - Reseta senha para padrão
  - Força troca de senha
  - Bloqueia reset de `example@example.com`

#### `user_list_api(request)`
- **Rota**: `/users/api/`
- **Funcionalidade**: API para listagem paginada de usuários (busca por nome, email ou função; exclui `SYSTEM_HIDDEN_EMAIL`); expõe `can_manage`/`can_toggle_active`

---

### 8. Views de Campos

Todas requerem `@admin_required`.

#### `field_list(request)`
- **Rota**: `/fields/`
- **Funcionalidade**: 
  - Lista campos
  - Anota contagem de igrejas

#### `field_create(request)`
- **Rota**: `/fields/create/`
- **Funcionalidade**: Cria novo campo

#### `field_edit(request, pk)`
- **Rota**: `/fields/<pk>/edit/`
- **Funcionalidade**: Edita campo

#### `field_delete(request, pk)`
- **Rota**: `/fields/<pk>/delete/`
- **Funcionalidade**: Ativa/inativa campo (toggle `is_active`, não exclui)

#### `field_list_api(request)`
- **Rota**: `/fields/api/`
- **Funcionalidade**: API para listagem paginada de campos (busca `search` por nome; inclui contagem de igrejas)

---

### 9. Views de Pastores

Todas requerem `@admin_required`.

#### `shepherd_list(request)`
- **Rota**: `/shepherds/`
- **Funcionalidade**: 
  - Lista pastores
  - Inclui igrejas vinculadas

#### `shepherd_create(request)`
- **Rota**: `/shepherds/create/`
- **Funcionalidade**: Cria novo pastor

#### `shepherd_edit(request, pk)`
- **Rota**: `/shepherds/<pk>/edit/`
- **Funcionalidade**: 
  - Edita pastor
  - Mostra estatísticas (igrejas, campos únicos)

#### `shepherd_delete(request, pk)`
- **Rota**: `/shepherds/<pk>/delete/`
- **Funcionalidade**: Ativa/inativa pastor (toggle `is_active`, não exclui; contrato preservado)

#### `shepherd_history_by_shepherd(request, pk)`
- **Rota**: `/shepherds/<pk>/history/`
- **Funcionalidade**: Renderiza o histórico do pastor em todas as igrejas

#### `shepherd_list_api(request)`
- **Rota**: `/shepherds/api/`
- **Funcionalidade**: API para listagem paginada de pastores (busca `search` por nome; inclui contagem de igrejas, período e se há contrato)

---

### 10. Views de Logs de Acesso

#### `access_log_list(request)`
- **Rota**: `/access-logs/`
- **Permissão**: Apenas Admin
- **Funcionalidade**:
  - Lista logs do mês atual por padrão, mas permite qualquer mês via `date_from`/`date_to`
  - Busca por usuário
  - Exclui logs de `SYSTEM_HIDDEN_EMAIL`

#### `access_log_list_api(request)`
- **Rota**: `/access-logs/api/`
- **Permissão**: Apenas Admin
- **Funcionalidade**: API para listagem paginada de logs com filtros `search`, `date_from` e `date_to` (padrão: mês atual)

---

### 11. Views de Notificações

As views de CRUD e `notification_mark_read` requerem `@admin_required`; `get_today_notifications` usa `@admin_or_treasurer_required` (Admin, Tesoureiro ou Supervisor).

#### `notification_list(request)`
- **Rota**: `/notifications/`
- **Funcionalidade**: 
  - Lista notificações criadas pelo usuário logado
  - Busca por título ou mensagem

#### `notification_list_api(request)`
- **Rota**: `/notifications/api/`
- **Funcionalidade**: API para listagem paginada das notificações do usuário logado (busca por título/mensagem; inclui status de leitura e repetição)

#### `notification_create(request)`
- **Rota**: `/notifications/create/`
- **Funcionalidade**: Cria nova notificação

#### `notification_edit(request, pk)`
- **Rota**: `/notifications/<pk>/edit/`
- **Funcionalidade**: 
  - Edita notificação
  - Apenas notificações criadas pelo usuário

#### `notification_delete(request, pk)`
- **Rota**: `/notifications/<pk>/delete/`
- **Funcionalidade**: 
  - Exclui notificação
  - Apenas notificações criadas pelo usuário

#### `notification_mark_read(request, pk)`
- **Rota**: `/notifications/<pk>/mark-read/`
- **Método**: POST
- **Retorno**: JSON
- **Funcionalidade**: 
  - Marca notificação como lida/não lida
  - Via AJAX

#### `get_today_notifications(request)`
- **Rota**: `/api/notifications/today/`
- **Método**: GET
- **Retorno**: JSON
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Funcionalidade**: 
  - Retorna notificações vencidas ou do dia atual
  - Apenas não lidas
  - Apenas do usuário logado
  - Limite: 10 notificações

---

### 12. APIs AJAX

#### `get_churches(request)`
- **Rota**: `/api/churches/`
- **Método**: GET
- **Retorno**: JSON
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Funcionalidade**: 
  - Retorna igrejas filtradas por campo e/ou pastor
  - Respeita permissões do usuário

#### `churches_by_field_api(request, field_id)`
- **Rota**: `/api/churches-by-field/<field_id>/`
- **Método**: GET
- **Retorno**: JSON
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Funcionalidade**: Retorna igrejas de um campo específico

#### `shepherds_by_field_api(request, field_id)`
- **Rota**: `/api/shepherds-by-field/<field_id>/`
- **Método**: GET
- **Retorno**: JSON
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Funcionalidade**: Retorna pastores de um campo específico

#### `category_info_api(request, category_id)`
- **Rota**: `/api/category/<category_id>/`
- **Método**: GET
- **Retorno**: JSON
- **Permissão**: Admin, Tesoureiro ou Supervisor
- **Funcionalidade**: Retorna informações da categoria (`id`, `name`, `mandatory_proof`)

---

### 13. PWA e Mídia Protegida

#### `pwa_manifest(request)`
- **Rota**: `/manifest.json`
- **Método**: GET
- **Permissão**: Pública
- **Funcionalidade**: Retorna o Web App Manifest (instalação no mobile) com `Cache-Control: no-cache`

#### `pwa_sw(request)`
- **Rota**: `/sw.js`
- **Método**: GET
- **Permissão**: Pública
- **Funcionalidade**: Renderiza `templates/pwa/sw.js` (service worker com escopo raiz) com `Cache-Control: no-cache`

#### `serve_protected_media(request, file_path)`
- **Rota**: `/media/<path:file_path>` (registrada apenas com `DEBUG=False`)
- **Método**: GET
- **Permissão**: Autenticado, senha alterada
- **Funcionalidade**: Entrega arquivos de mídia via `X-Accel-Redirect` para o nginx; bloqueia caminhos absolutos e `..`

---

### 14. Health Check

#### `health_check(request)`
- **Rota**: `/health/`
- **Método**: GET
- **Permissão**: Pública
- **Retorno**: JSON
- **Funcionalidade**: 
  - Verifica saúde da aplicação
  - Testa conexão com banco de dados
  - Retorna status e timestamp

---

## Funções Auxiliares

### `get_transactions_for_user(user)`
- **Localização**: `app/views/helpers.py`
- **Funcionalidade**: 
  - Retorna QuerySet de transações baseado no role
  - **Admin**: Todas as transações
  - **Tesoureiro**: Apenas suas próprias transações
  - **Supervisor**: Suas transações + transações de tesoureiros e supervisores dos mesmos campos
  - **Outros**: QuerySet vazio

---

### `_cash_register_totals(queryset, date_from=None, date_to=None)`
- **Localização**: `app/views/helpers.py`
- **Funcionalidade**:
  - Calcula em tempo real os totais de cada caixa ativo sobre o queryset já filtrado e no escopo de permissão do usuário
  - Aplica `date_from`/`date_to` ao queryset e oculta caixas cujo período (`start_date`/`end_date`) não intersecta o filtro
  - Quando o filtro é mais amplo que o período do caixa, recalcula os totais apenas sobre a interseção
  - Agrega uma única vez por `(category_id, type, is_pix)` e monta os totais em Python (evita N+1); caixas com período que restringe o filtro fazem agregação própria
  - Retorno: lista de dicts com `id`, `name`, `start_date`, `end_date`, `categories`, `total_transactions`, `total_income`, `total_expense`, `balance`, `balance_pix`, `balance_cash`, `balance_total`
  - Ordenação: `created_at`, `id`
  - Chamadores: dashboard (`start_date`/`end_date`), `transaction_list`, `transaction_list_api`, `transaction_summary_api`, exportações PDF e XLSX passam as datas do filtro

---

## Padrões de Resposta

### HTML (Templates)
- Views principais retornam HTML renderizado
- Contexto inclui dados necessários para o template
- Mensagens via Django Messages Framework

### JSON (APIs)
- Respostas JSON para requisições AJAX
- Formato padronizado:
  ```json
  {
    "success": true/false,
    "data": {...},
    "error": "mensagem de erro"
  }
  ```

### PDF
- Usa ReportLab
- Formato A4
- Inclui logo, filtros, totais e tabela

### XLSX
- Usa openpyxl
- Formatação de cabeçalho
- Colunas ajustadas automaticamente

---

## Tratamento de Erros

- Validações de formulário retornam erros no contexto
- Erros de permissão redirecionam com mensagem
- APIs retornam JSON com status HTTP apropriado
- Logs de erro via Django logging

---

## Performance

### Otimizações Aplicadas
- `select_related()` para ForeignKeys
- `prefetch_related()` para ManyToMany
- Paginação (10/20/50 por página, padrão 20)
- Cache de queries frequentes
- Limite de resultados em listagens

### Queries Otimizadas
- Dashboard usa agregações do banco
- Listagens usam índices de ForeignKeys
- Filtros aplicados no banco de dados
