from collections import defaultdict
from decimal import Decimal
import json

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import InventoryRequest, Product, StockMovement
from .schemas import InventoryBatchRequest, MovementResponse


def _movement_response(movement: StockMovement, product_name: str) -> MovementResponse:
    return MovementResponse(
        id=movement.id, product_id=movement.product_id, product_name=product_name,
        action=movement.action, quantity=movement.quantity,
        previous_quantity=movement.previous_quantity, new_quantity=movement.new_quantity,
        timestamp=movement.timestamp, request_id=movement.request_id,
    )


def apply_inventory_batch(session: Session, payload: InventoryBatchRequest) -> tuple[str, list[MovementResponse]]:
    request_id = str(payload.request_id)
    if len({operation.product_id for operation in payload.operations}) != len(payload.operations):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Give one change per product")
    operations = json.dumps(sorted(
        (operation.product_id, operation.action, format(operation.quantity.normalize(), "f"))
        for operation in payload.operations
    ), separators=(",", ":"))

    def committed_movements() -> list[MovementResponse]:
        rows = session.execute(
            select(StockMovement, Product.name).join(Product)
            .where(StockMovement.request_id == request_id).order_by(StockMovement.product_id)
        ).all()
        return [_movement_response(movement, name) for movement, name in rows]

    prior_request = session.get(InventoryRequest, request_id)
    if prior_request:
        if prior_request.operations != operations:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This request ID was used for a different update")
        return "already_committed", committed_movements()

    # Requests committed before this migration have movements but no request row.
    existing = session.scalars(select(StockMovement).where(StockMovement.request_id == request_id)).all()
    if existing:
        requested_net: dict[str, Decimal] = defaultdict(Decimal)
        for operation in payload.operations:
            requested_net[operation.product_id] += operation.quantity if operation.action == "increase" else -operation.quantity
        stored_net = {m.product_id: m.quantity if m.action == "increase" else -m.quantity for m in existing}
        if dict(requested_net) != stored_net:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This request ID was used for a different update")
        return "already_committed", committed_movements()

    try:
        session.add(InventoryRequest(request_id=request_id, operations=operations))
        session.flush()
    except IntegrityError:
        # A concurrent request with the same UUID won the unique-key race.
        session.rollback()
        prior_request = session.get(InventoryRequest, request_id)
        if prior_request is None:
            raise
        if prior_request.operations != operations:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This request ID was used for a different update")
        return "already_committed", committed_movements()

    net: dict[str, Decimal] = defaultdict(Decimal)
    for operation in payload.operations:
        net[operation.product_id] += operation.quantity if operation.action == "increase" else -operation.quantity
    product_ids = sorted(net)

    try:
        products = session.scalars(select(Product).where(Product.id.in_(product_ids)).order_by(Product.id).with_for_update()).all()
        by_id = {product.id: product for product in products}
        missing = [product_id for product_id in product_ids if product_id not in by_id]
        if missing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"message": "Unknown product", "product_ids": missing})

        prepared: list[tuple[Product, Decimal, Decimal]] = []
        for product_id in product_ids:
            product = by_id[product_id]
            previous = Decimal(product.quantity)
            new = previous + net[product_id]
            if new < 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={"message": "Insufficient stock", "product_id": product.id, "available": str(previous), "requested_decrease": str(abs(net[product_id]))},
                )
            if new > Decimal("999999999.999"):
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Resulting stock exceeds the supported limit")
            prepared.append((product, previous, new))

        movements: list[StockMovement] = []
        for product, previous, new in prepared:
            delta = new - previous
            if delta == 0:
                continue
            product.quantity = new
            movement = StockMovement(
                product_id=product.id, action="increase" if delta > 0 else "decrease",
                quantity=abs(delta), previous_quantity=previous, new_quantity=new, request_id=request_id,
            )
            session.add(movement)
            movements.append(movement)
        session.commit()
        for movement in movements:
            session.refresh(movement)
        return "committed", [_movement_response(m, by_id[m.product_id].name) for m in movements]
    except HTTPException:
        session.rollback()
        raise
    except Exception:
        session.rollback()
        raise
