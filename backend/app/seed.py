from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .database import SessionLocal
from .models import Product

SEED_PRODUCTS = [
    ("maggi70", "Maggi Masala 70g", "MAG-MAS-070", "30", "packets"),
    ("sugar", "Sugar", "SUG-001", "25", "kg"),
    ("rice", "Sona Masoori Rice", "RIC-SON-001", "40", "kg"),
    ("maggi140", "Maggi Masala 140g", "MAG-MAS-140", "12", "packets"),
    ("maggiatta", "Maggi Atta Noodles", "MAG-ATT-072", "16", "packets"),
    ("basmati", "Basmati Rice", "RIC-BAS-001", "18", "kg"),
    ("toordal", "Toor Dal", "DAL-TOO-001", "20", "kg"),
    ("moongdal", "Moong Dal", "DAL-MOO-001", "14", "kg"),
    ("salt", "Tata Salt 1kg", "SAL-TAT-001", "24", "packets"),
    ("atta", "Aashirvaad Atta 5kg", "ATT-AAS-005", "10", "packets"),
    ("oil", "Fortune Sunflower Oil 1L", "OIL-FOR-001", "15", "bottles"),
    ("milk", "Amul Taaza Milk 1L", "MLK-AMU-001", "20", "packets"),
    ("parleg", "Parle-G 100g", "BIS-PAR-100", "35", "packets"),
    ("goodday", "Britannia Good Day", "BIS-GOD-001", "22", "packets"),
    ("colgate", "Colgate Strong Teeth", "TOI-COL-100", "18", "pieces"),
    ("dettol", "Dettol Soap 125g", "SOA-DET-125", "30", "pieces"),
    ("vim", "Vim Dishwash Bar", "CLN-VIM-001", "28", "pieces"),
    ("surf", "Surf Excel 1kg", "DET-SUR-001", "14", "packets"),
    ("tea", "Red Label Tea 500g", "TEA-RED-500", "12", "packets"),
    ("coffee", "Bru Instant Coffee 100g", "COF-BRU-100", "8", "bottles"),
]


def seed_database(session: Session) -> None:
    if session.scalar(select(func.count()).select_from(Product)):
        return
    session.add_all([Product(id=id_, name=name, sku=sku, quantity=Decimal(qty), unit=unit) for id_, name, sku, qty, unit in SEED_PRODUCTS])
    session.commit()


if __name__ == "__main__":
    with SessionLocal() as session:
        seed_database(session)
