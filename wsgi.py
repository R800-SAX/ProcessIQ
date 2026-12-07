import os

# Constrain native BLAS/OpenMP thread pools before importing NumPy/SciPy/ML libraries
# to stay well within 512 MB RAM on Render Free Web Service.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
os.environ.setdefault("MPLBACKEND", "Agg")

from app import create_app

app = create_app("production")
