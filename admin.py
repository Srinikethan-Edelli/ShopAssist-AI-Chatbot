
import hmac
import json
import logging
import os
import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

from database import cancel_order
from email_notifications import send_order_notification


# =========================================
# 1. CONFIGURATION
# =========================================

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "shopassist.db"

logging.basicConfig(
    level=logging.ERROR,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("shopassist_admin")

st.set_page_config(
    page_title="ShopAssist Admin",
    page_icon="🛠️",
    layout="wide",
)

st.markdown(
    """
    <style>
        .stApp {
            background: #f7f9fc;
        }

        .block-container {
            padding-top: 2rem;
            max-width: 1450px;
        }

        div[data-testid="stMetric"] {
            background: white;
            padding: 18px;
            border: 1px solid #e7ebf2;
            border-radius: 12px;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


# =========================================
# 2. DATABASE FUNCTIONS
# =========================================

def get_connection():
    connection = sqlite3.connect(
        DB_PATH,
        timeout=30,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def load_data(query, params=()):
    with get_connection() as conn:
        return pd.read_sql_query(
            query,
            conn,
            params=params,
        )


# =========================================
# 3. ADMIN AUTHENTICATION
# =========================================

def verify_admin(username, password):
    """Verify credentials configured in environment variables."""

    expected_user = os.getenv("SHOPASSIST_ADMIN_USER")
    expected_password = os.getenv("SHOPASSIST_ADMIN_PASSWORD")

    if not expected_user or not expected_password:
        return False

    if not username or not password:
        return False

    return (
        hmac.compare_digest(username, expected_user)
        and hmac.compare_digest(password, expected_password)
    )


# =========================================
# 4. ORDER MANAGEMENT
# =========================================

ORDER_STATUSES = [
    "Placed",
    "Confirmed",
    "Processing",
    "Shipped",
    "Delivered",
    "Cancelled",
]

# Orders can only move forward through this sequence.
ALLOWED_TRANSITIONS = {
    "Placed": ["Confirmed"],
    "Confirmed": ["Processing"],
    "Processing": ["Shipped"],
    "Shipped": ["Delivered"],
    "Delivered": [],
    "Cancelled": [],
}


def update_order_status(order_id, status):
    """Update an order without allowing backward or cancelled transitions."""

    if status not in ORDER_STATUSES:
        raise ValueError("Invalid order status.")

    with get_connection() as conn:
        order = conn.execute(
            """
            SELECT status
            FROM orders
            WHERE order_id = ?
            """,
            (order_id,),
        ).fetchone()

        if order is None:
            raise ValueError("Order not found.")

        current_status = str(order["status"]).strip()

        if current_status == status:
            return

        if status not in ALLOWED_TRANSITIONS.get(
            current_status,
            [],
        ):
            raise ValueError(
                f"Cannot change order status from "
                f"{current_status} to {status}."
            )

        conn.execute(
            """
            UPDATE orders
            SET status = ?
            WHERE order_id = ?
            """,
            (status, order_id),
        )

        conn.commit()


# =========================================
# 5. PRODUCT MANAGEMENT
# =========================================

def validate_product_tags(tags):
    """Convert comma-separated tags or JSON tags into a valid JSON list."""

    tags = str(tags or "").strip()

    if not tags:
        return json.dumps([])

    try:
        parsed = json.loads(tags)

        if not isinstance(parsed, list):
            raise ValueError("Tags must be a list.")

        cleaned = []

        for tag in parsed:
            if not isinstance(tag, str):
                raise ValueError("Every product tag must be text.")

            tag = tag.strip()

            if tag and tag not in cleaned:
                cleaned.append(tag)

        return json.dumps(cleaned)

    except json.JSONDecodeError:
        cleaned = []

        for tag in tags.split(","):
            tag = tag.strip()

            if tag and tag not in cleaned:
                cleaned.append(tag)

        return json.dumps(cleaned)


def save_product(
    product_id,
    name,
    category,
    description,
    price,
    stock,
    tags,
):
    name = str(name or "").strip()
    category = str(category or "").strip()
    description = str(description or "").strip()

    if not name or not category:
        raise ValueError(
            "Product name and category are required."
        )

    if len(name) > 120:
        raise ValueError(
            "Product name must not exceed 120 characters."
        )

    if len(category) > 80:
        raise ValueError(
            "Category must not exceed 80 characters."
        )

    if len(description) > 1000:
        raise ValueError(
            "Description must not exceed 1,000 characters."
        )

    try:
        price = float(price)
        stock = int(stock)
    except (TypeError, ValueError):
        raise ValueError("Invalid price or stock quantity.")

    if price < 0 or stock < 0:
        raise ValueError(
            "Price and stock cannot be negative."
        )

    if price > 1000000:
        raise ValueError("Price is too high.")

    if stock > 10000000:
        raise ValueError("Stock quantity is too high.")

    tags_json = validate_product_tags(tags)

    with get_connection() as conn:

        if product_id:

            cursor = conn.execute(
                """
                UPDATE products
                SET
                    name = ?,
                    category = ?,
                    description = ?,
                    price = ?,
                    stock = ?,
                    tags = ?
                WHERE product_id = ?
                """,
                (
                    name,
                    category,
                    description,
                    price,
                    stock,
                    tags_json,
                    product_id,
                ),
            )

            if cursor.rowcount == 0:
                raise ValueError("Product not found.")

        else:

            number = 1001

            while conn.execute(
                "SELECT 1 FROM products WHERE product_id = ?",
                (f"PRD{number}",),
            ).fetchone():
                number += 1

            new_product_id = f"PRD{number}"

            conn.execute(
                """
                INSERT INTO products (
                    product_id,
                    name,
                    category,
                    description,
                    price,
                    stock,
                    tags
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_product_id,
                    name,
                    category,
                    description,
                    price,
                    stock,
                    tags_json,
                ),
            )

        conn.commit()


def delete_product(product_id):
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM products WHERE product_id = ?",
            (product_id,),
        )

        if cursor.rowcount == 0:
            raise ValueError("Product not found.")

        conn.commit()


