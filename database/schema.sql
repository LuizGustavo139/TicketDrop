-- =====================================================
-- TicketDrop - Banco de dados (PostgreSQL)
--
-- ATENÇÃO: quem cria e atualiza as tabelas agora é o Alembic
-- (backend/migrations). Para um banco novo, rode, de dentro de backend/:
--     alembic upgrade head
--
-- Este arquivo é só uma REFERÊNCIA de como o banco fica depois de todas
-- as migrações. Se mesmo assim criar o banco por ele, avise o Alembic
-- de que está tudo aplicado:
--     alembic stamp head
-- =====================================================

-- -----------------------------------------------------
-- Usuários (clientes, organizadores e administradores)
-- -----------------------------------------------------
CREATE TABLE usuarios (
  id                  INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nome                VARCHAR(100) NOT NULL,
  email               VARCHAR(150) NOT NULL UNIQUE,
  senha_hash          VARCHAR(255) NOT NULL,            -- nunca guardar a senha pura
  tipo                VARCHAR(20)  NOT NULL DEFAULT 'cliente'
                      CONSTRAINT usuarios_tipo_check
                      CHECK (tipo IN ('cliente', 'organizador', 'admin')),
  criado_em           TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
  -- Pedido para ser organizador: fica 'pendente' até um admin aprovar
  organizador_status  VARCHAR(20)
                      CONSTRAINT usuarios_organizador_status_check
                      CHECK (organizador_status IN ('pendente', 'aprovado', 'recusado')),
  -- Tokens de login emitidos antes disso deixam de valer
  senha_alterada_em   TIMESTAMPTZ,
  -- Parte aleatória do endereço da foto de perfil (nulo = sem foto)
  foto_chave          UUID UNIQUE,
  -- Falso = conta desativada pelo administrador
  ativo               BOOLEAN NOT NULL DEFAULT TRUE,
  -- Quando aceitou os termos de uso e a política de privacidade
  termos_aceitos_em   TIMESTAMPTZ,
  -- Quando a pessoa excluiu a conta (nome e e-mail apagados)
  excluido_em         TIMESTAMPTZ
);

CREATE INDEX idx_usuarios_organizador_status ON usuarios (organizador_status)
  WHERE organizador_status IS NOT NULL;

-- -----------------------------------------------------
-- Eventos (criados por organizadores)
-- -----------------------------------------------------
CREATE TABLE eventos (
  id              INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organizador_id  INT NOT NULL REFERENCES usuarios(id),
  titulo          VARCHAR(150) NOT NULL,
  descricao       TEXT,
  local           VARCHAR(200) NOT NULL,
  data_hora       TIMESTAMPTZ  NOT NULL,
  status          VARCHAR(20)  NOT NULL DEFAULT 'rascunho'
                  CHECK (status IN ('rascunho', 'publicado', 'cancelado', 'encerrado')),
  criado_em       TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
  -- Quando a capa foi trocada pela última vez (nulo = sem capa)
  capa_atualizada_em TIMESTAMPTZ,
  -- Quando os seguidores do organizador foram avisados da publicação (nulo = ainda não)
  seguidores_avisados_em TIMESTAMPTZ,
  -- Categoria (veja backend/app/categorias.py); nulo = sem categoria
  -- Quantos ingressos cada conta pode ter no evento, somando todas as compras
  limite_por_pessoa INT NOT NULL DEFAULT 10
                  CONSTRAINT eventos_limite_por_pessoa_check CHECK (limite_por_pessoa BETWEEN 1 AND 10),
  categoria       VARCHAR(20)
                  CONSTRAINT eventos_categoria_check
                  CHECK (categoria IN ('show', 'festa', 'teatro', 'comedia', 'esporte', 'curso', 'infantil', 'outro'))
);

CREATE INDEX idx_eventos_data   ON eventos (data_hora);
CREATE INDEX idx_eventos_status ON eventos (status);
CREATE INDEX idx_eventos_categoria ON eventos (categoria);

