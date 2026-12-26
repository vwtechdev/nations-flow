# APIs e Endpoints

## Visão Geral

O Nations Flow expõe várias APIs para comunicação AJAX e integração. As APIs retornam dados em formato JSON e seguem padrões RESTful quando possível.

## Endpoints de API

### 1. Transações

#### `GET /transactions/api/`

**Descrição**: API para listar transações com paginação AJAX

**Permissão**: Admin, Tesoureiro ou Supervisor

**Parâmetros de Query:**
- `category` (int, opcional): ID da categoria
- `type` (string, opcional): `'income'` ou `'expense'`
- `checked` (string, opcional): `'checked'` (conferidas) ou `'pending'` (pendentes)
- `date_from` (string, opcional): Data inicial (YYYY-MM-DD)
- `date_to` (string, opcional): Data final (YYYY-MM-DD)
- `field` (int, opcional): ID do campo
- `church` (int, opcional): ID da igreja
- `shepherd` (int, opcional): ID do pastor
- `user` (int, opcional): ID do usuário (apenas admin)
- `page` (int, opcional): Número da página (padrão: 1)
- `per_page` (int, opcional): Itens por página, um de `10`, `20` ou `50` (padrão: 20; valores inválidos caem para 20)
- `sort` (string, opcional): Ordenação por data: `newest` (padrão) ou `oldest` (valores inválidos caem para `newest`)

**Resposta JSON:**
```json
{
  "transactions": [
    {
      "id": 1,
      "date": "15/01/2024",
      "type": "income",
      "type_display": "Entrada",
      "category_name": "Dízimos",
      "field_name": "Campo Sul",
      "church_name": "Igreja Central",
      "shepherd_name": "Pastor João",
      "desc": "Descrição da transação",
      "value": 1000.00,
      "proof": "/media/proofs/2024/01/15/comprovante.pdf",
      "is_checked": false,
      "user_name": "João Silva",
      "can_edit": true,
      "can_view": true
    }
  ],
  "pagination": {
    "current_page": 1,
    "total_pages": 5,
    "per_page": 50,
    "total_items": 250,
    "has_previous": false,
    "has_next": true,
    "previous_page": null,
    "next_page": 2,
    "sort": "newest"
  },
  "cash_registers": [
    {
      "id": 1,
      "name": "Caixa Geral",
      "start_date": null,
      "end_date": null,
      "categories": [
        {"id": 1, "name": "Dízimos", "is_pix": true},
        {"id": 2, "name": "Ofertas", "is_pix": false}
      ],
      "total_transactions": 250,
      "total_income": 50000.00,
      "total_expense": 30000.00,
      "balance": 20000.00,
      "balance_pix": 5000.00,
      "balance_cash": 15000.00,
      "balance_total": 20000.00
    }
  ]
}
```

**Observação**: `cash_registers` traz um item por caixa ativo, calculado sobre o queryset filtrado completo (antes da paginação), respeitando os filtros e o escopo de permissão do usuário. Caixas inativos não aparecem; transações de categorias fora dos caixas não entram em nenhum item. Caixas com período de funcionamento (`start_date`/`end_date`) só aparecem quando o filtro de datas intersecta o período, e os totais usam apenas a interseção entre filtro e período. A mesma regra vale para `/transactions/summary/` e para o resumo por caixa nas exportações PDF/XLSX.

**Exemplo de Uso:**
```javascript
fetch('/transactions/api/?page=1&category=1&type=income')
  .then(response => response.json())
  .then(data => {
    // data.transactions, data.pagination (inclui sort) e data.cash_registers
  });
```

---

#### `GET /transactions/summary/` ou `POST /transactions/summary/`

**Descrição**: API de resumo para dashboard

**Permissão**: Admin, Tesoureiro ou Supervisor

**Parâmetros (GET ou POST JSON):**
```json
{
  "category": "1",
  "type": "income",
  "field": "2",
  "church": "5",
  "shepherd": "3",
  "user": "10",
  "date_from": "2024-01-01",
  "date_to": "2024-12-31",
  "monthly_use_current_year": false
}
```

