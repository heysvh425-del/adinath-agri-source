"""Dashboard aggregation service backed by live PostgreSQL queries."""

from datetime import date
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, contains_eager, lazyload

from app.models.billing import CustomerReceipt, SalesInvoice
from app.models.expense import Expense
from app.models.governance import AuditLog
from app.models.inventory import InventoryBalance, Product, ProductCategory
from app.models.purchasing import GoodsReceiptNote
from app.schemas.dashboard import (
    DashboardSummaryResponse,
    InventorySummaryItem,
    LowStockItemSummary,
    RecentActivityItem,
    RecentPaymentSummary,
    RecentPurchaseSummary,
    RecentSaleSummary,
)

_ZERO_VALUE = Decimal("0.00")

_DASHBOARD_BUSINESS_ACTION_LABELS = {
    "CUSTOMER_CREATED": "Customer added",
    "CUSTOMER_UPDATED": "Customer updated",
    "SALES_INVOICE_CREATED": "Invoice created",
    "SALES_INVOICE_POSTED": "Invoice posted",
    "SALES_INVOICE_REVERSED": "Invoice reversed",
    "SALES_DELIVERY_POSTED": "Delivery recorded",
    "CUSTOMER_RECEIPT_CREATED": "Payment recorded",
    "CUSTOMER_RECEIPT_CONFIRMED": "Payment confirmed",
    "CUSTOMER_ADVANCE_ALLOCATED": "Customer advance allocated",
    "PRODUCT_CREATED": "Product added",
    "PRODUCT_UPDATED": "Product updated",
    "PRODUCT_DELETED": "Product removed",
    "PRODUCT_CATALOG_IMPORT_COMMITTED": "Product catalog imported",
    "STOCK_ADJUSTMENT_REQUESTED": "Stock adjustment requested",
    "STOCK_ADJUSTMENT_APPROVED": "Stock adjusted",
    "STOCK_ADJUSTMENT_REJECTED": "Stock adjustment rejected",
    "SUPPLIER_CREATED": "Supplier added",
    "SUPPLIER_UPDATED": "Supplier updated",
    "PO_CREATED": "Purchase order created",
    "PO_APPROVED": "Purchase order approved",
    "PO_CANCELLED": "Purchase order cancelled",
    "PO_CLOSED": "Purchase order closed",
    "GRN_POSTED": "Goods received",
    "EXPENSE_APPROVED": "Expense approved",
    "EXPENSE_POSTED": "Expense recorded",
    "EXPENSE_PAYMENT_POSTED": "Expense payment recorded",
    "EXPENSE_PAYMENT_REVERSED": "Expense payment reversed",
    "EXPENSE_REVERSED": "Expense reversed",
    "SALES_RETURN_POSTED": "Sales return processed",
    "SALES_RETURN_REVERSED": "Sales return reversed",
    "CUSTOMER_REFUND_POSTED": "Customer refund recorded",
}


def _format_activity_summary(log: AuditLog) -> str:
    data = log.after_data or log.before_data or {}
    label = (
        data.get("invoice_number")
        or data.get("return_number")
        or data.get("refund_number")
        or data.get("expense_number")
        or data.get("payment_number")
        or data.get("delivery_number")
        or data.get("receipt_number")
        or data.get("grn_number")
        or data.get("po_number")
        or data.get("adjustment_number")
        or data.get("entry_number")
        or data.get("sku")
        or data.get("name")
        or data.get("customer_code")
        or data.get("supplier_code")
        or ""
    )
    description = _DASHBOARD_BUSINESS_ACTION_LABELS.get(log.action, "Business update")
    if label:
        return f"{description} · {label}"
    return description