-- -----------------------------------------------------
-- Tipos/lotes de ingresso de cada evento (pista, VIP...)
-- -----------------------------------------------------
CREATE TABLE tipos_ingresso (
  id                  INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  evento_id           INT NOT NULL REFERENCES eventos(id) ON DELETE CASCADE,
  nome                VARCHAR(80)   NOT NULL,
  preco               NUMERIC(10,2) NOT NULL CHECK (preco >= 0),
  quantidade_total    INT NOT NULL CHECK (quantidade_total > 0),
  quantidade_vendida  INT NOT NULL DEFAULT 0 CHECK (quantidade_vendida >= 0),
  -- Período de venda do lote (nulo = sem limite daquele lado)
  vendas_inicio       TIMESTAMPTZ,
  vendas_fim          TIMESTAMPTZ,
  CONSTRAINT tipos_ingresso_periodo_check CHECK (vendas_fim > vendas_inicio),
  CONSTRAINT ck_nao_vender_alem_do_estoque
    CHECK (quantidade_vendida <= quantidade_total)
);

CREATE INDEX idx_tipos_evento ON tipos_ingresso (evento_id);

-- -----------------------------------------------------
-- Quem segue cada organizador
-- -----------------------------------------------------
CREATE TABLE seguidores (
  id              INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  organizador_id  INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  usuario_id      INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  criado_em       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT seguidores_organizador_usuario_key UNIQUE (organizador_id, usuario_id),
  CONSTRAINT seguidores_nao_segue_a_si_check CHECK (organizador_id <> usuario_id)
);

CREATE INDEX idx_seguidores_usuario ON seguidores (usuario_id);

-- -----------------------------------------------------
-- Avaliações dos eventos (só de quem entrou)
-- -----------------------------------------------------
CREATE TABLE avaliacoes (
  id             INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  evento_id      INT NOT NULL REFERENCES eventos(id) ON DELETE CASCADE,
  usuario_id     INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  nota           SMALLINT NOT NULL CONSTRAINT avaliacoes_nota_check CHECK (nota BETWEEN 1 AND 5),
  comentario     VARCHAR(500),
  criado_em      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  atualizado_em  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT avaliacoes_evento_usuario_key UNIQUE (evento_id, usuario_id)
);

-- -----------------------------------------------------
-- Lista de espera de eventos esgotados
-- -----------------------------------------------------
CREATE TABLE lista_espera (
  id          INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  evento_id   INT NOT NULL REFERENCES eventos(id) ON DELETE CASCADE,
  usuario_id  INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  criado_em   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  avisado_em  TIMESTAMPTZ,                              -- quando recebeu o aviso de vaga
  CONSTRAINT lista_espera_evento_usuario_key UNIQUE (evento_id, usuario_id)
);

-- -----------------------------------------------------
-- Cupons de desconto de cada evento
-- -----------------------------------------------------
CREATE TABLE cupons (
  id           INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  evento_id    INT NOT NULL REFERENCES eventos(id) ON DELETE CASCADE,
  codigo       VARCHAR(30) NOT NULL,                    -- sempre em maiúsculas
  tipo         VARCHAR(20) NOT NULL                     -- valor = desconto em R$
               CONSTRAINT cupons_tipo_check CHECK (tipo IN ('percentual', 'valor')),
  valor        NUMERIC(10,2) NOT NULL,
  limite_usos  INT CONSTRAINT cupons_limite_check CHECK (limite_usos > 0),
  usos         INT NOT NULL DEFAULT 0 CONSTRAINT cupons_usos_check CHECK (usos >= 0),
  valido_ate   TIMESTAMPTZ,
  ativo        BOOLEAN NOT NULL DEFAULT TRUE,
  criado_em    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT cupons_evento_codigo_key UNIQUE (evento_id, codigo),
  CONSTRAINT cupons_valor_check
    CHECK (valor > 0 AND (tipo <> 'percentual' OR valor <= 100))
);

-- -----------------------------------------------------
-- Pedidos (uma compra pode ter vários ingressos)
-- -----------------------------------------------------
CREATE TABLE pedidos (
  id           INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  usuario_id   INT NOT NULL REFERENCES usuarios(id),
  valor_total  NUMERIC(10,2) NOT NULL,
  status       VARCHAR(20) NOT NULL DEFAULT 'pendente'
               CHECK (status IN ('pendente', 'pago', 'cancelado')),
  criado_em    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  -- Cupom usado e quanto ele descontou (o valor_total já vem com o desconto)
  cupom_id     INT REFERENCES cupons(id),
  desconto     NUMERIC(10,2) NOT NULL DEFAULT 0
               CONSTRAINT pedidos_desconto_check CHECK (desconto >= 0)
);

