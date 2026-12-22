"""Schemas (o que a API recebe e devolve)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, StringConstraints, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.categorias import Categoria


# ----------------------------------------------------------------- Usuários
class UsuarioCadastro(BaseModel):
    nome: str = Field(min_length=2, max_length=100, examples=["Mary Silva"])
    email: EmailStr = Field(examples=["mary@email.com"])
    # bcrypt só aceita até 72 bytes, por isso o limite
    senha: str = Field(min_length=8, max_length=64, description="De 8 a 64 caracteres", examples=["minhasenha123"])
    tipo: Literal["cliente", "organizador"] = Field(default="cliente", description="Perfil da conta. Organizador já pode criar eventos.")
    codigo: str = Field(
        pattern=r"^\d{6}$",
        description="Código de 6 dígitos enviado para o e-mail por `POST /auth/cadastro/codigo`",
        examples=["123456"],
    )
    aceito_termos: bool = Field(description="Precisa ser true: aceite dos termos de uso e da política de privacidade")

    @field_validator("aceito_termos")
    @classmethod
    def precisa_aceitar(cls, valor: bool) -> bool:
        if not valor:
            raise ValueError("É preciso aceitar os termos de uso e a política de privacidade")
        return valor


class PedirCodigo(BaseModel):
    email: EmailStr = Field(examples=["mary@email.com"])


class CodigoEnviado(BaseModel):
    mensagem: str
    expira_em_minutos: int
    reenviar_em_segundos: int
    enviado_por: Literal["email", "terminal"] = Field(
        description="`terminal` quando o backend está sem SMTP (ambiente de testes)"
    )


class UsuarioLogin(BaseModel):
    email: EmailStr = Field(examples=["mary@email.com"])
    senha: str = Field(examples=["minhasenha123"])


class UsuarioResposta(BaseModel):
    # A resposta NUNCA inclui a senha nem o hash
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    email: EmailStr
    tipo: str
    organizador_status: str | None = Field(
        default=None,
        description="Pedido para ser organizador: `pendente`, `aprovado` ou `recusado`. Nulo para quem não pediu.",
    )
    foto_url: str | None = Field(
        default=None, description="Caminho da foto de perfil na API (some o endereço da API na frente), ou nulo"
    )


class UsuarioAdmin(UsuarioResposta):
    criado_em: datetime
    ativo: bool = True


class ExcluirConta(BaseModel):
    senha: str = Field(min_length=1, max_length=64, description="Senha atual, para confirmar")


class ResumoAdmin(BaseModel):
    contas_por_tipo: dict[str, int] = Field(description="Contas ativas por perfil (cliente, organizador, admin)")
    contas_desativadas: int
    organizadores_pendentes: int
    novas_contas_7_dias: int
    eventos_por_status: dict[str, int]
    ingressos_vendidos: int = Field(description="Ingressos pagos e não cancelados, sem os eventos cancelados")
    receita: Decimal = Field(description="Soma do preço pago desses ingressos (eventos cancelados não entram)")
    receita_por_situacao: dict[str, Decimal] = Field(
        default={}, description="Receita separada por situação do evento: publicado (à venda), encerrado e rascunho"
    )


class EventoAdmin(BaseModel):
    id: int
    titulo: str
    status: str
    data_hora: datetime
    local: str
    organizador: str
    organizador_email: str
    ingressos_vendidos: int


class EsqueciSenha(BaseModel):
    email: EmailStr = Field(examples=["mary@email.com"])


class RedefinirSenha(BaseModel):
    token: str = Field(min_length=20, max_length=200, description="Token recebido no link")
    nova_senha: str = Field(min_length=8, max_length=64, description="De 8 a 64 caracteres")


class AtualizarConta(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nome: str = Field(min_length=2, max_length=100, examples=["Mary Silva"])


class TrocarSenha(BaseModel):
    senha_atual: str = Field(min_length=1, max_length=64)
    nova_senha: str = Field(min_length=8, max_length=64, description="De 8 a 64 caracteres")


class TransferirIngresso(BaseModel):
    email: EmailStr = Field(description="E-mail da conta que vai receber o ingresso", examples=["amiga@email.com"])


class Mensagem(BaseModel):
    mensagem: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ------------------------------------------------------- Tipos de ingresso
class TipoIngressoCriar(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nome: str = Field(min_length=1, max_length=80, examples=["Pista"])
    preco: Decimal = Field(ge=0, max_digits=10, decimal_places=2, examples=["50.00"])
    quantidade_total: int = Field(gt=0, examples=[200])
    vendas_inicio: datetime | None = Field(default=None, description="Quando a venda abre (nulo = já aberta)")
    vendas_fim: datetime | None = Field(default=None, description="Quando a venda fecha (nulo = até o evento)")


class TipoIngressoAtualizar(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nome: str | None = Field(default=None, min_length=1, max_length=80)
    preco: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    quantidade_total: int | None = Field(default=None, gt=0)
    vendas_inicio: datetime | None = Field(default=None, description="Envie null para tirar")
    vendas_fim: datetime | None = Field(default=None, description="Envie null para tirar")


class TipoIngressoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    evento_id: int
    nome: str
    preco: Decimal
    quantidade_total: int
    quantidade_vendida: int
    disponiveis: int
    vendas_inicio: datetime | None = None
    vendas_fim: datetime | None = None
    situacao_venda: Literal["em_breve", "aberta", "encerrada"] = Field(
        default="aberta", description="Pelo período de venda; não considera se está esgotado"
    )


# ------------------------------------------------------------------- Cupons
CodigoCupom = Annotated[
    str,
    BeforeValidator(lambda v: v.strip().upper() if isinstance(v, str) else v),
    Field(pattern=r"^[A-Z0-9_-]{3,30}$", description="3 a 30 letras sem acento, números, - ou _", examples=["AMIGOS10"]),
]


class CupomCriar(BaseModel):
    codigo: CodigoCupom
    tipo: Literal["percentual", "valor"] = Field(description="`percentual` (%) ou `valor` (R$)")
    valor: Decimal = Field(gt=0, max_digits=10, decimal_places=2, examples=["10"])
    limite_usos: int | None = Field(
        default=None, gt=0, le=1_000_000, description="Quantas vezes pode ser usado, uma por conta (nulo = sem limite)"
    )
    valido_ate: datetime | None = Field(default=None, description="Nulo = até o evento")

    @model_validator(mode="after")
    def percentual_ate_100(self):
        if self.tipo == "percentual" and self.valor > 100:
            raise ValueError("O desconto em porcentagem vai até 100%")
        return self


class CupomAtualizar(BaseModel):
    limite_usos: int | None = Field(default=None, gt=0, le=1_000_000, description="Envie null para tirar o limite")
    valido_ate: datetime | None = Field(default=None, description="Envie null para tirar a validade")
    ativo: bool | None = None


class CupomResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    tipo: str
    valor: Decimal
    limite_usos: int | None
    usos: int
    valido_ate: datetime | None
    ativo: bool


class CupomConferir(BaseModel):
    codigo: CodigoCupom


class CupomConferido(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    codigo: str
    tipo: str
    valor: Decimal


# ------------------------------------------------------------------ Eventos
class EventoCriar(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    titulo: str = Field(min_length=3, max_length=150, examples=["Festival de Verão"])
    descricao: str | None = Field(default=None, examples=["Dois dias de música ao vivo"])
    local: str = Field(min_length=2, max_length=200, examples=["Praia de Pajuçara, Maceió"])
    # Sem fuso informado, assume horário de Brasília (-03:00)
    data_hora: datetime = Field(examples=["2027-03-20T20:00:00"])
    categoria: Categoria | None = Field(default=None, description="Veja GET /eventos/categorias")
    limite_por_pessoa: int = Field(default=10, ge=1, le=10, description="Ingressos que cada conta pode ter no evento")


class EventoAtualizar(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    titulo: str | None = Field(default=None, min_length=3, max_length=150)
    descricao: str | None = None
    local: str | None = Field(default=None, min_length=2, max_length=200)
    data_hora: datetime | None = None
    status: Literal["rascunho", "publicado", "cancelado", "encerrado"] | None = None
    categoria: Categoria | None = Field(default=None, description="Envie null para tirar a categoria")
    limite_por_pessoa: int | None = Field(default=None, ge=1, le=10)


class EventoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organizador_id: int
    titulo: str
    descricao: str | None
    local: str
    data_hora: datetime
    status: str
    categoria: str | None = None
    limite_por_pessoa: int = Field(default=10, description="Ingressos que cada conta pode ter no evento")
    organizador_nome: str | None = Field(default=None, description="Nome de quem organiza (veja GET /organizadores/{id})")
    capa_url: str | None = Field(
        default=None, description="Caminho da imagem de capa na API (some o endereço da API na frente), ou nulo"
    )
    tipos_ingresso: list[TipoIngressoResposta] = []


class OrganizadorResumo(BaseModel):
    """O que qualquer visitante vê do organizador (sem e-mail)."""
    model_config = ConfigDict(from_attributes=True)

    nome: str
    foto_url: str | None = Field(
        default=None, description="Caminho da foto de perfil na API (some o endereço da API na frente), ou nulo"
    )


class EventoDetalhe(EventoResposta):
    organizador: OrganizadorResumo


# ------------------------------------------------------ Pedidos e ingressos
NomeConvidado = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


class ItemPedido(BaseModel):
    tipo_ingresso_id: int = Field(description="ID do tipo de ingresso (veja em `tipos_ingresso` do evento)", examples=[1])
    quantidade: int = Field(ge=1, le=10, description="De 1 a 10 por tipo de ingresso", examples=[2])
    convidados: list[NomeConvidado] = Field(
        default=[], max_length=10,
        description="Nome de quem vai usar cada ingresso. Em cada compra, só um ingresso por evento pode ficar sem nome (o seu).",
        examples=[["Ana Souza"]],
    )


class PedidoCriar(BaseModel):
    itens: list[ItemPedido] = Field(min_length=1, max_length=10)
    cupom: CodigoCupom | None = Field(default=None, description="Código de desconto: um por conta em cada evento, vale em um ingresso")


class EventoMini(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    titulo: str
    local: str
    data_hora: datetime
    status: str


class TipoIngressoMini(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    preco: Decimal
    evento: EventoMini


class IngressoDetalhe(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo_qr: UUID
    status: str
    usado_em: datetime | None
    preco_pago: Decimal = Field(description="Preço pago na compra (não muda se o organizador alterar o preço depois)")
    nome_convidado: str | None = Field(default=None, description="Para quem é o ingresso, quando não é de quem o tem na conta")
    cancelavel_ate: datetime | None = Field(
        default=None, description="Até quando quem comprou pode cancelar este ingresso (nulo = não pode)"
    )
    tipo_ingresso: TipoIngressoMini


class IngressoTransferido(BaseModel):
    """Ingresso que saiu da conta. Sem o código QR: o novo é só de quem recebeu."""
    ingresso_id: int
    tipo_ingresso: TipoIngressoMini
    preco_pago: Decimal
    para: str | None = Field(description="E-mail de quem recebeu (nulo se a conta foi excluída)")
    transferido_em: datetime


class PedidoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    valor_total: Decimal = Field(description="Valor pago, já com o desconto")
    desconto: Decimal = Decimal("0")
    cupom_codigo: str | None = None
    status: str
    criado_em: datetime
    ingressos: list[IngressoDetalhe]


class ValidarIngresso(BaseModel):
    codigo_qr: UUID = Field(description="Código lido do QR Code do ingresso", examples=["cc86d473-37d5-4ca0-a2b0-33ebf6679272"])
    evento_id: int | None = Field(
        default=None,
        description="Evento que está sendo validado na portaria. Se informado, ingressos de outros eventos são recusados.",
    )


class EntradaRecente(BaseModel):
    nome: str = Field(description="Nome de quem tem o ingresso")
    tipo: str
    usado_em: datetime
    foto_url: str | None = Field(default=None, description="Foto de quem tem o ingresso (nula se for de um convidado)")


class Placar(BaseModel):
    evento_id: int
    titulo: str
    entraram: int = Field(description="Ingressos já validados na entrada")
    total: int = Field(description="Ingressos vendidos e não cancelados")
    ultimas: list[EntradaRecente] = Field(default=[], description="Últimas entradas, da mais recente para a mais antiga")


class ValidacaoResposta(BaseModel):
    mensagem: str
    dono: str = Field(description="Nome de quem tem o ingresso (para conferir na portaria)")
    convidado: str | None = Field(default=None, description="Nome do convidado, se o ingresso for para outra pessoa")
    foto_url: str | None = Field(default=None, description="Foto de quem tem o ingresso (nula se for de um convidado)")
    ingresso: IngressoDetalhe
    placar: Placar


class Comprador(BaseModel):
    ingresso_id: int
    codigo: str = Field(description="Começo do código do QR (para conferir)")
    tipo: str
    preco_pago: Decimal
    status: str
    usado_em: datetime | None
    comprado_em: datetime
    nome: str = Field(description="Quem tem o ingresso agora")
    convidado: str | None = Field(default=None, description="Para quem é o ingresso, se foi comprado para outra pessoa")
    email: str
    comprado_por: str | None = Field(default=None, description="Quem comprou, se o ingresso foi transferido")
    foto_url: str | None = Field(default=None, description="Foto de quem tem o ingresso (nula se for de um convidado)")


# ---------------------------------------------------------------- Relatórios
class ResumoEvento(BaseModel):
    evento_id: int
    titulo: str
    data_hora: datetime
    status: str
    ingressos_vendidos: int = Field(description="Ingressos vendidos e não cancelados")
    ingressos_cancelados: int = Field(default=0, description="Ingressos cancelados (ex.: evento cancelado)")
    lista_espera: int = Field(default=0, description="Pessoas esperando vaga (ainda não avisadas)")
    nota_media: float | None = Field(default=None, description="Média das avaliações (1 a 5)")
    total_avaliacoes: int = 0
    capacidade: int
    ingressos_usados: int  # já passaram pela validação na entrada
    receita: Decimal
    ocupacao: float  # % da capacidade vendida


class RelatorioTipo(BaseModel):
    tipo_ingresso_id: int
    nome: str
    preco: Decimal = Field(description="Preço ATUAL do tipo de ingresso")
    quantidade_total: int
    quantidade_vendida: int = Field(description="Ingressos vendidos e não cancelados")
    ingressos_cancelados: int = 0
    ingressos_usados: int
    receita: Decimal = Field(description="Soma do preço pago nos ingressos vendidos (sem os cancelados)")


class VendaDia(BaseModel):
    data: date
    ingressos: int
    receita: Decimal


class RelatorioEvento(BaseModel):
    evento: ResumoEvento
    tipos: list[RelatorioTipo]
    vendas_por_dia: list[VendaDia]


class RelatorioGeral(BaseModel):
    ingressos_vendidos: int
    ingressos_cancelados: int = 0
    ingressos_usados: int
    receita: Decimal
    eventos: list[ResumoEvento]


class SituacaoListaEspera(BaseModel):
    na_lista: bool = Field(description="Se a pessoa está esperando uma vaga neste evento")


class SituacaoSeguir(BaseModel):
    seguindo: bool
    seguidores: int


class OrganizadorPublico(BaseModel):
    id: int
    nome: str
    foto_url: str | None = Field(
        default=None, description="Caminho da foto de perfil na API (some o endereço da API na frente), ou nulo"
    )
    organizador_desde: datetime
    eventos: list["EventoResposta"] = Field(description="Próximos eventos publicados")
    eventos_realizados: int = Field(description="Eventos que já aconteceram")
    nota_media: float | None = Field(default=None, description="Média das avaliações de todos os eventos (1 a 5)")
    total_avaliacoes: int = 0
    seguidores: int = 0
    seguindo: bool = Field(default=False, description="Se quem está logado segue este organizador")


class AvaliacaoEnviar(BaseModel):
    nota: int = Field(ge=1, le=5, description="De 1 a 5")
    comentario: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = Field(
        default=None, description="Opcional, até 500 caracteres"
    )

    @field_validator("comentario")
    @classmethod
    def vazio_vira_nulo(cls, valor):
        return valor or None


class AvaliacaoPublica(BaseModel):
    id: int
    nome: str = Field(description="Só o primeiro nome de quem avaliou")
    nota: int
    comentario: str | None
    criado_em: datetime


class AvaliacoesEvento(BaseModel):
    media: float | None = Field(description="Média das notas, com uma casa (nula se ninguém avaliou)")
    total: int
    avaliacoes: list[AvaliacaoPublica] = Field(description="As 50 mais recentes")
    pode_avaliar: bool = Field(description="Se quem está logado entrou no evento e pode avaliar")
    minha: AvaliacaoEnviar | None = Field(default=None, description="A avaliação de quem está logado, se já avaliou")


class CategoriaInfo(BaseModel):
    valor: str = Field(examples=["show"])
    nome: str = Field(examples=["Shows e música"])
