"""SmartMuscle first-round algorithms: A00 control plane on contract 1.0.0."""

from .core import CONTRACT_VERSION
from .pipeline import Pipeline, build_pipeline

__version__ = "0.2.0.dev0"
__contract_version__ = CONTRACT_VERSION

__all__ = [
    "Pipeline",
    "__contract_version__",
    "__version__",
    "build_pipeline",
]
