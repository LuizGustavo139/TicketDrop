import html
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import email as correio
from app.config import settings
from app.database import get_db
from app.deps import get_usuario_atual
from app.models import Evento, Ingresso, Pedido, TipoIngresso, Usuario
from app.schemas import PedidoCriar, PedidoResposta
from app.utils import com_fuso, formatar_brl, formatar_data_br
from app.vendas import buscar_cupom, preco_com_cupom

router = APIRouter(prefix="/pedidos", tags=["Pedidos"])

MAX_POR_TIPO = 10  # por compra, em cada tipo de ingresso
# O limite por pessoa em cada evento é escolhido pelo organizador (eventos.limite_por_pessoa)

# Carrega o pedido já com ingressos, tipos, eventos e cupom (evita consultas extras na resposta)
_CARREGAR_TUDO = (
    selectinload(Pedido.ingressos)
    .selectinload(Ingresso.tipo_ingresso)
    .selectinload(TipoIngresso.evento),
    selectinload(Pedido.cupom),
)


def _carregar_pedido(db: Session, pedido_id: int) -> Pedido:
    return db.scalars(
        select(Pedido)
        .options(*_CARREGAR_TUDO)
        .where(Pedido.id == pedido_id)
        .execution_options(populate_existing=True)
    ).one()