**Resposta JSON:**
```json
{
  "cash_registers": [
    {
      "id": 1,
      "name": "Caixa Geral",
      "categories": [
        {"id": 1, "name": "Dízimos", "is_pix": true}
      ],
      "total_transactions": 500,
      "total_income": 100000.00,
      "total_expense": 60000.00,
      "balance": 40000.00,
      "balance_pix": 10000.00,
      "balance_cash": 30000.00,
      "balance_total": 40000.00
    }
  ],
  "categories_data": [
    {
      "category": "Dízimos",
      "income": 50000.00,
      "expense": 0.00
    }
  ],
  "churches_data": [
    {
      "name": "Campo Sul",
      "income": 30000.00,
      "expense": 20000.00
    }
  ],
  "churches_individual_data": [
    {
      "name": "Igreja Central",
      "field": "Campo Sul",
      "income": 15000.00,
      "expense": 10000.00
    }
  ],
  "fields_data": [
    {
      "name": "Campo Sul",
      "income": 30000.00,
      "expense": 20000.00
    }
  ],
  "monthly_data": [
    {
      "month": "Janeiro/2024",
      "month_number": 1,
      "year": 2024,
      "income": 10000.00,
      "expense": 5000.00,
      "balance": 5000.00
    }
  ],
  "filters_applied": {
    "date_from": "2024-01-01",
    "date_to": "2024-12-31",
    "category": "1",
    "type": "income",
    "field": "2",
    "church": "5",
    "shepherd": "3",
    "user": "10"
  }
}
```

**Observação**: `fields_data` (entradas/saídas por Campo) considera **apenas o período** (`date_from`/`date_to`) e ignora os demais filtros (`category`, `type`, `field`, `church`, `shepherd`, `user`). O escopo de campos respeita o papel do usuário (admin vê todos os campos ativos; tesoureiro/supervisor vê apenas os próprios). Campos sem valores no período são omitidos.

---

#### `POST /transactions/bulk-delete/`

**Descrição**: Exclui múltiplas transações em lote

**Permissão**: Apenas Admin

**Body JSON:**
```json
{
  "ids": [1, 2, 3]
}
```

**Resposta JSON:**
```json
{
  "deleted": 3
}
```

**Erros:**
- `400`: JSON ou IDs inválidos

---

#### `POST /transactions/bulk-check/`

**Descrição**: Marca/desmarca múltiplas transações como conferidas (conferência de caixa)

**Permissão**: Apenas Admin

**Body JSON:**
```json
{
  "ids": [1, 2, 3],
  "checked": true
}
```

**Resposta JSON:**
```json
{
  "updated": 3
}
```

**Funcionalidade:**
- Atualiza `is_checked` das transações
- Registra "Conferiu"/"Desconferiu" no AccessLog por transação

**Erros:**
- `400`: JSON ou IDs inválidos

---

### 2. Caixas

#### `GET /cash-registers/api/`

**Descrição**: API para listar caixas com paginação AJAX (usada na lista de gestão de caixas)

**Permissão**: Apenas Admin

**Parâmetros de Query:**
- `search` (string, opcional): Busca por nome (case/acento-insensível)
- `page` (int, opcional): Número da página (padrão: 1)
- `per_page` (int, opcional): Itens por página, um de `10`, `20` ou `50` (padrão: 20)

**Resposta JSON:**
```json
{
  "items": [
    {
      "id": 1,
      "name": "Caixa Geral",
      "start_date": "01/12/2025",
      "end_date": "10/01/2027",
      "period": "01/12/2025 a 10/01/2027",
      "categories": [
        {"id": 1, "name": "Dízimos", "is_pix": true}
      ],
      "created_at": "21/12/2026 10:00",
      "updated_at": "21/12/2026 10:00",
      "is_active": true
    }
  ],
  "pagination": {
    "current_page": 1,
    "total_pages": 1,
    "per_page": 20,
    "total_items": 1,
    "has_previous": false,
    "has_next": false,
    "previous_page": null,
    "next_page": null
  }
}
```

**Observação**: A lista inclui caixas ativos e inativos (ordenação `-is_active`, `created_at`, `id`). `start_date`/`end_date` voltam como `dd/mm/aaaa` ou `null`; `period` é o texto amigável (`01/12/2025 a 10/01/2027`, `A partir de ...`, `Até ...` ou `Sem período definido`). Os endpoints de cadastro/edição/inativação são views HTML: `/cash-registers/`, `/cash-registers/create/`, `/cash-registers/<pk>/edit/` e `/cash-registers/<pk>/delete/`.

