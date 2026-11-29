""" SQLAlchemy 模型基类"""

from sqlalchemy.orm import DeclarativeBase


# DeclarativeBase是SQLAlchemy引入的“声明式”基类。所有的ORM模型都继承它，从而获得类与数据库表的映射能力
class Base(DeclarativeBase):
    """所有 ORM 模型的统一基类"""
    pass