from sqlalchemy import Boolean, Column, DateTime, Float, Index, Integer, String, false, func

from database import Base


class InventoryItem(Base):
    __tablename__ = "inventory"
    id = Column(Integer, primary_key=True, index=True)
    product_code = Column(String, index=True, unique=True)
    name = Column(String)
    category = Column(String)
    quantity = Column(Integer)
    price = Column(Float)


class StockMovement(Base):
    """Every stock change, saved in the same database transaction that changes the stock.

    - reference is unique, so repeating a request does not change the stock twice.
    - rows with delivered=false have not reached transaction-service yet; relay.py sends them.
    """
    __tablename__ = "stock_movements"
    id = Column(Integer, primary_key=True)
    reference = Column(String, nullable=False, unique=True)
    product_code = Column(String)
    change = Column(Integer, nullable=False)
    transaction_type = Column(String)
    timestamp = Column(String)
    created = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    deliver_after = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    delivered = Column(Boolean, nullable=False, server_default=false())
    cancelled = Column(Boolean, nullable=False, server_default=false())
    __table_args__ = (Index("ix_stock_movements_waiting", "id", postgresql_where=delivered.is_(False)),)