---

### 3. Igrejas

#### `GET /api/churches/`

**Descrição**: Retorna igrejas filtradas por campo e/ou pastor

**Permissão**: Admin, Tesoureiro ou Supervisor

**Parâmetros de Query:**
- `field` (int, opcional): ID do campo
- `shepherd` (int, opcional): ID do pastor

**Resposta JSON:**
```json
{
  "churches": [
    {
      "id": 1,
      "name": "Igreja Central"
    },
    {
      "id": 2,
      "name": "Igreja Norte"
    }
  ]
}
```

**Exemplo de Uso:**
```javascript
fetch('/api/churches/?field=1')
  .then(response => response.json())
  .then(data => {
    // data.churches: [{ id, name }, ...]
  });
```

---

#### `GET /api/churches-by-field/<field_id>/`

**Descrição**: Retorna igrejas de um campo específico com detalhes

**Permissão**: Admin, Tesoureiro ou Supervisor (não-admin exige permissão no campo)

**Resposta JSON:**
```json
{
  "field": "Campo Sul",
  "churches": [
    {
      "id": 1,
      "name": "Igreja Central",
      "address": "Rua Principal, 123",
      "shepherd": "Pastor João"
    }
  ]
}
```

**Erros:**
- `403`: Sem permissão para este campo
- `404`: Campo não encontrado
- `500`: Erro interno

---

### 4. Pastores

#### `GET /api/shepherds-by-field/<field_id>/`

**Descrição**: Retorna pastores de um campo específico

**Permissão**: Admin, Tesoureiro ou Supervisor (não-admin exige permissão no campo)

**Resposta JSON:**
```json
{
  "field": "Campo Sul",
  "shepherds": [
    {
      "id": 1,
      "name": "Pastor João"
    },
    {
      "id": 2,
      "name": "Pastor Maria"
    }
  ]
}
```

**Erros:**
- `403`: Sem permissão para este campo
- `404`: Campo não encontrado
- `500`: Erro interno

---

### 5. Categorias

#### `GET /api/category/<category_id>/`

**Descrição**: Retorna informações de uma categoria específica

**Permissão**: Admin, Tesoureiro ou Supervisor

**Resposta JSON:**
```json
{
  "id": 1,
  "name": "Dízimos",
  "mandatory_proof": true
}
```

**Erros:**
- `404`: Categoria não encontrada
- `500`: Erro interno

**Exemplo de Uso:**
```javascript
fetch('/api/category/1/')
  .then(response => response.json())
  .then(data => {
    if (data.mandatory_proof) {
      // Comprovante obrigatório
    }
  });
```

---

### 6. Notificações

#### `GET /api/notifications/today/`

**Descrição**: Retorna notificações vencidas ou do dia atual que não foram lidas

**Permissão**: Admin, Tesoureiro ou Supervisor

**Resposta JSON:**
```json
{
  "success": true,
  "notifications": [
    {
      "id": 1,
      "title": "Lembrete: Reunião",
      "body": "Reunião de planejamento hoje às 19h",
      "date": "15/01/2024 19:00",
      "created_by": "Admin",
      "repeat": true,
      "repeat_frequency": "Semanalmente"
    }
  ],
  "count": 1
}
```

**Erros:**
- `405`: Método não permitido
- `500`: Erro interno

**Exemplo de Uso:**
```javascript
fetch('/api/notifications/today/')
  .then(response => response.json())
  .then(data => {
    if (data.success && data.count > 0) {
      // Mostrar notificações: data.notifications
    }
  });
```

---

#### `POST /notifications/<pk>/mark-read/`

**Descrição**: Marca notificação como lida/não lida

**Permissão**: Admin (apenas notificações criadas pelo usuário)

**Body JSON:**
```json
{
  "is_read": true
}
```

**Resposta JSON:**
```json
{
  "success": true,
  "message": "Status atualizado com sucesso",
  "is_read": true
}
```

**Erros:**
- `400`: Erro na requisição
- `405`: Método não permitido

**Exemplo de Uso:**
```javascript
fetch('/notifications/1/mark-read/', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'X-CSRFToken': getCsrfToken()
  },
  body: JSON.stringify({ is_read: true })
})
  .then(response => response.json())
  .then(data => {
    if (data.success) {
      // Atualizar interface (notificação marcada como lida)
    }
  });
```