def get_dashboard_summary(db: Session) -> DashboardSummaryResponse:
    """Aggregate live inventory, low-stock, posted purchase receipts, and activity KPIs."""
    total_products = db.scalar(select(func.count(Product.id))) or 0
    active_products = (
        db.scalar(select(func.count(Product.id)).where(Product.is_active.is_(True))) or 0
    )
    total_categories = (
        db.scalar(
            select(func.count(ProductCategory.id)).where(ProductCategory.is_active.is_(True))
        )
        or 0
    )

    qty_col = func.coalesce(InventoryBalance.quantity_on_hand, Decimal("0.000"))
    val_col = func.coalesce(InventoryBalance.total_inventory_value, _ZERO_VALUE)

    stats_stmt = (
        select(
            func.coalesce(
                func.sum(
                    case(
                        (
                            (Product.item_type == "goods")
                            & (Product.is_active.is_(True))
                            & (qty_col <= Product.min_stock_level),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (Product.item_type == "goods")
                            & (Product.is_active.is_(True))
                            & (qty_col <= 0),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(func.sum(val_col), _ZERO_VALUE),
        )
        .select_from(Product)
        .outerjoin(InventoryBalance, InventoryBalance.product_id == Product.id)
    )
    low_stock_count, out_of_stock_count, total_inventory_value = db.execute(stats_stmt).one()

    low_stock_rows = db.execute(
        select(Product, qty_col.label("qty"))
        .outerjoin(InventoryBalance, InventoryBalance.product_id == Product.id)
        .options(
            lazyload(Product.category),
            lazyload(Product.inventory_balance),
            lazyload(Product.uom_conversions),
        )
        .where(
            Product.item_type == "goods",
            Product.is_active.is_(True),
            qty_col <= Product.min_stock_level,
        )
        .order_by((qty_col - Product.min_stock_level).asc(), Product.name.asc())
        .limit(8)
    ).all()

    low_stock_items = [
        LowStockItemSummary(
            product_id=product.id,
            sku=product.sku,
            name=product.name,
            base_uom=product.base_uom,
            quantity_on_hand=qty,
            min_stock_level=product.min_stock_level,
            reorder_qty=product.reorder_qty,
            default_sale_price=product.default_sale_price,
        )
        for product, qty in low_stock_rows
    ]

    recent_logs = db.scalars(
        select(AuditLog)
        .where(AuditLog.action.in_(_DASHBOARD_BUSINESS_ACTION_LABELS))
        .order_by(AuditLog.created_at.desc())
        .limit(8)
    ).all()
    recent_activity = [
        RecentActivityItem(
            id=log.id,
            action=log.action,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            summary=_format_activity_summary(log),
            created_at=log.created_at,
        )
        for log in recent_logs
    ]

    summary_products = db.scalars(
        select(Product)
        .outerjoin(Product.inventory_balance)
        .outerjoin(Product.category)
        .options(
            contains_eager(Product.inventory_balance),
            contains_eager(Product.category),
            lazyload(Product.uom_conversions),
        )
        .where(Product.is_active.is_(True))
        .order_by(val_col.desc(), Product.updated_at.desc(), Product.name.asc())
        .limit(8)
    ).all()

    inventory_summary = [
        InventorySummaryItem(
            product_id=product.id,
            sku=product.sku,
            name=product.name,
            category_name=product.category.name if product.category else None,
            base_uom=product.base_uom,
            quantity_on_hand=(
                product.inventory_balance.quantity_on_hand
                if product.inventory_balance
                else Decimal("0.000")
            ),
            default_purchase_price=product.default_purchase_price,
            default_sale_price=product.default_sale_price,
            total_inventory_value=(
                product.inventory_balance.total_inventory_value
                if product.inventory_balance
                else _ZERO_VALUE
            ),
        )
        for product in summary_products
    ]

    today = date.today()
    today_collections = (
        db.scalar(
            select(func.coalesce(func.sum(CustomerReceipt.total_amount), _ZERO_VALUE)).where(
                CustomerReceipt.receipt_date == today,
                CustomerReceipt.settlement_status == "CONFIRMED",
            )
        )
        or _ZERO_VALUE
    )
    pending_receipt_count, pending_receipt_amount = db.execute(
        select(
            func.count(CustomerReceipt.id),
            func.coalesce(func.sum(CustomerReceipt.total_amount), _ZERO_VALUE),
        ).where(CustomerReceipt.settlement_status == "PENDING_VERIFICATION")
    ).one()
    recent_receipts = db.scalars(
        select(CustomerReceipt)
        .order_by(CustomerReceipt.receipt_date.desc(), CustomerReceipt.created_at.desc())
        .limit(6)
    ).all()

    today_purchases = (
        db.scalar(
            select(func.coalesce(func.sum(GoodsReceiptNote.total_received_value), _ZERO_VALUE)).where(
                GoodsReceiptNote.status == "POSTED",
                GoodsReceiptNote.receipt_date == today,
            )
        )
        or _ZERO_VALUE
    )
    total_purchases = (
        db.scalar(
            select(func.coalesce(func.sum(GoodsReceiptNote.total_received_value), _ZERO_VALUE)).where(
                GoodsReceiptNote.status == "POSTED"
            )
        )
        or _ZERO_VALUE
    )

    recent_grns = db.scalars(
        select(GoodsReceiptNote)
        .where(GoodsReceiptNote.status == "POSTED")
        .order_by(GoodsReceiptNote.receipt_date.desc(), GoodsReceiptNote.posted_at.desc())
        .limit(8)
    ).all()
    recent_purchases = [
        RecentPurchaseSummary(
            grn_id=grn.id,
            grn_number=grn.grn_number,
            po_number=grn.purchase_order.po_number if grn.purchase_order else "",
            supplier_name=grn.supplier.name if grn.supplier else "",
            receipt_date=grn.receipt_date,
            total_qty=sum((item.received_base_qty for item in grn.items), Decimal("0.000")),
            total_amount=grn.total_received_value,
        )
        for grn in recent_grns
    ]

    today_sales = (
        db.scalar(
            select(func.coalesce(func.sum(SalesInvoice.grand_total), _ZERO_VALUE)).where(
                SalesInvoice.financial_status == "POSTED",
                SalesInvoice.invoice_date == today,
            )
        )
        or _ZERO_VALUE
    )
    total_sales = (
        db.scalar(
            select(func.coalesce(func.sum(SalesInvoice.grand_total), _ZERO_VALUE)).where(
                SalesInvoice.financial_status == "POSTED"
            )
        )
        or _ZERO_VALUE
    )
    outstanding_customer_balances = (
        db.scalar(
            select(func.coalesce(func.sum(SalesInvoice.outstanding_amount), _ZERO_VALUE)).where(
                SalesInvoice.financial_status == "POSTED"
            )
        )
        or _ZERO_VALUE
    )
    recent_invoice_rows = db.scalars(
        select(SalesInvoice)
        .where(SalesInvoice.financial_status == "POSTED")
        .order_by(SalesInvoice.invoice_date.desc(), SalesInvoice.posted_at.desc())
        .limit(8)
    ).all()
    recent_sales = [
        RecentSaleSummary(
            invoice_id=inv.id,
            invoice_number=inv.invoice_number,
            customer_name=inv.customer_name_snapshot,
            invoice_date=inv.invoice_date,
            total_qty=sum((item.quantity for item in inv.items), Decimal("0.000")),
            grand_total=inv.grand_total,
            payment_status=inv.payment_status,
            delivery_status=inv.delivery_status,
        )
        for inv in recent_invoice_rows
    ]

    total_expenses = (
        db.scalar(
            select(func.coalesce(func.sum(Expense.total_amount), _ZERO_VALUE)).where(
                Expense.status == "POSTED"
            )
        )
        or _ZERO_VALUE
    )

    return DashboardSummaryResponse(
        total_products=int(total_products),
        active_products=int(active_products),
        total_categories=int(total_categories),
        low_stock_count=int(low_stock_count or 0),
        out_of_stock_count=int(out_of_stock_count or 0),
        total_inventory_value=Decimal(total_inventory_value).quantize(_ZERO_VALUE),
        today_sales=Decimal(today_sales).quantize(_ZERO_VALUE),
        today_collections=Decimal(today_collections).quantize(_ZERO_VALUE),
        today_purchases=Decimal(today_purchases).quantize(_ZERO_VALUE),
        outstanding_customer_balances=Decimal(outstanding_customer_balances).quantize(_ZERO_VALUE),
        pending_receipt_count=int(pending_receipt_count or 0),
        pending_receipt_amount=Decimal(pending_receipt_amount or _ZERO_VALUE).quantize(_ZERO_VALUE),
        total_sales=Decimal(total_sales).quantize(_ZERO_VALUE),
        total_purchases=Decimal(total_purchases).quantize(_ZERO_VALUE),
        total_expenses=Decimal(total_expenses).quantize(_ZERO_VALUE),
        sales_module_available=True,
        inventory_summary=inventory_summary,
        low_stock_items=low_stock_items,
        recent_purchases=recent_purchases,
        recent_sales=recent_sales,
        recent_receipts=[
            RecentPaymentSummary(
                receipt_id=receipt.id,
                receipt_number=receipt.receipt_number,
                customer_name=receipt.customer.name if receipt.customer else "",
                receipt_date=receipt.receipt_date,
                payment_mode=receipt.payment_mode,
                settlement_status=receipt.settlement_status,
                total_amount=receipt.total_amount,
            )
            for receipt in recent_receipts
        ],
        recent_activity=recent_activity,
    )
