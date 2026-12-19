"""모든 모델을 한 곳에서 import 한다.

Alembic 의 autogenerate 는 Base.metadata 에 등록된 테이블만 본다. 여기서 빠진
모듈은 마이그레이션에서 조용히 누락되므로, 모델을 추가하면 반드시 여기에도 넣는다.
"""

from app.models.banking import BankAccount, BankTransaction
from app.models.base import Base
from app.models.billing import Charge, PaymentAllocation, Receipt
from app.models.deposits import DepositEntry
from app.models.enums import (
    BankTxReviewStatus,
    BankTxSource,
    BuildingType,
    ChargeType,
    DepositDirection,
    DepositEntryKind,
    LeaseStatus,
    LeaseType,
    MaintenanceStatus,
    ReceiptMethod,
    VatMode,
)
from app.models.identity import Profile, auth_users
from app.models.leasing import Lease, Tenant
from app.models.ops import AuditLog, Document, Maintenance
from app.models.property import Building, Unit

__all__ = [
    "AuditLog",
    "BankAccount",
    "BankTransaction",
    "BankTxReviewStatus",
    "BankTxSource",
    "Base",
    "Building",
    "BuildingType",
    "Charge",
    "ChargeType",
    "DepositDirection",
    "DepositEntry",
    "DepositEntryKind",
    "Document",
    "Lease",
    "LeaseStatus",
    "LeaseType",
    "Maintenance",
    "MaintenanceStatus",
    "PaymentAllocation",
    "Profile",
    "Receipt",
    "ReceiptMethod",
    "Tenant",
    "Unit",
    "VatMode",
    "auth_users",
]
