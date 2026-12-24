from .base import *
# from .config_contents import MockConfigContent, TwoDGaussianConfigContent


def create_all_tables(bind=engine):
    # Make sure to import all table classes beforehand so that they are registered by SQLAlchemy.
    from src.utils.algorithm_registry import algorithm_registry  # noqa: F401

    Base.metadata.create_all(bind)