CREATE INDEX idx_pedidos_cupom ON pedidos (cupom_id) WHERE cupom_id IS NOT NULL;

CREATE INDEX idx_pedidos_usuario ON pedidos (usuario_id);

-- -----------------------------------------------------
-- Ingressos (cada um com QR Code único)
-- -----------------------------------------------------
CREATE TABLE ingressos (
  id                INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  pedido_id         INT NOT NULL REFERENCES pedidos(id),
  tipo_ingresso_id  INT NOT NULL REFERENCES tipos_ingresso(id),
  codigo_qr         UUID NOT NULL UNIQUE DEFAULT gen_random_uuid(),
  status            VARCHAR(20) NOT NULL DEFAULT 'valido'
                    CHECK (status IN ('valido', 'usado', 'cancelado')),
  usado_em          TIMESTAMPTZ,
  -- Preço no momento da compra (o relatório usa este valor, não o preço atual)
  preco_pago        NUMERIC(10,2) NOT NULL
                    CONSTRAINT ingressos_preco_pago_check CHECK (preco_pago >= 0),
  -- Quem tem o ingresso agora (começa como quem comprou; muda numa transferência)
  dono_id           INT NOT NULL REFERENCES usuarios(id),
  -- Nome de quem vai usar o ingresso, quando não é quem comprou
  nome_convidado    VARCHAR(100)
);

CREATE INDEX idx_ingressos_pedido ON ingressos (pedido_id);
CREATE INDEX idx_ingressos_dono ON ingressos (dono_id);

-- -----------------------------------------------------
-- Tentativas de login erradas (contra força bruta)
-- -----------------------------------------------------
CREATE TABLE falhas_login (
  id         INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email      VARCHAR(150) NOT NULL,
  ip         VARCHAR(45),
  criado_em  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_falhas_login_email ON falhas_login (email, criado_em);
CREATE INDEX idx_falhas_login_ip    ON falhas_login (ip, criado_em);

-- -----------------------------------------------------
-- Links de "esqueci minha senha" (só o hash do token)
-- -----------------------------------------------------
CREATE TABLE redefinicoes_senha (
  id          INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  usuario_id  INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
  token_hash  CHAR(64) NOT NULL UNIQUE,
  expira_em   TIMESTAMPTZ NOT NULL,
  usado_em    TIMESTAMPTZ,
  criado_em   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_redefinicoes_usuario ON redefinicoes_senha (usuario_id, criado_em);

-- -----------------------------------------------------
-- Códigos de verificação do e-mail (cadastro)
-- A conta só é criada com o código certo. Só o hash fica guardado.
-- -----------------------------------------------------
CREATE TABLE verificacoes_email (
  id           INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email        VARCHAR(150) NOT NULL,
  codigo_hash  CHAR(64) NOT NULL,
  tentativas   INT NOT NULL DEFAULT 0,
  expira_em    TIMESTAMPTZ NOT NULL,
  usado_em     TIMESTAMPTZ,
  criado_em    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_verificacoes_email ON verificacoes_email (email, criado_em);

-- -----------------------------------------------------
-- Histórico de transferências de ingresso entre contas
-- -----------------------------------------------------
CREATE TABLE transferencias (
  id              INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  ingresso_id     INT NOT NULL REFERENCES ingressos(id),
  de_usuario_id   INT NOT NULL REFERENCES usuarios(id),
  para_usuario_id INT NOT NULL REFERENCES usuarios(id),
  criado_em       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_transferencias_ingresso ON transferencias (ingresso_id);

-- -----------------------------------------------------
-- Imagem de capa dos eventos (fica no banco porque o disco
-- do Render gratuito é apagado a cada deploy)
-- -----------------------------------------------------
CREATE TABLE capas_evento (
  evento_id  INT PRIMARY KEY REFERENCES eventos(id) ON DELETE CASCADE,
  tipo       VARCHAR(20) NOT NULL
             CHECK (tipo IN ('image/jpeg', 'image/png', 'image/webp')),
  conteudo   BYTEA NOT NULL
);

-- -----------------------------------------------------
-- Foto de perfil dos usuários (no banco, como as capas)
-- -----------------------------------------------------
CREATE TABLE fotos_usuario (
  usuario_id  INT PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
  tipo        VARCHAR(20) NOT NULL
              CHECK (tipo IN ('image/jpeg', 'image/png', 'image/webp')),
  conteudo    BYTEA NOT NULL
);
