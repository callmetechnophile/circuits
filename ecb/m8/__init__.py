"""ECB M8 — Universal AI Platform MCP Endpoint Generator package."""

from ecb.m8.generator import generate_platform_artifact
from ecb.m8.models import (
    CompatibilityStatus,
    ConnectionMode,
    ConnectionProfileCreate,
    ConnectionProfileDTO,
    ConnectionVerificationResult,
    GeneratedConnectionArtifact,
    PlatformSpec,
    VerificationCheckItem,
)
from ecb.m8.registry import PLATFORM_REGISTRY, get_platform_spec, list_platform_specs
from ecb.m8.service import ConnectionService

__all__ = [
    "PLATFORM_REGISTRY",
    "CompatibilityStatus",
    "ConnectionMode",
    "ConnectionProfileCreate",
    "ConnectionProfileDTO",
    "ConnectionService",
    "ConnectionVerificationResult",
    "GeneratedConnectionArtifact",
    "PlatformSpec",
    "VerificationCheckItem",
    "generate_platform_artifact",
    "get_platform_spec",
    "list_platform_specs",
]