# =========================================
# 6. ANALYTICS DATA
# =========================================

def get_analytics_data():

    orders = load_data(
        "SELECT * FROM orders"
    )

    customers = load_data(
        """
        SELECT
            customer_id,
            customer_name,
            email,
            created_at
        FROM customers
        """
    )

    products = load_data(
        "SELECT * FROM products"
    )

    items = load_data(
        """
        SELECT
            oi.order_id,
            oi.product_name,
            oi.quantity,
            oi.unit_price,
            o.status,
            o.customer_email
        FROM order_items oi
        JOIN orders o
            ON o.order_id = oi.order_id
        """
    )

    if not items.empty:

        items["quantity"] = pd.to_numeric(
            items["quantity"],
            errors="coerce",
        ).fillna(0)

        items["unit_price"] = pd.to_numeric(
            items["unit_price"],
            errors="coerce",
        ).fillna(0)

        items["line_total"] = (
            items["quantity"] * items["unit_price"]
        )

    return orders, customers, products, items


def get_completed_sales(items):

    if items.empty:
        return items.copy()

    return items[
        items["status"]
        .fillna("")
        .str.lower()
        != "cancelled"
    ].copy()


# =========================================
# 7. REPORTING HELPERS
# =========================================

def mask_email(email):
    """Mask an email address for customer-sales exports."""

    if not isinstance(email, str) or "@" not in email:
        return "Hidden"

    local, domain = email.split("@", 1)

    if len(local) <= 2:
        masked_local = local[0] + "*"
    else:
        masked_local = local[0] + ("*" * (len(local) - 2)) + local[-1]

    return f"{masked_local}@{domain}"


def safe_csv(dataframe):
    """
    Reduce spreadsheet formula-injection risk in exported CSV files.
    Cells beginning with formula characters are prefixed with an apostrophe.
    """

    result = dataframe.copy()

    dangerous_prefixes = ("=", "+", "-", "@", "\t", "\r")

    for column in result.columns:
        if (
            pd.api.types.is_object_dtype(result[column])
            or pd.api.types.is_string_dtype(result[column])
        ):
            result[column] = result[column].apply(
                lambda value: (
                    "'" + str(value)
                    if isinstance(value, str)
                    and value.startswith(dangerous_prefixes)
                    else value
                )
            )

    return result.to_csv(index=False).encode("utf-8-sig")


# =========================================
# 8. ADMIN LOGIN PAGE
# =========================================