---

### 7. Usuários

#### `POST /users/<pk>/reset-password/`

**Descrição**: Reseta senha do usuário para a senha padrão

**Permissão**: Admin

**Resposta JSON:**
```json
{
  "success": true
}
```

**Erros:**
```json
{
  "success": false,
  "error": "Este usuário não pode ter a senha resetada."
}
```

**Exemplo de Uso:**
```javascript
fetch('/users/5/reset-password/', {
  method: 'POST',
  headers: {
    'X-CSRFToken': getCsrfToken()
  }
})
  .then(response => response.json())
  .then(data => {
    if (data.success) {
      alert('Senha resetada com sucesso');
    } else {
      alert('Erro: ' + data.error);
    }
  });
```

---

### 8. Health Check

#### `GET /health/`

**Descrição**: Endpoint de health check para monitoramento

**Permissão**: Pública (não requer autenticação)

**Resposta JSON (Sucesso):**
```json
{
  "status": "healthy",
  "timestamp": "2024-01-15T10:30:00.123456Z",
  "database": "connected"
}
```

**Resposta JSON (Erro):**
```json
{
  "status": "unhealthy",
  "timestamp": "2024-01-15T10:30:00.123456Z",
  "error": "Connection refused"
}
```

**Status HTTP:**
- `200`: Sistema saudável
- `500`: Sistema com problemas

**Exemplo de Uso:**
```javascript
fetch('/health/')
  .then(response => response.json())
  .then(data => {
    if (data.status === 'healthy') {
      // Sistema operacional
    } else {
      // Sistema com problemas: data.error
    }
  });
```

---

### 9. Listagens AJAX (CRUDs)

Todas exigem usuário autenticado com `password_changed=True` e perfil Admin (exceto as APIs de transações, já documentadas acima). Aceitam `page` e `per_page` (`10`, `20` ou `50`; padrão 20) e retornam `items` + `pagination`.

- `GET /categories/api/` — busca `search` por nome; itens com `id`, `name`, `is_pix`, `mandatory_proof`, `created_at`, `updated_at`, `is_active`
- `GET /fields/api/` — busca `search` por nome; itens com `id`, `name`, `church_count`, `created_at`, `updated_at`, `is_active`
- `GET /churches/api/` — filtros `search` (nome/pastor) e `field`; itens com `id`, `name`, `shepherd_name`, `field_name`, `address`, `is_active`
- `GET /shepherds/api/` — busca `search` por nome; itens com `id`, `name`, `church_count`, `first_start_date`, `last_end_date`, `is_active`, `has_contract`
- `GET /users/api/` — busca `search` (nome, email ou função); exclui `SYSTEM_HIDDEN_EMAIL`; itens com `id`, `full_name`, `email`, `role`, `role_display`, `fields`, `is_active`, `is_admin`, `is_self`, `can_manage`, `can_toggle_active`
- `GET /notifications/api/` — busca `search` (título/mensagem); apenas notificações do usuário logado; itens com `id`, `title`, `body`, `date`, `is_read`, `repeat`, `repeat_frequency_display`, `created_by_name`, `created_at`
- `GET /access-logs/api/` — filtros `search` (usuário), `date_from` e `date_to` (padrão: mês atual); exclui logs de `SYSTEM_HIDDEN_EMAIL`; itens com `id`, `created_at`, `user_name`, `description`, `action`, `action_display`

---

## Padrões de Resposta

### Listas AJAX (transações, categorias, etc.)
```json
{
  "items": [...],
  "pagination": {"current_page": 1, "total_pages": 5, "...": "..."}
}
```
A listagem de transações retorna `transactions`, `pagination` e `cash_registers` (totais por caixa).

### Ações (bulk, mark-read, reset)
```json
{
  "updated": 3
}
```
ou `{"success": true}` / `{"success": true, "message": "..."}` conforme o endpoint.

### Erro
```json
{
  "error": "Mensagem de erro"
}
```

### Status HTTP
- `200`: Sucesso
- `400`: Bad Request (dados inválidos)
- `403`: Forbidden (sem permissão)
- `404`: Not Found (recurso não encontrado)
- `405`: Method Not Allowed (método HTTP incorreto)
- `500`: Internal Server Error (erro interno)

---

