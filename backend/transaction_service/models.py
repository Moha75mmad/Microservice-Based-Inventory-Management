from sqlalchemy import Column, Integer, String

from database import Base


class TransactionRecord(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True, index=True)
    product_code = Column(String, index=True)
    change = Column(Integer)
    transaction_type = Column(String)
    timestamp = Column(String)
    reference = Column(String, unique=True)  # id of the stock change, so each change is recorded only once
    batch = Column(String)  # id of the bulk import