def show_login():

    st.title("🛠️ ShopAssist Admin")
    st.caption("Administrator sign-in")

    expected_user = os.getenv("SHOPASSIST_ADMIN_USER")
    expected_password = os.getenv("SHOPASSIST_ADMIN_PASSWORD")

    if not expected_user or not expected_password:
        st.error(
            "Admin login has not been configured. "
            "Set SHOPASSIST_ADMIN_USER and "
            "SHOPASSIST_ADMIN_PASSWORD before starting the app."
        )

        st.code(
            "set SHOPASSIST_ADMIN_USER=your_admin_username\n"
            "set SHOPASSIST_ADMIN_PASSWORD=your_strong_password",
            language="cmd",
        )

        return

    with st.form("admin_login"):

        username = st.text_input(
            "Admin username",
            max_chars=80,
        )

        password = st.text_input(
            "Admin password",
            type="password",
            max_chars=128,
        )

        submitted = st.form_submit_button(
            "Sign in",
            use_container_width=True,
        )

    if submitted:

        if verify_admin(username.strip(), password):

            st.session_state.admin_authenticated = True
            st.session_state.admin_login_failed = False
            st.rerun()

        else:

            st.session_state.admin_login_failed = True
            st.error("Incorrect admin username or password.")


# =========================================
# 9. OVERVIEW DASHBOARD
# =========================================

def dashboard_page():

    orders, customers, products, items = get_analytics_data()

    sales_items = get_completed_sales(items)

    revenue = (
        float(sales_items["line_total"].sum())
        if not sales_items.empty
        else 0.0
    )

    valid_order_ids = (
        orders.loc[
            orders["status"].fillna("").str.lower() != "cancelled",
            "order_id",
        ].nunique()
        if not orders.empty
        else 0
    )

    average_order_value = (
        revenue / valid_order_ids
        if valid_order_ids
        else 0
    )

    cancelled_orders = (
        int(
            orders["status"]
            .fillna("")
            .str.lower()
            .eq("cancelled")
            .sum()
        )
        if not orders.empty
        else 0
    )

    st.title("ShopAssist Admin Dashboard")
    st.caption("Business performance and store management")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total orders", len(orders))
    c2.metric("Total revenue", f"£{revenue:,.2f}")
    c3.metric("Registered customers", len(customers))
    c4.metric(
        "Average order value",
        f"£{average_order_value:,.2f}",
    )

    st.divider()

    c5, c6, c7 = st.columns(3)

    c5.metric("Total products", len(products))
    c6.metric("Cancelled orders", cancelled_orders)

    c7.metric(
        "Units sold",
        (
            int(sales_items["quantity"].sum())
            if not sales_items.empty
            else 0
        ),
    )

    st.subheader("Order status breakdown")

    if not orders.empty:

        status_counts = (
            orders["status"]
            .fillna("Unknown")
            .value_counts()
        )

        st.bar_chart(status_counts)

    else:
        st.info("No orders are available yet.")

    st.subheader("Inventory alerts")

    if not products.empty:

        stock_values = pd.to_numeric(
            products["stock"],
            errors="coerce",
        ).fillna(0)

        low_stock = products[stock_values <= 5]

        if low_stock.empty:

            st.success(
                "All products have more than 5 units in stock."
            )

        else:

            st.warning(
                f"{len(low_stock)} products have 5 or fewer units."
            )

            st.dataframe(
                low_stock[
                    ["product_id", "name", "stock"]
                ],
                use_container_width=True,
                hide_index=True,
            )


# =========================================
# 10. MANAGE ORDERS
# =========================================