## Autenticação

### CSRF Token

Todas as requisições POST requerem token CSRF. Como o cookie CSRF é HttpOnly (JS não consegue ler), use a meta tag presente em todas as páginas:

```javascript
function getCsrfToken() {
  return document.querySelector('meta[name="csrf-token"]').getAttribute('content');
}

fetch('/api/endpoint/', {
  method: 'POST',
  headers: {
    'X-CSRFToken': getCsrfToken()
  }
});
```

### Sessão

APIs que requerem autenticação verificam a sessão do usuário automaticamente via decorators Django.

---

## Filtros e Permissões

### Filtros Automáticos

As APIs aplicam filtros automaticamente baseados no role do usuário:

- **Admin**: Todos os dados
- **Tesoureiro**: Apenas seus dados
- **Supervisor**: Seus dados + dados de tesoureiros e supervisores dos mesmos campos

### Verificação de Permissões

APIs que acessam recursos específicos verificam permissões:

```python
# Exemplo: churches_by_field_api
if not request.user.fields.filter(pk=field.pk).exists():
    return JsonResponse({'error': 'Sem permissão'}, status=403)
```

---

## Exemplos de Integração

### Exemplo 1: Carregar Igrejas Dinamicamente

```javascript
// Quando campo é selecionado
document.getElementById('id_field').addEventListener('change', function() {
  const fieldId = this.value;
  
  fetch(`/api/churches/?field=${fieldId}`)
    .then(response => response.json())
    .then(data => {
      const churchSelect = document.getElementById('id_church');
      churchSelect.innerHTML = '<option value="">Selecione uma igreja</option>';
      
      data.churches.forEach(church => {
        const option = document.createElement('option');
        option.value = church.id;
        option.textContent = church.name;
        churchSelect.appendChild(option);
      });
    });
});
```

### Exemplo 2: Verificar Comprovante Obrigatório

```javascript
document.getElementById('id_category').addEventListener('change', function() {
  const categoryId = this.value;
  
  fetch(`/api/category/${categoryId}/`)
    .then(response => response.json())
    .then(data => {
      const proofField = document.getElementById('id_proof');
      
      if (data.mandatory_proof) {
        proofField.required = true;
        proofField.setAttribute('aria-required', 'true');
      } else {
        proofField.required = false;
        proofField.removeAttribute('aria-required');
      }
    });
});
```

### Exemplo 3: Paginação AJAX

```javascript
function loadTransactions(page = 1) {
  const params = new URLSearchParams({
    page: page,
    category: document.getElementById('id_category').value,
    type: document.getElementById('id_type').value
  });
  
  fetch(`/transactions/api/?${params}`)
    .then(response => response.json())
    .then(data => {
      // Renderizar transações
      renderTransactions(data.transactions);
      
      // Atualizar paginação (inclui sort)
      updatePagination(data.pagination);
      
      // Atualizar cards por caixa (window.updateCashRegisterCards)
      updateCashRegisterCards(data.cash_registers);
    });
}
```

---

## Boas Práticas

### 1. Tratamento de Erros
Sempre trate erros nas requisições:

```javascript
fetch('/api/endpoint/')
  .then(response => {
    if (!response.ok) {
      throw new Error('Erro na requisição');
    }
    return response.json();
  })
  .then(data => {
    // Processar dados
  })
  .catch(() => {
    // Mostrar mensagem de erro ao usuário (sem logs de debug no console)
  });
```

### 2. Validação de Dados
Valide dados antes de enviar:

```javascript
if (!fieldId || !churchId) {
  alert('Selecione campo e igreja');
  return;
}
```

### 3. Loading States
Mostre indicadores de carregamento:

```javascript
const button = document.getElementById('submit-btn');
button.disabled = true;
button.textContent = 'Carregando...';

fetch('/api/endpoint/')
  .then(response => response.json())
  .then(data => {
    // Processar
  })
  .finally(() => {
    button.disabled = false;
    button.textContent = 'Enviar';
  });
```

### 4. Cache de Requisições
Cache requisições frequentes quando apropriado:

```javascript
const cache = {};

function getCachedData(key, fetchFn) {
  if (cache[key]) {
    return Promise.resolve(cache[key]);
  }
  
  return fetchFn().then(data => {
    cache[key] = data;
    return data;
  });
}
```