@router.post(
    "",
    response_model=PedidoResposta,
    status_code=201,
    summary="Comprar ingressos",
    responses={
        401: {"description": "Token inválido ou expirado"},
        404: {"description": "Tipo de ingresso não encontrado ou cupom inválido"},
        409: {"description": "Evento ou lote fora de venda, já realizado, ingressos esgotados, cupom vencido/esgotado/já usado pela conta ou limite por pessoa atingido"},
        422: {"description": "Dados inválidos ou mais de 10 ingressos por tipo"},
    },
)
def criar_pedido(
    dados: PedidoCriar,
    background: BackgroundTasks,
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Compra de ingressos.

    Tudo acontece numa única transação: ou o pedido inteiro é gravado, ou nada é.
    O SELECT ... FOR UPDATE trava as linhas dos lotes, então duas pessoas nunca
    conseguem comprar o mesmo último ingresso ao mesmo tempo.

    Cada pessoa pode ter no máximo `limite_por_pessoa` ingressos do evento (o organizador
    escolhe, de 1 a 10), somando todas as suas compras (cancelados não contam).

    Em cada compra, só um ingresso por evento pode ficar sem nome: é o de quem compra.
    Os outros precisam do nome do convidado, em `convidados`.

    Com `cupom`, UM ingresso (o mais caro da compra) sai com desconto no `preco_pago`.
    Cada conta usa um cupom por evento.

    O pagamento é SIMULADO: o pedido já nasce como 'pago'.

    Depois da compra, a pessoa recebe um e-mail com o resumo e os códigos dos ingressos.
    """
    # Junta itens repetidos do mesmo tipo
    quantidades: dict[int, int] = defaultdict(int)
    nomes: dict[int, list[str]] = defaultdict(list)
    for item in dados.itens:
        quantidades[item.tipo_ingresso_id] += item.quantidade
        nomes[item.tipo_ingresso_id] += item.convidados
    if any(len(nomes[t]) > qtd for t, qtd in quantidades.items()):
        raise HTTPException(422, "Há mais nomes de convidados do que ingressos")
    if any(qtd > MAX_POR_TIPO for qtd in quantidades.values()):
        raise HTTPException(422, f"Máximo de {MAX_POR_TIPO} ingressos por tipo")

    ids = sorted(quantidades)  # sempre na mesma ordem, para evitar travamento (deadlock)

    try:
        # Trava a linha do comprador: duas compras da MESMA pessoa ao mesmo tempo
        # passam uma de cada vez, e o limite por pessoa não pode ser driblado.
        db.execute(select(Usuario.id).where(Usuario.id == usuario.id).with_for_update())

        tipos = db.scalars(
            select(TipoIngresso)
            .where(TipoIngresso.id.in_(ids))
            .order_by(TipoIngresso.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        if len(tipos) != len(ids):
            raise HTTPException(404, "Tipo de ingresso não encontrado")

        eventos = {
            e.id: e
            for e in db.scalars(
                select(Evento).where(Evento.id.in_({t.evento_id for t in tipos}))
            )
        }

        agora = datetime.now(timezone.utc)
        total = Decimal("0.00")
        for tipo in tipos:
            evento = eventos[tipo.evento_id]
            if evento.status != "publicado":
                raise HTTPException(409, f"O evento '{evento.titulo}' não está à venda")
            if com_fuso(evento.data_hora) <= agora:
                raise HTTPException(409, f"O evento '{evento.titulo}' já aconteceu")

            if tipo.situacao_venda == "em_breve":
                raise HTTPException(409, f"A venda de '{tipo.nome}' abre em {formatar_data_br(tipo.vendas_inicio)}")
            if tipo.situacao_venda == "encerrada":
                raise HTTPException(409, f"A venda de '{tipo.nome}' já foi encerrada")

            qtd = quantidades[tipo.id]
            if tipo.disponiveis < qtd:
                if tipo.disponiveis == 0:
                    raise HTTPException(409, f"'{tipo.nome}' está esgotado")
                raise HTTPException(
                    409,
                    f"Restam apenas {tipo.disponiveis} ingressos de '{tipo.nome}'",
                )
            total += tipo.preco * qtd

        sem_nome: dict[int, int] = defaultdict(int)
        for tipo in tipos:
            sem_nome[tipo.evento_id] += quantidades[tipo.id] - len(nomes[tipo.id])
        if any(n > 1 for n in sem_nome.values()):
            raise HTTPException(
                422, "Informe o nome de cada convidado: em cada compra, só um ingresso pode ficar sem nome (o seu)"
            )

        _conferir_limite_por_pessoa(db, usuario, tipos, quantidades, eventos)

        cupom, mais_caro, preco_do_mais_caro = None, None, None
        if dados.cupom:
            if len(eventos) > 1:
                raise HTTPException(422, "O cupom só vale em compras de um único evento")
            cupom = buscar_cupom(db, next(iter(eventos)), dados.cupom, usuario.id, travar=True)
            mais_caro = max(tipos, key=lambda t: t.preco)
            preco_do_mais_caro = preco_com_cupom(mais_caro.preco, cupom)
            desconto = mais_caro.preco - preco_do_mais_caro
            if not desconto:
                raise HTTPException(409, "Este cupom não dá desconto nos ingressos escolhidos")
            cupom.usos += 1
        else:
            desconto = Decimal("0.00")

        pedido = Pedido(
            usuario_id=usuario.id,
            valor_total=total - desconto,
            desconto=desconto,
            cupom_id=cupom.id if cupom else None,
            status="pago",
        )
        db.add(pedido)
        for tipo in tipos:
            qtd = quantidades[tipo.id]
            tipo.quantidade_vendida += qtd
            sem_nome_aqui = qtd - len(nomes[tipo.id])  # 0 ou 1: o ingresso de quem compra vem primeiro
            for n in range(qtd):
                com_cupom = tipo is mais_caro and n == 0  # o desconto vale em um ingresso só
                pedido.ingressos.append(
                    Ingresso(
                        tipo_ingresso_id=tipo.id,
                        preco_pago=preco_do_mais_caro if com_cupom else tipo.preco,
                        dono_id=usuario.id,
                        nome_convidado=nomes[tipo.id][n - sem_nome_aqui] if n >= sem_nome_aqui else None,
                    )
                )

        db.commit()
    except Exception:
        db.rollback()  # desfaz tudo e libera o travamento
        raise

    completo = _carregar_pedido(db, pedido.id)
    # E-mail com os ingressos, enviado depois da resposta (não atrasa a compra)
    background.add_task(enviar_ingressos, usuario.email, usuario.nome, _resumo_do_pedido(completo))
    return completo


def _resumo_do_pedido(pedido: Pedido) -> dict:
    """Dados simples do pedido para o e-mail (o envio roda depois que a sessão fecha)."""
    eventos: dict[int, dict] = {}
    for ingresso in pedido.ingressos:
        tipo, evento = ingresso.tipo_ingresso, ingresso.tipo_ingresso.evento
        ev = eventos.setdefault(evento.id, {
            "titulo": evento.titulo,
            "quando": formatar_data_br(evento.data_hora),
            "local": evento.local,
            "itens": {},
            "codigos": [],
            "convidados": {},
        })
        item = ev["itens"].setdefault(tipo.nome, [0, Decimal("0")])
        item[0] += 1
        item[1] += ingresso.preco_pago
        ev["codigos"].append(str(ingresso.codigo_qr))
        if ingresso.nome_convidado:
            ev["convidados"][str(ingresso.codigo_qr)] = ingresso.nome_convidado
    return {
        "numero": pedido.id,
        "total": formatar_brl(pedido.valor_total),
        "desconto": f"{formatar_brl(pedido.desconto)} (cupom {pedido.cupom_codigo})" if pedido.cupom else None,
        "eventos": [
            {**ev, "itens": [(nome, qtd, formatar_brl(valor)) for nome, (qtd, valor) in ev["itens"].items()]}
            for ev in eventos.values()
        ],
    }


def enviar_ingressos(email: str, nome: str, resumo: dict) -> None:
    """E-mail de confirmação da compra, com os códigos dos ingressos."""
    link = settings.frontend_url.rstrip("/") + "/meus-ingressos.html"
    linhas, blocos = [], []
    desconto = resumo.get("desconto")
    for ev in resumo["eventos"]:
        itens = [f"{qtd}x {nome_tipo} ({valor})" for nome_tipo, qtd, valor in ev["itens"]]
        linhas += [
            f"{ev['titulo']}",
            f"{ev['quando']} · {ev['local']}",
            *itens,
            "Códigos:",
            *[f"  {c}" + (f" (para {ev['convidados'][c]})" if c in ev.get("convidados", {}) else "") for c in ev["codigos"]],
            "",
        ]
        codigos_html = "".join(
            f'<div style="font:13px monospace;color:#1a2040;padding:2px 0">{html.escape(c)}'
            + (f' <span style="font-family:Arial,sans-serif;color:#5b647f">para {html.escape(ev["convidados"][c])}</span>' if c in ev.get("convidados", {}) else "")
            + "</div>" for c in ev["codigos"]
        )
        blocos.append(
            '<div style="margin:0 0 16px;padding:14px 16px;border-radius:12px;background:#fff8dc">'
            f'<div style="font:700 17px Arial,sans-serif;color:#1a2040">{html.escape(ev["titulo"])}</div>'
            f'<div style="font-size:13px;color:#5b647f;margin:2px 0 8px">{html.escape(ev["quando"])} · {html.escape(ev["local"])}</div>'
            + "".join(f'<div style="font-size:14px;color:#1a2040">{html.escape(i)}</div>' for i in itens)
            + f'<div style="margin-top:8px;font-size:12px;color:#5b647f">Códigos dos ingressos:</div>{codigos_html}</div>'
        )
    try:
        correio.enviar_email(
            para=email,
            assunto=f"Seus ingressos (pedido nº {resumo['numero']})",
            texto=(
                f"Olá, {nome}! Sua compra foi confirmada.\n\n" + "\n".join(linhas)
                + (f"Desconto: {desconto}\n" if desconto else "")
                + f"Total: {resumo['total']}\n\nO QR Code de cada ingresso está em: {link}\n"
                "Apresente-o na entrada do evento."
            ),
            html=correio.html_simples(
                "Compra confirmada!",
                [f"Olá, {html.escape(nome)}! Estes são os seus ingressos (pedido nº {resumo['numero']}):"],
                "".join(blocos)
                + (f'<p style="margin:0 0 4px;font-size:14px;color:#15803d">Desconto: {html.escape(desconto)}</p>' if desconto else "")
                + f'<p style="margin:0 0 14px;font:700 16px Arial,sans-serif;color:#1a2040">Total: {resumo["total"]}</p>'
                + correio.bloco_botao(html.escape(link), "Ver meus ingressos (QR Code)"),
                ["Apresente o QR Code na entrada do evento. Ele também está salvo na sua conta."],
            ),
        )
    except correio.FalhaEnvio:
        pass  # a compra já foi feita; o erro de envio fica registrado no log


def _conferir_limite_por_pessoa(db: Session, usuario: Usuario, tipos, quantidades, eventos) -> None:
    pedindo: dict[int, int] = defaultdict(int)
    for tipo in tipos:
        pedindo[tipo.evento_id] += quantidades[tipo.id]

    ja_tem = dict(
        db.execute(
            select(TipoIngresso.evento_id, func.count(Ingresso.id))
            .select_from(Ingresso)
            .join(Pedido, Ingresso.pedido_id == Pedido.id)
            .join(TipoIngresso, Ingresso.tipo_ingresso_id == TipoIngresso.id)
            .where(
                Ingresso.dono_id == usuario.id,  # ingressos que a pessoa TEM (inclui recebidos)
                Pedido.status == "pago",
                Ingresso.status != "cancelado",
                TipoIngresso.evento_id.in_(pedindo),
            )
            .group_by(TipoIngresso.evento_id)
        ).all()
    )
    for evento_id, qtd in pedindo.items():
        tem = ja_tem.get(evento_id, 0)
        limite = eventos[evento_id].limite_por_pessoa
        if tem + qtd > limite:
            restam = limite - tem
            detalhe = f"Você já tem {tem}; ainda pode comprar {restam}." if restam > 0 else f"Você já tem {tem}."
            raise HTTPException(
                409,
                f"Limite de {limite} ingresso{'s' if limite > 1 else ''} por pessoa em '{eventos[evento_id].titulo}'. {detalhe}",
            )


@router.get(
    "/meus",
    response_model=list[PedidoResposta],
    summary="Listar meus pedidos",
    description="Pedidos do usuário logado, do mais recente ao mais antigo, com os ingressos.",
)
def listar_meus_pedidos(
    usuario: Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Pedido)
        .options(*_CARREGAR_TUDO)
        .where(Pedido.usuario_id == usuario.id)
        .order_by(Pedido.id.desc())
    ).all()