def orders_page():

    st.title("Manage Orders")

    orders = load_data(
        "SELECT * FROM orders ORDER BY rowid DESC"
    )

    if orders.empty:
        st.info("There are no orders yet.")
        return

    st.dataframe(
        orders,
        use_container_width=True,
        hide_index=True,
    )

    st.divider()
    st.subheader("Update order status")

    ids = orders["order_id"].astype(str).tolist()

    selected_id = st.selectbox(
        "Select order",
        ids,
    )

    selected_order = orders.loc[
        orders["order_id"].astype(str) == selected_id
    ].iloc[0]

    current = str(selected_order["status"]).strip()
    current_email = str(selected_order["customer_email"])

    allowed = ALLOWED_TRANSITIONS.get(current, [])

    if current == "Placed":
        status_options = ["Placed"] + allowed + ["Cancelled"]
    else:
        status_options = [current] + allowed

    selected_status = st.selectbox(
        "New status",
        status_options,
    )

    if selected_status == "Cancelled" and current != "Placed":
        st.warning(
            "Only orders in the Placed stage can be cancelled."
        )

    if st.button(
        "Save order status",
        type="primary",
    ):

        if selected_status == current:
            st.info("The order already has this status.")
            return

        try:

            if selected_status == "Cancelled":

                success, message = cancel_order(
                    selected_id,
                    current_email,
                )

                if not success:
                    st.error(message)
                    return

            else:

                update_order_status(
                    selected_id,
                    selected_status,
                )

            st.success(
                f"{selected_id} updated to {selected_status}."
            )

            try:
                email_sent, email_message = send_order_notification(
                    current_email,
                    selected_id,
                    selected_status,
                )

                if email_sent:
                    st.success(email_message)
                else:
                    st.info(email_message)

            except Exception:
                logger.exception(
                    "Order status notification failed."
                )
                st.info(
                    "Order status updated, but the email "
                    "notification could not be sent."
                )

            st.rerun()

        except ValueError as error:
            st.error(str(error))

        except Exception:
            logger.exception("Admin order update failed.")
            st.error(
                "Unable to update the order. "
                "Please try again."
            )


# =========================================
# 11. MANAGE PRODUCTS
# =========================================

def products_page():

    st.title("Manage Products")

    products = load_data(
        "SELECT * FROM products ORDER BY product_id"
    )

    st.dataframe(
        products,
        use_container_width=True,
        hide_index=True,
    )

    st.divider()
    st.subheader("Add a product")

    with st.form(
        "add_product",
        clear_on_submit=True,
    ):

        name = st.text_input(
            "Product name",
            max_chars=120,
        )

        category = st.text_input(
            "Category",
            max_chars=80,
        )

        description = st.text_area(
            "Description",
            max_chars=1000,
        )

        col1, col2 = st.columns(2)

        price = col1.number_input(
            "Price (£)",
            min_value=0.0,
            step=0.5,
            format="%.2f",
        )

        stock = col2.number_input(
            "Stock quantity",
            min_value=0,
            step=1,
        )

        tags = st.text_input(
            "Tags (comma-separated)",
            max_chars=300,
        )

        submitted = st.form_submit_button(
            "Add product",
            type="primary",
        )

    if submitted:

        try:

            save_product(
                None,
                name,
                category,
                description,
                price,
                stock,
                tags,
            )

            st.success("Product added successfully.")
            st.rerun()

        except ValueError as error:
            st.error(str(error))

        except Exception:
            logger.exception("Product creation failed.")
            st.error(
                "Unable to add the product. "
                "Please check the details and try again."
            )

    st.divider()
    st.subheader("Edit or delete a product")

    if products.empty:
        st.info("No products available.")
        return

    product_ids = products["product_id"].astype(str).tolist()

    selected_id = st.selectbox(
        "Choose product",
        product_ids,
        key="edit_product_id",
    )

    product = products.loc[
        products["product_id"].astype(str) == selected_id
    ].iloc[0]

    try:
        existing_price = float(product["price"])
        existing_stock = int(product["stock"])
    except (TypeError, ValueError):
        st.error("This product has invalid price or stock data.")
        return

    existing_tags = (
        ""
        if pd.isna(product["tags"])
        else str(product["tags"])
    )

    try:
        parsed_tags = json.loads(existing_tags)
        if isinstance(parsed_tags, list):
            existing_tags = ", ".join(
                str(tag) for tag in parsed_tags
            )
    except (json.JSONDecodeError, TypeError):
        pass

    with st.form("edit_product"):

        edit_name = st.text_input(
            "Product name",
            value=str(product["name"]),
            max_chars=120,
        )

        edit_category = st.text_input(
            "Category",
            value=str(product["category"]),
            max_chars=80,
        )

        edit_description = st.text_area(
            "Description",
            value=str(product["description"]),
            max_chars=1000,
        )

        col1, col2 = st.columns(2)

        edit_price = col1.number_input(
            "Price (£)",
            min_value=0.0,
            value=max(0.0, existing_price),
            step=0.5,
            format="%.2f",
        )

        edit_stock = col2.number_input(
            "Stock quantity",
            min_value=0,
            value=max(0, existing_stock),
            step=1,
        )

        edit_tags = st.text_input(
            "Tags (comma-separated)",
            value=existing_tags,
            max_chars=300,
        )

        save = st.form_submit_button(
            "Save product changes",
            type="primary",
        )

    if save:

        try:

            save_product(
                selected_id,
                edit_name,
                edit_category,
                edit_description,
                edit_price,
                edit_stock,
                edit_tags,
            )

            st.success("Product updated.")
            st.rerun()

        except ValueError as error:
            st.error(str(error))

        except Exception:
            logger.exception("Product update failed.")
            st.error(
                "Unable to update the product. "
                "Please try again."
            )

    if st.button("Delete selected product"):

        try:

            delete_product(selected_id)

            st.success("Product deleted.")
            st.rerun()

        except sqlite3.IntegrityError:

            st.error(
                "This product is linked to an order and cannot "
                "be deleted. Set its stock to 0 instead."
            )

        except ValueError as error:
            st.error(str(error))

        except Exception:
            logger.exception("Product deletion failed.")
            st.error(
                "Unable to delete this product. "
                "Please try again."
            )


