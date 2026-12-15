"""Secure SMTP/Twilio notification providers and durable delivery processing."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import parseaddr
import hashlib
import re
import smtplib
import ssl
import time
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.models.billing import Customer, SalesInvoice, ShopSettings
from app.models.governance import (
    NotificationDelivery,
    NotificationDeliveryAttempt,
    NotificationTemplate,
)
from app.models.inventory import BatchInventoryBalance, InventoryBalance, Product, ProductBatch

logger = get_logger("notifications")
BUSINESS_TZ = ZoneInfo("Asia/Kolkata")
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_E164_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    provider: str
    configured: bool
    ready: bool
    detail: str


class ProviderError(Exception):
    """Safe, structured provider error. Never include raw provider text or credentials."""

    def __init__(self, code: str, *, retryable: bool) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable


def _clean(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    return cleaned or None


def _email_config(settings: Settings) -> ProviderConfig:
    provider = (settings.NOTIFICATION_EMAIL_PROVIDER or "none").strip().lower()
    if provider == "none":
        return ProviderConfig(provider, False, False, "Email provider is not configured.")
    if provider != "smtp":
        return ProviderConfig(provider, False, False, "Unsupported email provider. Supported provider: smtp.")
    if settings.SMTP_USE_SSL and settings.SMTP_USE_STARTTLS:
        return ProviderConfig(provider, False, False, "Choose implicit TLS or STARTTLS, not both.")
    if not settings.SMTP_USE_SSL and not settings.SMTP_USE_STARTTLS:
        return ProviderConfig(provider, False, False, "SMTP transport encryption is required; enable implicit TLS or STARTTLS.")
    if not _clean(settings.SMTP_HOST) or not _clean(settings.SMTP_FROM) or not (1 <= settings.SMTP_PORT <= 65535):
        return ProviderConfig(provider, False, False, "SMTP host, sender address, and a valid port are required.")
    if bool(_clean(settings.SMTP_USERNAME)) != bool(_clean(settings.SMTP_PASSWORD)):
        return ProviderConfig(provider, False, False, "SMTP username and password must be configured together.")
    sender = parseaddr(settings.SMTP_FROM or "")[1]
    if not _EMAIL_RE.fullmatch(sender):
        return ProviderConfig(provider, False, False, "SMTP_FROM must be a valid email address.")
    return ProviderConfig(provider, True, True, "SMTP configuration is complete.")


def _sms_config(settings: Settings) -> ProviderConfig:
    provider = (settings.NOTIFICATION_SMS_PROVIDER or "none").strip().lower()
    if provider == "none":
        return ProviderConfig(provider, False, False, "SMS provider is not configured.")
    if provider != "twilio":
        return ProviderConfig(provider, False, False, "Unsupported SMS provider. Supported provider: twilio.")
    if not _clean(settings.TWILIO_ACCOUNT_SID) or not _clean(settings.TWILIO_AUTH_TOKEN):
        return ProviderConfig(provider, False, False, "Twilio account SID and auth token are required in backend secrets.")
    sid = settings.TWILIO_ACCOUNT_SID or ""
    if not sid.startswith("AC") or len(sid) != 34:
        return ProviderConfig(provider, False, False, "Twilio account SID format is invalid.")
    if not _clean(settings.TWILIO_FROM) and not _clean(settings.TWILIO_MESSAGING_SERVICE_SID):
        return ProviderConfig(provider, False, False, "Configure a Twilio sender number or Messaging Service SID.")
    service_sid = _clean(settings.TWILIO_MESSAGING_SERVICE_SID)
    if service_sid and (not service_sid.startswith("MG") or len(service_sid) != 34):
        return ProviderConfig(provider, False, False, "Twilio Messaging Service SID format is invalid.")
    return ProviderConfig(provider, True, True, "Twilio configuration is complete.")


def provider_readiness(settings: Settings | None = None) -> dict[str, object]:
    """Return only non-secret provider readiness and configuration hints."""
    config = settings or get_settings()
    email = _email_config(config)
    sms = _sms_config(config)
    return {
        "email": {
            "provider": email.provider,
            "configured": email.configured,
            "ready": email.ready,
            "source": "environment_or_secret_manager" if email.configured else "not_configured",
            "detail": email.detail,
        },
        "sms": {
            "provider": sms.provider,
            "configured": sms.configured,
            "ready": sms.ready,
            "source": "environment_or_secret_manager" if sms.configured else "not_configured",
            "detail": sms.detail,
        },
        "scheduling_enabled": config.NOTIFICATION_SCHEDULING_ENABLED,
        "activation_note": "Production delivery requires the business owner's provider credentials in the backend secret store.",
    }


def _smtp_connect(settings: Settings) -> smtplib.SMTP:
    tls_context = ssl.create_default_context()
    if settings.SMTP_USE_SSL:
        client: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.SMTP_HOST,
            settings.SMTP_PORT,
            timeout=settings.SMTP_TIMEOUT_SECONDS,
            context=tls_context,
        )
    else:
        client = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.SMTP_TIMEOUT_SECONDS)
    client.ehlo()
    if settings.SMTP_USE_STARTTLS:
        client.starttls(context=tls_context)
        client.ehlo()
    if _clean(settings.SMTP_USERNAME):
        client.login(settings.SMTP_USERNAME or "", settings.SMTP_PASSWORD or "")
    return client


def test_provider_connection(channel: str, settings: Settings | None = None) -> tuple[bool, str]:
    """Check provider connectivity/authentication without sending a message."""
    config = settings or get_settings()
    normalized = channel.strip().upper()
    if normalized == "EMAIL":
        readiness = _email_config(config)
        if not readiness.ready:
            return False, readiness.detail
        try:
            with _smtp_connect(config) as client:
                client.noop()
            return True, "SMTP connection and configured authentication succeeded. No email was sent."
        except smtplib.SMTPAuthenticationError:
            return False, "SMTP authentication failed. Check the backend secret configuration."
        except (OSError, smtplib.SMTPException, ssl.SSLError):
            return False, "SMTP connection failed. Check host, port, TLS mode, and provider availability."
    if normalized == "SMS":
        readiness = _sms_config(config)
        if not readiness.ready:
            return False, readiness.detail
        try:
            response = httpx.get(
                f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_ACCOUNT_SID}.json",
                auth=(config.TWILIO_ACCOUNT_SID or "", config.TWILIO_AUTH_TOKEN or ""),
                timeout=config.NOTIFICATION_HTTP_TIMEOUT_SECONDS,
            )
        except httpx.RequestError:
            return False, "Twilio connection failed. Check outbound HTTPS access and provider availability."
        if response.status_code == 200:
            return True, "Twilio credentials were accepted. No SMS was sent."
        if response.status_code == 401:
            return False, "Twilio authentication failed. Check the backend secret configuration."
        return False, f"Twilio account check returned HTTP {response.status_code}. No SMS was sent."
    return False, "Channel must be EMAIL or SMS."


def _render(template_text: str | None, context: dict[str, object]) -> str:
    if not template_text:
        return ""
    return _PLACEHOLDER_RE.sub(
        lambda match: str(context.get(match.group(1), "")),
        template_text,
    )


def validate_recipient(channel: str, recipient: str) -> str:
    """Normalize and validate recipient without guessing phone country codes."""
    value = recipient.strip()
    if channel == "EMAIL":
        if not _EMAIL_RE.fullmatch(value):
            raise ValueError("Enter a valid email recipient.")
        return value
    if channel == "SMS":
        if not _E164_RE.fullmatch(value):
            raise ValueError("SMS recipient must be entered in international E.164 format; no country code will be assumed.")
        return value
    raise ValueError("Channel must be EMAIL or SMS.")


def queue_delivery(
    db: Session,
    *,
    template_key: str,
    recipient: str,
    context: dict[str, object],
    idempotency_key: str,
    settings: Settings | None = None,
) -> NotificationDelivery:
    """Render and durably queue one notification, preserving idempotency."""
    template = db.scalar(
        select(NotificationTemplate).where(
            NotificationTemplate.template_key == template_key,
            NotificationTemplate.is_active.is_(True),
        )
    )
    if template is None:
        raise ValueError("Active notification template was not found.")
    safe_recipient = validate_recipient(template.channel, recipient)
    if len(idempotency_key) > 180 or not idempotency_key.strip():
        raise ValueError("A non-empty idempotency key of at most 180 characters is required.")
    existing = db.scalar(
        select(NotificationDelivery).where(NotificationDelivery.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    rendered_subject = _render(template.subject, context) or None
    rendered_body = _render(template.body, context)
    if rendered_subject and (len(rendered_subject) > 200 or "\r" in rendered_subject or "\n" in rendered_subject):
        raise ValueError("Rendered email subject is invalid or too long.")
    max_length = 1600 if template.channel == "SMS" else 10000
    if not rendered_body or len(rendered_body) > max_length:
        raise ValueError(f"Rendered notification body must be between 1 and {max_length} characters.")
    provider_config = _email_config(settings or get_settings()) if template.channel == "EMAIL" else _sms_config(settings or get_settings())
    inserted_id = db.scalar(
        pg_insert(NotificationDelivery)
        .values(
            template_key=template.template_key,
            event_type=template.event_type,
            channel=template.channel,
            provider=provider_config.provider,
            recipient=safe_recipient,
            subject=rendered_subject,
            body=rendered_body,
            # Rendered content is kept for durable delivery; discard interpolation
            # values so a second copy of customer and stock data is not retained.
            context={},
            idempotency_key=idempotency_key,
            status="PENDING",
            max_attempts=max(1, min((settings or get_settings()).NOTIFICATION_RETRY_MAX_ATTEMPTS, 10)),
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
        .returning(NotificationDelivery.id)
    )
    if inserted_id is None:
        existing = db.scalar(select(NotificationDelivery).where(NotificationDelivery.idempotency_key == idempotency_key))
        if existing is None:
            raise RuntimeError("Notification idempotency conflict could not be resolved.")
        return existing
    return db.get(NotificationDelivery, inserted_id)


def _send_email(delivery: NotificationDelivery, settings: Settings) -> tuple[str | None, str]:
    readiness = _email_config(settings)
    if not readiness.ready:
        raise ProviderError("PROVIDER_NOT_CONFIGURED", retryable=False)
    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM or ""
    msg["To"] = delivery.recipient
    msg["Subject"] = delivery.subject or "Business notification"
    msg.set_content(delivery.body)
    try:
        with _smtp_connect(settings) as client:
            refused = client.send_message(msg)
            if refused:
                raise ProviderError("SMTP_RECIPIENT_REJECTED", retryable=False)
    except ProviderError:
        raise
    except smtplib.SMTPAuthenticationError as exc:
        raise ProviderError("SMTP_AUTH_FAILED", retryable=False) from exc
    except smtplib.SMTPResponseException as exc:
        retryable = 400 <= exc.smtp_code < 500
        raise ProviderError("SMTP_PROVIDER_REJECTED", retryable=retryable) from exc
    except (OSError, smtplib.SMTPException, ssl.SSLError) as exc:
        raise ProviderError("SMTP_CONNECTION_FAILED", retryable=True) from exc
    return None, "accepted"


def _send_sms(delivery: NotificationDelivery, settings: Settings) -> tuple[str, str]:
    readiness = _sms_config(settings)
    if not readiness.ready:
        raise ProviderError("PROVIDER_NOT_CONFIGURED", retryable=False)
    payload: dict[str, str] = {"To": delivery.recipient, "Body": delivery.body}
    if _clean(settings.TWILIO_MESSAGING_SERVICE_SID):
        payload["MessagingServiceSid"] = settings.TWILIO_MESSAGING_SERVICE_SID or ""
    else:
        payload["From"] = settings.TWILIO_FROM or ""
    try:
        response = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json",
            data=payload,
            auth=(settings.TWILIO_ACCOUNT_SID or "", settings.TWILIO_AUTH_TOKEN or ""),
            timeout=settings.NOTIFICATION_HTTP_TIMEOUT_SECONDS,
        )
    except httpx.RequestError as exc:
        raise ProviderError("TWILIO_CONNECTION_FAILED", retryable=True) from exc
    if response.status_code < 200 or response.status_code >= 300:
        retryable = response.status_code == 429 or response.status_code >= 500
        raise ProviderError(f"TWILIO_HTTP_{response.status_code}", retryable=retryable)
    try:
        data = response.json()
    except ValueError as exc:
        raise ProviderError("TWILIO_INVALID_RESPONSE", retryable=True) from exc
    message_sid = data.get("sid") if isinstance(data, dict) else None
    status_value = data.get("status") if isinstance(data, dict) else None
    if not isinstance(message_sid, str) or not message_sid.startswith("SM"):
        raise ProviderError("TWILIO_INVALID_RESPONSE", retryable=True)
    return message_sid, str(status_value or "accepted")[:32].lower()


def _attempt_delivery(delivery_id: object, settings: Settings) -> str:
    """Send one claimed delivery and persist a sanitized attempt outcome."""
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        delivery = db.get(NotificationDelivery, delivery_id)
        if delivery is None or delivery.status != "SENDING":
            return "skipped"
        readiness = _email_config(settings) if delivery.channel == "EMAIL" else _sms_config(settings)
        if not readiness.ready:
            delivery.status = "BLOCKED"
            delivery.last_error_code = "PROVIDER_NOT_CONFIGURED"
            delivery.last_error_summary = "Provider credentials or settings are not ready."
            db.commit()
            logger.warning(
                "notification_blocked",
                extra={"extra_fields": {"delivery_id": str(delivery.id), "channel": delivery.channel}},
            )
            return "blocked"

        started = time.perf_counter()
        try:
            if delivery.channel == "EMAIL":
                provider_id, provider_status = _send_email(delivery, settings)
            else:
                provider_id, provider_status = _send_sms(delivery, settings)
        except ProviderError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            delivery.last_error_code = exc.code[:48]
            delivery.last_error_summary = "Provider request failed; review provider configuration and status."
            delivery.provider_status = None
            if exc.retryable and delivery.attempts < delivery.max_attempts:
                delay_seconds = min(1800, 30 * (2 ** max(delivery.attempts - 1, 0)))
                delivery.status = "RETRY"
                delivery.next_attempt_at = datetime.now(BUSINESS_TZ) + timedelta(seconds=delay_seconds)
            else:
                delivery.status = "FAILED"
                delivery.next_attempt_at = None
            db.add(NotificationDeliveryAttempt(
                delivery_id=delivery.id,
                attempt_number=delivery.attempts,
                provider=delivery.provider,
                status=delivery.status,
                error_code=exc.code[:48],
                duration_ms=duration_ms,
            ))
            db.commit()
            logger.warning(
                "notification_attempt_failed",
                extra={"extra_fields": {"delivery_id": str(delivery.id), "channel": delivery.channel, "error_code": exc.code}},
            )
            return delivery.status.lower()

        duration_ms = int((time.perf_counter() - started) * 1000)
        now = datetime.now(BUSINESS_TZ)
        delivery.provider_message_id = provider_id
        delivery.provider_status = provider_status
        delivery.last_error_code = None
        delivery.last_error_summary = None
        delivery.next_attempt_at = None
        delivery.accepted_at = now
        delivery.status = "ACCEPTED"
        db.add(NotificationDeliveryAttempt(
            delivery_id=delivery.id,
            attempt_number=delivery.attempts,
            provider=delivery.provider,
            status="ACCEPTED",
            provider_status=provider_status,
            duration_ms=duration_ms,
        ))
        db.commit()
        logger.info(
            "notification_provider_accepted",
            extra={"extra_fields": {"delivery_id": str(delivery.id), "channel": delivery.channel, "provider": delivery.provider}},
        )
        return "accepted"


def process_pending_deliveries(db: Session, *, limit: int = 50, settings: Settings | None = None) -> dict[str, int]:
    """Claim queue rows safely across workers, then deliver with bounded retries."""
    config = settings or get_settings()
    now = datetime.now(BUSINESS_TZ)
    stale_rows = list(db.scalars(
        select(NotificationDelivery)
        .where(
            NotificationDelivery.status == "SENDING",
            NotificationDelivery.updated_at < now - timedelta(minutes=30),
        )
        .limit(100)
        .with_for_update(skip_locked=True)
    ).all())
    for stale in stale_rows:
        # A worker may have stopped after a provider accepted the message but
        # before recording the response. Require human review to avoid a duplicate.
        stale.status = "BLOCKED"
        stale.last_error_code = "STALE_DELIVERY_REVIEW"
        stale.last_error_summary = "Worker stopped during send; check provider status before retrying."

    claimed = list(db.scalars(
        select(NotificationDelivery)
        .where(
            NotificationDelivery.status.in_(("PENDING", "RETRY")),
            (NotificationDelivery.next_attempt_at.is_(None) | (NotificationDelivery.next_attempt_at <= now)),
        )
        .order_by(NotificationDelivery.created_at)
        .limit(max(1, min(limit, 200)))
        .with_for_update(skip_locked=True)
    ).all())
    ids = []
    blocked = 0
    for delivery in claimed:
        readiness = _email_config(config) if delivery.channel == "EMAIL" else _sms_config(config)
        if not readiness.ready:
            delivery.status = "BLOCKED"
            delivery.provider = readiness.provider
            delivery.last_error_code = "PROVIDER_NOT_CONFIGURED"
            delivery.last_error_summary = "Provider credentials or settings are not ready."
            delivery.next_attempt_at = None
            blocked += 1
            continue
        delivery.status = "SENDING"
        delivery.attempts += 1
        delivery.provider = (
            _email_config(config).provider if delivery.channel == "EMAIL" else _sms_config(config).provider
        )
        ids.append(delivery.id)
    db.commit()
    results = {"accepted": 0, "blocked": blocked, "retry": 0, "failed": 0, "skipped": 0}
    for delivery_id in ids:
        result = _attempt_delivery(delivery_id, config)
        results[result if result in results else "skipped"] += 1
    return results


def sync_twilio_delivery_status(db: Session, *, limit: int = 100, settings: Settings | None = None) -> int:
    """Poll accepted Twilio messages so delivery means carrier-confirmed, not API-accepted."""
    config = settings or get_settings()
    if not _sms_config(config).ready:
        return 0
    rows = list(db.scalars(
        select(NotificationDelivery)
        .where(
            NotificationDelivery.channel == "SMS",
            NotificationDelivery.provider == "twilio",
            NotificationDelivery.status == "ACCEPTED",
            NotificationDelivery.provider_message_id.is_not(None),
        )
        .order_by(NotificationDelivery.updated_at)
        .limit(max(1, min(limit, 200)))
    ).all())
    updated = 0
    for row in rows:
        try:
            response = httpx.get(
                f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_ACCOUNT_SID}/Messages/{row.provider_message_id}.json",
                auth=(config.TWILIO_ACCOUNT_SID or "", config.TWILIO_AUTH_TOKEN or ""),
                timeout=config.NOTIFICATION_HTTP_TIMEOUT_SECONDS,
            )
            if response.status_code != 200:
                continue
            payload = response.json()
        except (httpx.RequestError, ValueError):
            continue
        provider_status = str(payload.get("status", "unknown")).lower()[:32]
        row.provider_status = provider_status
        row.updated_at = datetime.now(BUSINESS_TZ)
        if provider_status == "delivered":
            row.status = "DELIVERED"
            row.delivered_at = datetime.now(BUSINESS_TZ)
            row.last_error_code = None
            row.last_error_summary = None
            updated += 1
        elif provider_status in {"failed", "undelivered"}:
            row.status = "FAILED"
            error_code = payload.get("error_code")
            row.last_error_code = f"TWILIO_ERROR_{error_code}"[:48] if isinstance(error_code, int) else "TWILIO_DELIVERY_FAILED"
            row.last_error_summary = "Twilio reported that the message was not delivered."
            updated += 1
    if rows:
        db.commit()
    return updated


def _internal_recipients(value: str | None, channel: str) -> list[str]:
    recipients = []
    for raw in (value or "").split(","):
        candidate = raw.strip()
        if not candidate:
            continue
        try:
            recipients.append(validate_recipient(channel, candidate))
        except ValueError:
            # Ignore malformed destination; never rewrite or guess an address/number.
            continue
    return recipients


def _queue_all(
    db: Session,
    *,
    template_key: str,
    recipients: list[str],
    context: dict[str, object],
    idempotency_prefix: str,
    settings: Settings,
) -> int:
    count = 0
    for recipient in recipients:
        try:
            recipient_fingerprint = hashlib.sha256(recipient.lower().encode("utf-8")).hexdigest()[:16]
            idempotency_key = f"{idempotency_prefix}:{recipient_fingerprint}"
            if db.scalar(select(NotificationDelivery.id).where(NotificationDelivery.idempotency_key == idempotency_key)):
                continue
            queue_delivery(
                db,
                template_key=template_key,
                recipient=recipient,
                context=context,
                idempotency_key=idempotency_key,
                settings=settings,
            )
            count += 1
        except ValueError:
            continue
    if count:
        db.commit()
    return count


def enqueue_scheduled_notifications(db: Session, *, settings: Settings | None = None, today: date | None = None) -> dict[str, int]:
    """Create idempotent payment, low-stock, and expiry reminder deliveries."""
    config = settings or get_settings()
    if not config.NOTIFICATION_SCHEDULING_ENABLED:
        return {"payment_reminders": 0, "low_stock_alerts": 0, "expiry_reminders": 0}
    business_date = today or datetime.now(BUSINESS_TZ).date()
    totals = {"payment_reminders": 0, "low_stock_alerts": 0, "expiry_reminders": 0}
    shop = db.scalar(select(ShopSettings).order_by(ShopSettings.created_at).limit(1))
    shop_name = shop.shop_name if shop else "Business"
    customer_rows = db.execute(
        select(SalesInvoice, Customer)
        .join(Customer, Customer.id == SalesInvoice.customer_id)
        .where(
            SalesInvoice.financial_status == "POSTED",
            SalesInvoice.payment_status.in_(("UNPAID", "PARTIAL")),
            SalesInvoice.outstanding_amount > 0,
            SalesInvoice.due_date.is_not(None),
            SalesInvoice.due_date <= business_date,
        )
    ).all()
    for invoice, customer in customer_rows:
        due_date = invoice.due_date.isoformat() if invoice.due_date else ""
        context = {
            "customer_name": invoice.customer_name_snapshot,
            "invoice_number": invoice.invoice_number,
            "amount_due": f"INR {invoice.outstanding_amount:.2f}",
            "due_date": due_date,
            "shop_name": shop_name,
        }
        prefix = f"payment:{invoice.id}:{due_date}"
        if customer.email:
            totals["payment_reminders"] += _queue_all(
                db, template_key="payment_reminder_email", recipients=[customer.email], context=context,
                idempotency_prefix=f"{prefix}:EMAIL", settings=config,
            )
        if customer.phone:
            totals["payment_reminders"] += _queue_all(
                db, template_key="payment_reminder_sms", recipients=[customer.phone], context=context,
                idempotency_prefix=f"{prefix}:SMS", settings=config,
            )

    internal_email = _internal_recipients(config.NOTIFICATION_ALERT_EMAIL_TO, "EMAIL")
    internal_sms = _internal_recipients(config.NOTIFICATION_ALERT_SMS_TO, "SMS")
    stock_rows = db.execute(
        select(Product, InventoryBalance)
        .join(InventoryBalance, InventoryBalance.product_id == Product.id)
        .where(Product.is_active.is_(True), Product.min_stock_level > 0, InventoryBalance.quantity_on_hand <= Product.min_stock_level)
    ).all()
    for product, balance in stock_rows:
        context = {
            "product_name": product.name,
            "sku": product.sku,
            "quantity": str(balance.quantity_on_hand),
            "minimum": str(product.min_stock_level),
            "unit": product.base_uom,
        }
        prefix = f"low-stock:{product.id}:{business_date.isoformat()}"
        totals["low_stock_alerts"] += _queue_all(
            db, template_key="low_stock_email", recipients=internal_email, context=context,
            idempotency_prefix=f"{prefix}:EMAIL", settings=config,
        )
        totals["low_stock_alerts"] += _queue_all(
            db, template_key="low_stock_sms", recipients=internal_sms, context=context,
            idempotency_prefix=f"{prefix}:SMS", settings=config,
        )

    expiry_rows = db.execute(
        select(Product, ProductBatch, BatchInventoryBalance)
        .join(ProductBatch, ProductBatch.product_id == Product.id)
        .join(BatchInventoryBalance, BatchInventoryBalance.batch_id == ProductBatch.id)
        .where(
            Product.is_active.is_(True), Product.track_expiry.is_(True),
            ProductBatch.is_active.is_(True), ProductBatch.expiry_date >= business_date,
            BatchInventoryBalance.quantity_on_hand > 0,
        )
    ).all()
    for product, batch, balance in expiry_rows:
        if batch.expiry_date is None or batch.expiry_date > business_date + timedelta(days=product.near_expiry_alert_days):
            continue
        context = {
            "product_name": product.name,
            "batch_number": batch.batch_number,
            "expiry_date": batch.expiry_date.isoformat(),
            "quantity": str(balance.quantity_on_hand),
            "unit": product.base_uom,
        }
        prefix = f"expiry:{batch.id}:{batch.expiry_date.isoformat()}"
        totals["expiry_reminders"] += _queue_all(
            db, template_key="expiry_reminder_email", recipients=internal_email, context=context,
            idempotency_prefix=f"{prefix}:EMAIL", settings=config,
        )
        totals["expiry_reminders"] += _queue_all(
            db, template_key="expiry_reminder_sms", recipients=internal_sms, context=context,
            idempotency_prefix=f"{prefix}:SMS", settings=config,
        )
    return totals


def delivery_summary(row: NotificationDelivery) -> dict[str, object]:
    """Return one status-only row with its recipient masked and no body/context."""
    if row.channel == "EMAIL" and "@" in row.recipient:
        local, domain = row.recipient.split("@", 1)
        masked = f"{local[:1]}***@{domain}"
    elif row.channel == "SMS":
        masked = f"***{row.recipient[-4:]}"
    else:
        masked = "***"
    return {
        "id": row.id,
        "template_key": row.template_key,
        "event_type": row.event_type,
        "channel": row.channel,
        "provider": row.provider,
        "recipient_masked": masked,
        "status": row.status,
        "attempts": row.attempts,
        "provider_status": row.provider_status,
        "last_error_code": row.last_error_code,
        "last_error_summary": row.last_error_summary,
        "created_at": row.created_at,
        "accepted_at": row.accepted_at,
        "delivered_at": row.delivered_at,
    }


def list_delivery_summaries(db: Session, *, limit: int = 100) -> list[dict[str, object]]:
    """Return status-only history with recipients masked and no body/context."""
    rows = db.scalars(
        select(NotificationDelivery).order_by(NotificationDelivery.created_at.desc()).limit(max(1, min(limit, 200)))
    ).all()
    return [delivery_summary(row) for row in rows]
