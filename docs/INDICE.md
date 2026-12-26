# Índice da Documentação

## Documentação Completa do Nations Flow

Este diretório contém a documentação completa do sistema Nations Flow. Use este índice para navegar pelos documentos.

## Documentos Principais

### 1. [README.md](README.md)
**Visão geral do projeto**
- Introdução ao sistema
- Tecnologias utilizadas
- Estrutura do projeto (pacotes internos `views/`, `forms/`, `admin/`, `urls/`)
- Funcionalidades principais (incluindo visualizador de comprovantes e PWA)
- Links para outros documentos

### 2. [ARQUITETURA.md](ARQUITETURA.md)
**Arquitetura e estrutura técnica**
- Visão geral da arquitetura
- Estrutura de camadas
- Padrões de design
- Fluxo de requisições
- Sistema de cache
- Segurança
- Performance
- Deploy e infraestrutura

### 3. [MODELS.md](MODELS.md)
**Modelos de dados**
- Descrição detalhada de todos os modelos
- Campos e relacionamentos
- Validações e regras de negócio
- Índices e performance
- Migrações

### 4. [VIEWS.md](VIEWS.md)
**Views e controllers**
- Todas as views do sistema
- Organização das rotas no pacote `app/urls/`
- Rotas e permissões
- Funcionalidades de cada view
- Padrões de resposta
- Tratamento de erros
- Otimizações

### 5. [FORMS.md](FORMS.md)
**Formulários**
- Descrição de todos os formulários
- Validações customizadas
- Widgets personalizados
- Integração com views
- Boas práticas

### 6. [PERMISSOES.md](PERMISSOES.md)
**Sistema de permissões**
- Roles e funções
- Decorators de permissão
- Controle de acesso por campo
- Middleware de acesso
- Proteções especiais
- Exemplos de uso

### 7. [API.md](API.md)
**APIs e endpoints**
- Endpoints de API disponíveis
- Parâmetros e respostas
- Exemplos de uso
- Padrões de resposta
- Autenticação
- Boas práticas

### 8. [DEPLOY.md](DEPLOY.md)
**Deploy e configuração**
- Deploy com Docker
- Desenvolvimento local
- Variáveis de ambiente
- Configuração do Nginx
- Tarefas agendadas
- Backup
- Monitoramento
- Troubleshooting

### 9. [COMANDOS.md](COMANDOS.md)
**Comandos de gerenciamento**
- Comandos Django padrão
- Comandos customizados
- Testes e lint
- Comandos Docker
- Exemplos de uso

## Guia de Navegação Rápida

### Para Desenvolvedores Novos
1. Comece com [README.md](README.md) para visão geral
2. Leia [ARQUITETURA.md](ARQUITETURA.md) para entender a estrutura
3. Consulte [MODELS.md](MODELS.md) para entender os dados
4. Veja [VIEWS.md](VIEWS.md) para entender a lógica de negócio

### Para Configurar o Sistema
1. [DEPLOY.md](DEPLOY.md) - Guia completo de deploy
2. [COMANDOS.md](COMANDOS.md) - Comandos necessários

### Para Entender Funcionalidades
1. [PERMISSOES.md](PERMISSOES.md) - Sistema de acesso
2. [API.md](API.md) - Endpoints disponíveis
3. [FORMS.md](FORMS.md) - Validações e formulários

## Tópicos por Categoria

### Backend
- [MODELS.md](MODELS.md) - Estrutura de dados
- [VIEWS.md](VIEWS.md) - Lógica de negócio
- [FORMS.md](FORMS.md) - Validações
- [PERMISSOES.md](PERMISSOES.md) - Controle de acesso

### Frontend/APIs
- [API.md](API.md) - Endpoints AJAX
- [VIEWS.md](VIEWS.md) - Views que retornam HTML

### Infraestrutura
- [ARQUITETURA.md](ARQUITETURA.md) - Arquitetura técnica
- [DEPLOY.md](DEPLOY.md) - Deploy e configuração
- [COMANDOS.md](COMANDOS.md) - Comandos de gerenciamento

## Busca Rápida

### Procurando por...
- **Como funciona X?** → [ARQUITETURA.md](ARQUITETURA.md) ou [VIEWS.md](VIEWS.md)
- **Quais são os modelos?** → [MODELS.md](MODELS.md)
- **Como fazer deploy?** → [DEPLOY.md](DEPLOY.md)
- **Quais APIs existem?** → [API.md](API.md)
- **Como funcionam permissões?** → [PERMISSOES.md](PERMISSOES.md)
- **Quais comandos usar?** → [COMANDOS.md](COMANDOS.md)

## Notas

- Todos os documentos estão em português
- Código de exemplo está incluído quando relevante
- Links entre documentos facilitam navegação
- Documentação atualizada conforme o código

## Atualizações

Esta documentação reflete o estado atual do código. Para atualizações:
1. Revise os documentos relevantes
2. Atualize exemplos de código se necessário
3. Mantenha consistência entre documentos