# =========================================
# 12. CUSTOMER MANAGEMENT
# =========================================

def customers_page():

    st.title("Customers")

    customers = load_data(
        """
        SELECT
            customer_id,
            customer_name,
            email,
            created_at
        FROM customers
        ORDER BY customer_id DESC
        """
    )

    if customers.empty:
        st.info("No registered customers yet.")
    else:
        st.dataframe(
            customers,
            use_container_width=True,
            hide_index=True,
        )


# =========================================
# 13. ADVANCED SALES ANALYTICS
# =========================================

def analytics_page():

    st.title("Advanced Sales Analytics")

    st.caption(
        "Store performance calculated from recorded order items. "
        "Cancelled orders are excluded from revenue."
    )

    orders, customers, products, items = get_analytics_data()

    sales_items = get_completed_sales(items)

    if items.empty:
        st.info(
            "Sales analytics will appear after customers "
            "complete demo orders."
        )
        return

    revenue = (
        float(sales_items["line_total"].sum())
        if not sales_items.empty
        else 0.0
    )

    order_count = (
        sales_items["order_id"].nunique()
        if not sales_items.empty
        else 0
    )

    units_sold = (
        int(sales_items["quantity"].sum())
        if not sales_items.empty
        else 0
    )

    average_order_value = (
        revenue / order_count
        if order_count
        else 0
    )

    st.subheader("Business performance")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Revenue", f"£{revenue:,.2f}")
    c2.metric("Non-cancelled orders", order_count)
    c3.metric(
        "Average order value",
        f"£{average_order_value:,.2f}",
    )
    c4.metric("Units sold", units_sold)

    st.divider()
    st.subheader("Sales by product")

    if not sales_items.empty:

        product_sales = (
            sales_items.groupby(
                "product_name",
                as_index=False,
            )
            .agg(
                quantity_sold=("quantity", "sum"),
                revenue=("line_total", "sum"),
            )
            .sort_values(
                "revenue",
                ascending=False,
            )
        )

        st.bar_chart(
            product_sales.set_index("product_name")["revenue"]
        )

        st.dataframe(
            product_sales,
            use_container_width=True,
            hide_index=True,
        )

    else:
        product_sales = pd.DataFrame()
        st.info("No non-cancelled sales are available.")

    st.divider()
    st.subheader("Best-selling products")

    if not sales_items.empty:

        best_sellers = (
            sales_items.groupby(
                "product_name",
                as_index=False,
            )["quantity"]
            .sum()
            .sort_values(
                "quantity",
                ascending=False,
            )
            .rename(
                columns={"quantity": "units_sold"}
            )
        )

        st.dataframe(
            best_sellers,
            use_container_width=True,
            hide_index=True,
        )

    else:
        best_sellers = pd.DataFrame()

    st.divider()
    st.subheader("Order status analysis")

    if not orders.empty:

        status_report = (
            orders["status"]
            .fillna("Unknown")
            .value_counts()
            .rename_axis("status")
            .reset_index(name="order_count")
        )

        st.bar_chart(
            status_report.set_index("status")
        )

        st.dataframe(
            status_report,
            use_container_width=True,
            hide_index=True,
        )

    st.divider()
    st.subheader("Customer purchase statistics")

    if not sales_items.empty:

        customer_sales = (
            sales_items.groupby(
                "customer_email",
                as_index=False,
            )
            .agg(
                total_orders=("order_id", "nunique"),
                units_purchased=("quantity", "sum"),
                total_spent=("line_total", "sum"),
            )
            .sort_values(
                "total_spent",
                ascending=False,
            )
        )

        display_customer_sales = customer_sales.copy()

        display_customer_sales["customer_email"] = (
            display_customer_sales["customer_email"].apply(
                mask_email
            )
        )

        st.dataframe(
            display_customer_sales,
            use_container_width=True,
            hide_index=True,
        )

    else:
        customer_sales = pd.DataFrame()

    st.divider()
    st.subheader("Inventory performance")

    if not products.empty:

        inventory = products.copy()

        inventory["stock"] = pd.to_numeric(
            inventory["stock"],
            errors="coerce",
        ).fillna(0)

        low_stock = inventory[
            inventory["stock"] <= 5
        ]

        out_of_stock = inventory[
            inventory["stock"] <= 0
        ]

        c1, c2 = st.columns(2)

        c1.metric(
            "Low-stock products",
            len(low_stock),
        )

        c2.metric(
            "Out-of-stock products",
            len(out_of_stock),
        )

        st.dataframe(
            inventory[
                [
                    "product_id",
                    "name",
                    "category",
                    "price",
                    "stock",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )

    st.divider()
    st.subheader("Download analytics reports")

    col1, col2, col3 = st.columns(3)

    col1.download_button(
        "Download sales report",
        safe_csv(sales_items),
        "shopassist_sales_report.csv",
        "text/csv",
        use_container_width=True,
    )

    col2.download_button(
        "Download orders report",
        safe_csv(orders),
        "shopassist_orders_report.csv",
        "text/csv",
        use_container_width=True,
    )

    col3.download_button(
        "Download inventory report",
        safe_csv(products),
        "shopassist_inventory_report.csv",
        "text/csv",
        use_container_width=True,
    )

    if not customer_sales.empty:

        export_customer_sales = customer_sales.copy()

        export_customer_sales["customer_email"] = (
            export_customer_sales["customer_email"].apply(
                mask_email
            )
        )

        st.download_button(
            "Download masked customer sales report",
            safe_csv(export_customer_sales),
            "shopassist_customer_sales.csv",
            "text/csv",
        )


# =========================================
# 14. REPORTS
# =========================================

def reports_page():

    st.title("Reports")

    orders, customers, products, items = get_analytics_data()

    if items.empty:
        st.info("No order-item data is available yet.")
        return

    sales_items = get_completed_sales(items)

    revenue = (
        float(sales_items["line_total"].sum())
        if not sales_items.empty
        else 0.0
    )

    st.metric(
        "Recorded non-cancelled sales",
        f"£{revenue:,.2f}",
    )

    st.subheader("Best-selling products")

    if not sales_items.empty:

        best = (
            sales_items.groupby(
                "product_name",
                as_index=False,
            )["quantity"]
            .sum()
            .sort_values(
                "quantity",
                ascending=False,
            )
        )

        st.bar_chart(
            best.set_index("product_name")
        )

    st.subheader("Order item report")

    st.dataframe(
        items,
        use_container_width=True,
        hide_index=True,
    )

    st.download_button(
        "Download order report (CSV)",
        safe_csv(items),
        "shopassist_order_report.csv",
        "text/csv",
    )


# =========================================
# 15. APPLICATION NAVIGATION
# =========================================

if "admin_authenticated" not in st.session_state:
    st.session_state.admin_authenticated = False

if not st.session_state.admin_authenticated:

    show_login()

else:

    with st.sidebar:

        st.title("🛠️ ShopAssist")
        st.caption("Admin control panel")

        page = st.radio(
            "Navigation",
            [
                "Overview",
                "Manage Orders",
                "Manage Products",
                "Customers",
                "Analytics",
                "Reports",
            ],
        )

        if st.button(
            "Log out",
            use_container_width=True,
        ):

            st.session_state.admin_authenticated = False
            st.rerun()

    try:

        if page == "Overview":
            dashboard_page()

        elif page == "Manage Orders":
            orders_page()

        elif page == "Manage Products":
            products_page()

        elif page == "Customers":
            customers_page()

        elif page == "Analytics":
            analytics_page()

        elif page == "Reports":
            reports_page()

    except sqlite3.OperationalError:
        logger.exception("Admin database operation failed.")

        st.error(
            "A database operation failed. "
            "Check the database configuration and try again."
        )

    except Exception:
        logger.exception("Unexpected admin dashboard error.")

        st.error(
            "An unexpected error occurred. "
            "Please check the application logs."
        )
