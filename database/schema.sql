-- =====================================================
-- Sistema de Ingressos - Banco de dados (PostgreSQL)
-- Salvar em: database/schema.sql
--
-- Antes de rodar: crie o banco "sistema_ingresso" no pgAdmin
-- (Databases > Create > Database) e abra o Query Tool nele.
-- =====================================================

-- -----------------------------------------------------
-- Usuários (clientes e organizadores)
-- -----------------------------------------------------
CREATE TABLE usuarios (
  id          INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nome        VARCHAR(100) NOT NULL,
  email       VARCHAR(150) NOT NULL UNIQUE,
  senha_hash  VARCHAR(255) NOT NULL,            -- nunca guardar a senha pura
  tipo        VARCHAR(20)  NOT NULL DEFAULT 'cliente'
              CHECK (tipo IN ('cliente', 'organizador')),
  criado_em   TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
);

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
  criado_em       TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_eventos_data   ON eventos (data_hora);
CREATE INDEX idx_eventos_status ON eventos (status);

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
  CONSTRAINT ck_nao_vender_alem_do_estoque
    CHECK (quantidade_vendida <= quantidade_total)
);

CREATE INDEX idx_tipos_evento ON tipos_ingresso (evento_id);

-- -----------------------------------------------------
-- Pedidos (uma compra pode ter vários ingressos)
-- -----------------------------------------------------
CREATE TABLE pedidos (
  id           INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  usuario_id   INT NOT NULL REFERENCES usuarios(id),
  valor_total  NUMERIC(10,2) NOT NULL,
  status       VARCHAR(20) NOT NULL DEFAULT 'pendente'
               CHECK (status IN ('pendente', 'pago', 'cancelado')),
  criado_em    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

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
  usado_em          TIMESTAMPTZ
);

CREATE INDEX idx_ingressos_pedido ON ingressos (pedido_id);

-- =====================================================
-- EXEMPLO: compra segura (para usar depois no back-end)
-- Trava a linha do lote para dois clientes não comprarem
-- o último ingresso ao mesmo tempo.
-- =====================================================
--
-- BEGIN;
--
-- SELECT quantidade_total - quantidade_vendida AS disponiveis
--   FROM tipos_ingresso
--  WHERE id = 1
--    FOR UPDATE;
--
-- -- se disponiveis >= quantidade pedida:
-- UPDATE tipos_ingresso
--    SET quantidade_vendida = quantidade_vendida + 2
--  WHERE id = 1;
--
-- WITH novo_pedido AS (
--   INSERT INTO pedidos (usuario_id, valor_total, status)
--   VALUES (1, 200.00, 'pago')
--   RETURNING id
-- )
-- INSERT INTO ingressos (pedido_id, tipo_ingresso_id)
-- SELECT id, 1 FROM novo_pedido, generate_series(1, 2);
--
-- COMMIT;   -- ou ROLLBACK em caso de erro
