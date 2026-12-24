from sqlalchemy import Column, DateTime, Integer, String

from database import Base


class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True, index=True)
    customer_name = Column(String)
    product_code = Column(String)
    quantity = Column(Integer)
    status = Column(String, default="Pending")
    batch = Column(String)  # id of the bulk import


class OrderRequest(Base):
    """An order whose stock change has no outcome yet. After "expires", the stock change is cancelled"""
    __tablename__ = "order_requests"
    reference = Column(String, primary_key=True)
    expires = Column(DateTime(timezone=True), nullable=False, index=True)
