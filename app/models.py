from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from .extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DeviceStatus(str, enum.Enum):
    AVAILABLE = "AVAILABLE"
    CHECKED_OUT = "CHECKED_OUT"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"
    MISSING = "MISSING"


class TransactionAction(str, enum.Enum):
    CHECK_OUT = "CHECK_OUT"
    CHECK_IN = "CHECK_IN"
    MARK_OUT_OF_SERVICE = "MARK_OUT_OF_SERVICE"
    RETURN_TO_SERVICE = "RETURN_TO_SERVICE"
    MARK_MISSING = "MARK_MISSING"
    MOVE_SITE = "MOVE_SITE"
    ADMIN_CREATE = "ADMIN_CREATE"
    ADMIN_UPDATE = "ADMIN_UPDATE"
    ADMIN_ARCHIVE = "ADMIN_ARCHIVE"
    ADMIN_IMPORT = "ADMIN_IMPORT"


class Site(db.Model):
    __tablename__ = "sites"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(80), unique=True, nullable=False, index=True)
    display_name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    settings = db.Column(db.JSON, nullable=False, default=dict)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    devices = db.relationship("Device", back_populates="site", lazy="dynamic")
    admin_credential = db.relationship(
        "SiteAdminCredential", back_populates="site", uselist=False, cascade="all, delete-orphan"
    )


class SiteAdminCredential(db.Model):
    __tablename__ = "site_admin_credentials"

    site_id = db.Column(db.Integer, db.ForeignKey("sites.id"), primary_key=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    site = db.relationship("Site", back_populates="admin_credential")


class AuthAttempt(db.Model):
    __tablename__ = "auth_attempts"
    __table_args__ = (
        Index("ix_auth_attempts_key_time", "key_hash", "attempted_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    key_hash = db.Column(db.String(64), nullable=False)
    attempted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


class Device(db.Model):
    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint("site_id", "barcode", name="uq_devices_site_barcode"),
        Index("ix_devices_asset_tag", "asset_tag"),
        Index("ix_devices_serial_number", "serial_number"),
        CheckConstraint(
            "(status = 'CHECKED_OUT' AND current_employee_number IS NOT NULL AND checked_out_at IS NOT NULL) OR "
            "(status != 'CHECKED_OUT' AND current_employee_number IS NULL AND checked_out_at IS NULL)",
            name="ck_device_assignment_matches_status",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    barcode = db.Column(db.String(120), nullable=False)
    asset_tag = db.Column(db.String(120))
    serial_number = db.Column(db.String(120))
    device_type = db.Column(db.String(120), nullable=False, default="Handheld")
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id"), nullable=False, index=True)
    status = db.Column(db.Enum(DeviceStatus, native_enum=False), nullable=False, default=DeviceStatus.AVAILABLE)
    current_employee_number = db.Column(db.String(80))
    checked_out_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    notes = db.Column(db.Text)
    archived_at = db.Column(db.DateTime(timezone=True))

    site = db.relationship("Site", back_populates="devices")
    transactions = db.relationship(
        "Transaction", back_populates="device", order_by="Transaction.occurred_at.desc()"
    )

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None


class Transaction(db.Model):
    __tablename__ = "transactions"
    __table_args__ = (Index("ix_transactions_site_time", "site_id", "occurred_at"),)

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey("devices.id"), nullable=False, index=True)
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id"), nullable=False, index=True)
    employee_number = db.Column(db.String(80))
    action = db.Column(db.Enum(TransactionAction, native_enum=False), nullable=False)
    occurred_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    metadata_json = db.Column("metadata", db.JSON, nullable=False, default=dict)

    device = db.relationship("Device", back_populates="transactions")
    site = db.relationship("Site")
